# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: M5 Orders, Surcharges, Payments, Cancellations (M4 DONE)
Last completed story: SAL-04, SAL-05, SAL-06, PUB-04

## Environment
Python 3.12 (`.venv`) · PostgreSQL 16.16 (`logistics_ops`, `logistics_ops_test`)

## Done since last handoff
- M4 (`SAL-04`, `SAL-05`, `SAL-06`, `PUB-04`): `quotes` (+ ReportLab Vietnamese PDF), `orders` atomic creation, operational record initializers (`transport`, `rental`, `warehouse`), `app/core/files.py`, public tracking (`PUB-04`), `NEG-02/04/05`, concurrency barrier test (7/7 M4 tests passing, 80 mypy files clean).

## In progress
- Implementing M5 (`orders`, `surcharges`, `payments`, `cancel_requests`).

## Next 3 tasks
1. M5: `SAL-07..09`, `PAY-01..04` (`NEG-16..20`, concurrency payments/surcharges).
2. M6: `resources` & `transport` (`TRN-01..05`).
3. M7: `rental` (`RNT-01..05`).
