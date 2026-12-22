"""Probability Ledger: synthetic forecast audit service, Python standard library only."""
import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent

def now():
    return datetime.now(timezone.utc).isoformat()

def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''
    CREATE TABLE IF NOT EXISTS forecasts(id TEXT PRIMARY KEY, question TEXT NOT NULL,
      probability REAL NOT NULL CHECK(probability>=0 AND probability<=1),
      model TEXT NOT NULL, created TEXT NOT NULL, evidence TEXT NOT NULL,
      request_key TEXT UNIQUE NOT NULL, request_hash TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS outcomes(forecast_id TEXT PRIMARY KEY REFERENCES forecasts(id),
      outcome INTEGER NOT NULL CHECK(outcome IN (0,1)), source TEXT NOT NULL, recorded TEXT NOT NULL);
    CREATE TRIGGER IF NOT EXISTS freeze_forecasts_update BEFORE UPDATE ON forecasts BEGIN SELECT RAISE(ABORT,'immutable forecast'); END;
    CREATE TRIGGER IF NOT EXISTS freeze_forecasts_delete BEFORE DELETE ON forecasts BEGIN SELECT RAISE(ABORT,'immutable forecast'); END;
    CREATE TRIGGER IF NOT EXISTS freeze_outcomes_update BEFORE UPDATE ON outcomes BEGIN SELECT RAISE(ABORT,'immutable outcome'); END;
    CREATE TRIGGER IF NOT EXISTS freeze_outcomes_delete BEFORE DELETE ON outcomes BEGIN SELECT RAISE(ABORT,'immutable outcome'); END;
    ''')
    return db

class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

def text(data, field, maximum):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise Problem(400, f'{field} must be nonempty text, at most {maximum} characters')
    return value.strip()

def add_forecast(db, data, key):
    if not isinstance(data, dict):
        raise Problem(400, 'Expected a JSON object')
    if set(data) != {'question', 'probability', 'model', 'evidence'}:
        raise Problem(400, 'Expected question, probability, model and evidence only')
    p = data['probability']
    if isinstance(p, bool) or not isinstance(p, (float, int)) or not 0 <= p <= 1:
        raise Problem(400, 'probability must be a finite number from 0 to 1')
    clean = {k: text(data, k, 500 if k != 'model' else 80) for k in ['question','model','evidence']}
    clean['probability'] = float(p)
    if not key or len(key) > 100:
        raise Problem(400, 'Supply an Idempotency-Key of 1 to 100 characters')
    fingerprint = hashlib.sha256(json.dumps(clean, sort_keys=True).encode()).hexdigest()
    with db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM forecasts WHERE request_key=?', (key,)).fetchone()
        if previous:
            if previous['request_hash'] != fingerprint:
                raise Problem(409, 'Idempotency key already used for a different forecast')
            return previous['id'], False
        identifier = str(uuid.uuid4())
        try:
            db.execute('INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?)', (identifier, clean['question'],p,clean['model'],now(),clean['evidence'],key,fingerprint))
        except sqlite3.OperationalError:
            # Kept explicit so schema/implementation regressions fail tests, not silently pass.
            raise
    return identifier, True

def add_outcome(db, identifier, data):
    if not isinstance(data, dict) or set(data) != {'outcome','source'}:
        raise Problem(400, 'Expected outcome and source only')
    value = data['outcome']
    if type(value) is not int or value not in (0,1):
        raise Problem(400, 'outcome must be integer 0 or 1')
    source = text(data, 'source', 500)
    with db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM forecasts WHERE id=?',(identifier,)).fetchone():
            raise Problem(404, 'Forecast not found')
        prior = db.execute('SELECT outcome,source FROM outcomes WHERE forecast_id=?',(identifier,)).fetchone()
        if prior:
            if prior['outcome'] == value and prior['source'] == source:
                return False
            raise Problem(409, 'Outcome already recorded and cannot be changed')
        db.execute('INSERT INTO outcomes VALUES(?,?,?,?)',(identifier,value,source,now()))
    return True

def rows(db):
    return [dict(r) for r in db.execute('SELECT f.id,f.question,f.probability,f.model,f.created,f.evidence,o.outcome,o.source,o.recorded FROM forecasts f LEFT JOIN outcomes o ON o.forecast_id=f.id ORDER BY f.created DESC,f.id')]

def scores(db):
    snapshot = db.execute('SELECT f.probability,o.outcome FROM forecasts f LEFT JOIN outcomes o ON o.forecast_id=f.id').fetchall()
    resolved = [r for r in snapshot if r['outcome'] is not None]
    bins = []
    for index in range(5):
        sample = [r for r in resolved if min(int(r['probability']*5),4)==index]
        bins.append({'lower':index/5,'upper':(index+1)/5,'count':len(sample),
                     'mean_probability':sum(r['probability'] for r in sample)/len(sample) if sample else None,
                     'observed_rate':sum(r['outcome'] for r in sample)/len(sample) if sample else None})
    return {'resolved':len(resolved),'pending':len(snapshot)-len(resolved),
      'brier':sum((r['probability']-r['outcome'])**2 for r in resolved)/len(resolved) if resolved else None,
      'bins':bins, 'caution':'Synthetic demonstration. Small bins do not establish model calibration. No real population claims.'}

def handler(database):
    class Handler(BaseHTTPRequestHandler):
        def reply(self,status,body):
            encoded=json.dumps(body, allow_nan=False).encode()
            self.send_response(status)
            self.send_header('Content-Type','application/json')
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.end_headers()
            self.wfile.write(encoded)
        def do_GET(self):
            if self.path in ('/','/app.js','/style.css'):
                name={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}[self.path]
                asset_dir=ROOT/'static'
                if not (asset_dir/name).is_file(): asset_dir=asset_dir/'static'
                payload=(asset_dir/name).read_bytes()
                self.send_response(200)
                self.send_header('Content-Type',{'/':'text/html','/app.js':'text/javascript','/style.css':'text/css'}[self.path])
                self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; frame-ancestors 'none'")
                self.end_headers(); self.wfile.write(payload); return
            with closing(connect(database)) as db:
                if self.path=='/api/config': return self.reply(200,{'read_only':os.environ.get('DEMO_READ_ONLY','true').lower() != 'false'})
                if self.path=='/api/forecasts': return self.reply(200,rows(db))
                if self.path=='/api/scores': return self.reply(200,scores(db))
                if self.path=='/health': return self.reply(200,{'status':'ok'})
            self.reply(404,{'error':'Not found'})
        def do_POST(self):
            try:
                if os.environ.get('DEMO_READ_ONLY','true').lower() != 'false':
                    raise Problem(403,'Hosted demo is read-only. Run a private local instance to record synthetic examples.')
                # No cross-origin browser writes. Demo is local until hosted authentication is added.
                if self.headers.get('Sec-Fetch-Site') == 'cross-site':
                    raise Problem(403,'Cross-site writes refused')
                if self.headers.get_content_type()!='application/json':
                    raise Problem(415,'Use application/json')
                try: length=int(self.headers.get('Content-Length','0'))
                except ValueError: raise Problem(400,'Invalid Content-Length')
                if not 0<length<=8192: raise Problem(413,'Body must be 1 to 8192 bytes')
                try: data=json.loads(self.rfile.read(length))
                except (ValueError,UnicodeDecodeError): raise Problem(400,'Invalid JSON')
                with closing(connect(database)) as db:
                    if self.path=='/api/forecasts':
                        identifier,created=add_forecast(db,data,self.headers.get('Idempotency-Key'))
                        return self.reply(201 if created else 200,{'id':identifier,'created':created})
                    pieces=self.path.split('/')
                    if len(pieces)==5 and pieces[1:3]==['api','forecasts'] and pieces[4]=='outcome':
                        created=add_outcome(db,pieces[3],data)
                        return self.reply(201 if created else 200,{'recorded':True,'created':created})
                    raise Problem(404,'Not found')
            except Problem as err: self.reply(err.status,{'error':err.message})
        def log_message(self,*args): pass
    return Handler

if __name__=='__main__':
    database=os.environ.get('LEDGER_DB',str(ROOT/'ledger.sqlite3'))
    connect(database).close()
    server=ThreadingHTTPServer((os.environ.get('BIND','127.0.0.1'),int(os.environ.get('PORT','8080'))),handler(database))
    print('Local synthetic demo: http://127.0.0.1:'+str(server.server_port),flush=True)
    server.serve_forever()
