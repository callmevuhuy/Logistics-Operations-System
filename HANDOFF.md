# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: Ready to start **M6** (Resources + Transport) — **M0..M5 DONE & committed**
Last completed story: `SAL-07`, `SAL-08`, `SAL-09`, `PAY-01`, `PAY-02`, `PAY-03`, `PAY-04` (`D-44` / migration `0011`)
Branch / commit / tag: `main` (head commit = M5; Alembic head = `0011_fix_outbox_event_type_regex`)

## Environment
Python 3.12 (`.venv`, Phase 1 deps only) · PostgreSQL 16.16 running locally (`logistics_ops`, `logistics_ops_test`) · Roles: `logistics_app` (migrations), `app_rw` (runtime/`tests/db`), `app_ro_analytics` (analytics) · `.env` configured locally (gitignored)

## Completed so far (M0 → M5)
- **M0 + M0b (`3a95bf2`):** Core foundations (`config`, `clock`, `errors`, `logging`, `db`, `money`, `permissions`, `pagination`, `security`, `sequences`, `audit`, `idempotency`), baseline migrations `0001–0010` (50 tables, 32 triggers, 7 views, least-privilege grants), `DB-01..DB-40`, `I-1..I-8`.
- **M1 (`fa332a4`):** `ADM-01` auth/sessions/lockout/idle/first-login, `ADM-02` users/roles/last-admin guard, `ADM-04` core scoped audit (`D-06`), `AI-H01`, `AI-H02`, `AI-H05` API.
- **M2 (`8c45625`):** `ADM-03` shared catalogs, `SAL-01` customers (`NEG-03`), `SAL-02` internal intake & completeness (`D-17`/`D-42`), `SAL-03` assignment/comm logs/tokens, `AI-H03`, `AI-H08` request API.
- **M3 (`46c779d`):** `PUB-05` CMS + revisions (`nh3`, `NEG-23`), `PUB-01` responsive site, `PUB-02/03` public intake + idempotency + encrypted `response_secret` + IP rate limits (`NEG-01`), `AI-H06`.
- **M4 (`85b0e36`):** `SAL-04/05/06` quotes, Vietnamese ReportLab PDF, atomic `Quote -> ServiceOrder + ops init` (`NEG-04/05`), `PUB-04` tracking lookup (`NEG-02`), `app/core/files.py`.
- **M5 (current commit):** `SAL-07` order tracking/notes, `SAL-08` surcharges (`NEG-16`), `SAL-09` cancel flow (`NEG-19`), `PAY-01..04` payments/reversals/debt/due-date history (`NEG-17/18/20`), migration `0011` (`D-44`), all checks green (`36 + 22 + 5` tests passing, 95 mypy files, 157 ruff files).

## Remaining milestones (M6 → M10)
1. **M6 (`TRN-01..05`):** `app/modules/resources/` (`vehicles`, `drivers`, `resource_bookings` GIST exclusion) + `app/modules/transport/` (dispatch/reassign, pickup/transit/delivery evidence, incidents, extensions, `NEG-06..10`, `E2E-01`).
2. **M7 (`RNT-01..05`):** `app/modules/rental/` (shared booking calendar, handover/return reports + notes + attachments, `NEG-11`, `E2E-02`).
3. **M8 (`WHS-01..06`):** `app/modules/warehouse/` (lot lines, `INBOUND`/`OUTBOUND` ledger + `trg_whs_post`, linked `TRANSPORT`, `adjustment_requests`, lot close, `NEG-12..15`, `E2E-03`, ledger reconciliation).
4. **M9 (`ADM-05/06`, `ADM-04` UI, `AI-H05` UI, `AI-H08` metrics):** `dashboard` (role-scoped, parity with lists), `exports` (formula-safe CSV), `/api/v1/metrics/{id}`, audit UI filters, feature flag admin UI.
5. **M10 (`DB-WP5`, NFRs & UAT):** `scripts/seed_uat.py`, `scripts/seed_perf.py`, `tests/perf/` Locust NFR-04 check, `scripts/backup.sh` & `restore_check.py`, `docs/runbook.md`, full E2E/security/permission sweeps, push & release tag.

## Gotchas for resume
- `app/modules/*/models.py` for `transport`, `rental`, `warehouse` already exist as ORM models + `init_service.py` helpers (used by M4 `SAL-06` and M5 `SAL-09`). Extend them in M6–M8 rather than recreating models.
- Never push to `origin` until owner asks; remember `main` currently has local milestone commits ahead of `origin/main`.
