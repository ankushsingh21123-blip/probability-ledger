"""Populate an empty database with explicitly synthetic demonstration records."""
import os
from contextlib import closing
from server import connect, add_forecast, add_outcome
path=os.environ.get('LEDGER_DB','demo.sqlite3')
with closing(connect(path)) as db:
    for index,(probability,outcome) in enumerate([(.1,0),(.3,1),(.5,0),(.7,1),(.9,1),(.6,None)]):
        identifier,_=add_forecast(db,{'question':f'Synthetic trial {index+1} succeeds?',
          'probability':probability,'model':'synthetic-baseline-v1',
          'evidence':f'Artificial fixture {index+1}. No real people, model run or population sample.'},f'demo-{index+1}')
        if outcome is not None:
            add_outcome(db,identifier,{'outcome':outcome,'source':f'Artificial fixture {index+1} outcome, not a real observation.'})
print('Synthetic demo seed ready')
