# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: M3 Public Site, CMS, Public Intake (M2 DONE)
Last completed story: ADM-03, SAL-01, SAL-02, SAL-03, H-03

## Environment
Python 3.12 (`.venv`) · PostgreSQL 16.16 (`logistics_ops`, `logistics_ops_test`)

## Done since last handoff
- M2 (`ADM-03`, `SAL-01`, `SAL-02`, `SAL-03`, `H-03`, `H-08` requests): `catalogs`, `customers`, `requests` modules, state machine, `D-17`/`D-42`, `NEG-03` tests (24 pytest passing).

## In progress
- Implementing M3 (`public_site`: CMS `nh3`, public pages, public intake, rate limits, `H-06`).

## Next 3 tasks
1. M3: `public_site` + `NEG-01`, `NEG-23`, `H-06`.
2. M4: `quotes`, PDF, `PUB-04` lookup (`NEG-02/04/05`).
3. M5: `orders`, `surcharges`, `payments`.
