# Probability Ledger

An independent, AI-assisted portfolio demonstration built for forecast-system reliability. It is not affiliated with Thommidhi and contains no employer code or real-population data. The implementation is newly built for this role; it is not the applicant's unaided assessment answer or evidence of their personal past experience.

## What it does

- Browser frontend, JSON API, persistent SQLite database.
- A numeric probability contract rejects booleans, nonfinite values, unknown fields and out-of-range numbers.
- Forecasts are frozen at creation. Outcomes are separately recorded with evidence and timestamps. Database triggers reject updates/deletions to both.
- Idempotency keys prevent duplicate forecast creation and reject changed payloads on the same key.
- Brier score and five reliability bins use resolved cases only. Small samples are explicitly not proof of calibration, and Brier score alone does not isolate calibration.
- No model API, paid dependency, credentials or external dataset needed.

## Run

Python 3.10+, standard library only:

```sh
python3 -m unittest -v
LEDGER_DB=demo.sqlite3 python3 seed_demo.py
LEDGER_DB=demo.sqlite3 PORT=18763 python3 server.py
```

Open http://127.0.0.1:18763. Default mode is read-only. To try writes locally, explicitly use `DEMO_READ_ONLY=false`. Use synthetic data only.

## Hosting configuration

Hosting setup is in progress. Do not treat a provider deployment badge as proof that the application answers correctly. Configure `LEDGER_DB=/data/probability-ledger.sqlite3`, `BIND=0.0.0.0`, the provider's `PORT`, and keep `DEMO_READ_ONLY=true`. Seed once with `seed_demo.py` against that path. Use a provider-supplied HTTPS URL and recheck persistence across process restart before calling the hosted demo complete. Do not expose write mode to the internet: there is no account authentication, quotas or multi-tenant isolation.

## Tests and limitations

`test_ledger.py` covers persistence across reconnects, schema validation, database immutability, idempotency/conflicts, outcome constraints, isolated database files, Brier/bin endpoints and HTTP read-only/cross-site boundaries. Browser QA exercised forecast creation and checked the interface at 320/390/1280 pixels. The application has no Node dependency. Browser QA results and screenshots are included.

SQLite serialization is used for writes. This is a small, single-instance demonstration, not a distributed production service. Administrative database access can still replace the file or drop triggers, so immutability is an application/database-guard property, not a cryptographic or adversarial tamper-proof claim. Evidence is entered manually; it is not independently verified. No backups, authentication, live model adapter, Cloudflare Workers or D1 integration is implemented. Forecast scoring is retrospective and can be biased by missing outcomes or poor event definitions.
