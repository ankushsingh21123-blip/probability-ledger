import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from server import connect,add_forecast,add_outcome,rows,scores,Problem,handler

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.old_readonly=os.environ.get('DEMO_READ_ONLY')
        os.environ['DEMO_READ_ONLY']='false'
        self.tmp=tempfile.TemporaryDirectory()
        self.path=os.path.join(self.tmp.name,'test.db')
        self.db=connect(self.path)
        self.sample={'question':'Synthetic trial succeeds?','probability':.8,'model':'synthetic-v1','evidence':'seeded synthetic fixture'}
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
        if self.old_readonly is None:os.environ.pop('DEMO_READ_ONLY',None)
        else:os.environ['DEMO_READ_ONLY']=self.old_readonly
    def add(self,key='one',**overrides):
        return add_forecast(self.db,{**self.sample,**overrides},key)[0]
    def test_persistence_after_reconnect(self):
        identifier=self.add();self.db.close();self.db=connect(self.path)
        self.assertEqual(rows(self.db)[0]['id'],identifier)
    def test_idempotent_retry(self):
        a=self.add();b,created=add_forecast(self.db,self.sample,'one')
        self.assertEqual(a,b);self.assertFalse(created);self.assertEqual(len(rows(self.db)),1)
    def test_key_payload_conflict(self):
        self.add()
        with self.assertRaises(Problem) as result:self.add(probability=.4)
        self.assertEqual(result.exception.status,409)
    def test_invalid_probabilities(self):
        for p in [True,-.1,1.1,10**500,float('nan'),float('inf'),'0.5',None]:
            with self.subTest(p=p),self.assertRaises(Problem):self.add(probability=p)
    def test_shape_and_empty_values(self):
        for data in [[],{}, {**self.sample,'extra':1},{**self.sample,'question':' '},{**self.sample,'model':'x'*81}]:
            with self.subTest(data=data),self.assertRaises(Problem):add_forecast(self.db,data,'x')
    def test_db_immutable_forecast(self):
        identifier=self.add()
        for sql in ['UPDATE forecasts SET probability=.1 WHERE id=?','DELETE FROM forecasts WHERE id=?']:
            with self.assertRaises(sqlite3.IntegrityError):self.db.execute(sql,(identifier,))
    def test_outcome_idempotency_and_conflict(self):
        identifier=self.add();data={'outcome':1,'source':'synthetic fixture outcome'}
        self.assertTrue(add_outcome(self.db,identifier,data));self.assertFalse(add_outcome(self.db,identifier,data))
        with self.assertRaises(Problem):add_outcome(self.db,identifier,{**data,'outcome':0})
    def test_outcome_missing_and_invalid(self):
        with self.assertRaises(Problem) as result:add_outcome(self.db,'missing',{'outcome':0,'source':'fixture'})
        self.assertEqual(result.exception.status,404)
        identifier=self.add()
        for value in [True,2,.5,'1',None]:
            with self.assertRaises(Problem):add_outcome(self.db,identifier,{'outcome':value,'source':'fixture'})
    def test_outcome_db_immutable(self):
        identifier=self.add();add_outcome(self.db,identifier,{'outcome':1,'source':'fixture'})
        for sql in ['UPDATE outcomes SET outcome=0 WHERE forecast_id=?','DELETE FROM outcomes WHERE forecast_id=?']:
            with self.assertRaises(sqlite3.IntegrityError):self.db.execute(sql,(identifier,))
    def test_brier_and_bins_include_endpoints(self):
        for index,(p,y) in enumerate([(0,0),(.2,1),(.8,1),(1,1)]):
            identifier=self.add(str(index),probability=p);add_outcome(self.db,identifier,{'outcome':y,'source':'fixture'})
        result=scores(self.db)
        self.assertEqual(result['resolved'],4);self.assertAlmostEqual(result['brier'],.17)
        self.assertEqual(result['bins'][0]['count'],1);self.assertEqual(result['bins'][4]['count'],2)
    def test_no_score_for_unresolved(self):
        self.add();result=scores(self.db)
        self.assertIsNone(result['brier']);self.assertEqual(result['pending'],1)
    def test_scores_use_one_consistent_snapshot(self):
        identifier=self.add()
        self.add('pending')
        add_outcome(self.db,identifier,{'outcome':1,'source':'synthetic'})
        queries=[]
        self.db.set_trace_callback(queries.append)
        result=scores(self.db)
        self.assertEqual((result['resolved'],result['pending']),(1,1))
        self.assertAlmostEqual(result['brier'],.04)
        self.assertEqual(len(queries),1)
    def test_isolated_databases(self):
        self.add();other=connect(os.path.join(self.tmp.name,'other.db'))
        self.assertEqual(rows(other),[]);other.close()
    def test_http_contract(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),handler(self.path))
        thread=threading.Thread(target=server.serve_forever);thread.start()
        base='http://127.0.0.1:'+str(server.server_port)
        try:
            request=urllib.request.Request(base+'/api/forecasts',data=json.dumps(self.sample).encode(),headers={'Content-Type':'application/json','Idempotency-Key':'http-one'})
            with urllib.request.urlopen(request) as response:self.assertEqual(response.status,201)
            with urllib.request.urlopen(request) as response:self.assertEqual(response.status,200)
            invalid=urllib.request.Request(base+'/api/forecasts',data=json.dumps({**self.sample,'probability':10**500}).encode(),headers={'Content-Type':'application/json','Idempotency-Key':'invalid'})
            with self.assertRaises(urllib.error.HTTPError) as bad:urllib.request.urlopen(invalid)
            with bad.exception as response:self.assertEqual(response.code,400)
            with urllib.request.urlopen(base+'/api/forecasts') as response:self.assertEqual(len(json.load(response)),1)
            os.environ['DEMO_READ_ONLY']='true'
            with self.assertRaises(urllib.error.HTTPError) as readonly:urllib.request.urlopen(request)
            with readonly.exception as response:self.assertEqual(response.code,403)
            os.environ['DEMO_READ_ONLY']='false'
            request=urllib.request.Request(base+'/api/forecasts',data=b'{}',headers={'Content-Type':'application/json','Sec-Fetch-Site':'cross-site'})
            with self.assertRaises(urllib.error.HTTPError) as result:urllib.request.urlopen(request)
            with result.exception as response:self.assertEqual(response.code,403)
        finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main(verbosity=2)
