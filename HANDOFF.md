# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: M2 Catalogs, Customers, Requests (M1 DONE)
Last completed story: ADM-01, ADM-02, ADM-04 (core), H-01, H-02

## Environment
Python 3.12 (`.venv`) · PostgreSQL 16.16 (`logistics_ops`, `logistics_ops_test`) · Roles: `logistics_app` (migrations), `app_rw` (runtime/`tests/db`), `app_ro_analytics` (analytics).

## Done since last handoff
- M0 + M0b completed (`3a95bf2`).
- M1 (`ADM-01`, `ADM-02`, `ADM-04` core, `H-01`, `H-02`, `H-05` API): `app/modules/auth/*`, `app/modules/admin/*`, `app/cli.py`, auth/admin templates, `NEG-21/22` & security tests passing (`20 + 21 + 3` pytest).

## In progress
- Starting M2 (`ADM-03`, `SAL-01`, `SAL-02`, `SAL-03`, `H-03`, `H-08`).

## Next 3 tasks
1. M2: `catalogs`, `customers`, `requests` + tests.
2. M3: `public_site` (`PUB-05/01/02/03`, `H-06`).
3. M4: `quotes`, PDF, `PUB-04`.
