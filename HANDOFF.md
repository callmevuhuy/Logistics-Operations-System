# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: M4 Quotes, PDF, Acceptance → Orders, Public Lookup (M3 DONE)
Last completed story: PUB-01, PUB-02, PUB-03, PUB-05, H-06

## Environment
Python 3.12 (`.venv`) · PostgreSQL 16.16 (`logistics_ops`, `logistics_ops_test`)

## Done since last handoff
- M3 (`PUB-01`, `PUB-02`, `PUB-03`, `PUB-05`, `H-06`): `public_site` module, `nh3` CMS & revisions, rate limiting, encrypted receipt idempotency, responsive HTML templates, `NEG-01`/`NEG-23` (27 pytest passing).

## In progress
- Implementing M4 (`quotes`, `orders` creation hook, ReportLab PDF, `PUB-04` lookup).

## Next 3 tasks
1. M4: `quotes` + `orders` baseline + PDF + `PUB-04` (`NEG-02/04/05`).
2. M5: `surcharges`, `payments`, `cancel_requests` (`SAL-07..09`, `PAY-01..04`).
3. M6: `resources` & `transport`.
