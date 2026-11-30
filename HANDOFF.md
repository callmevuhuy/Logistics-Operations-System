# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: Ready to start **M8** (Transshipment Warehouse) — **M0..M7 DONE & committed**
Last completed story: `RNT-01`, `RNT-02`, `RNT-03`, `RNT-04`, `RNT-05`
Branch / commit / tag: `main` (head commit = M7; Alembic head = `0011_fix_outbox_event_type_regex`)

## Environment
Python 3.12 (`.venv`, Phase 1 deps only) · PostgreSQL 16.16 running locally (`logistics_ops`, `logistics_ops_test`) · Roles: `logistics_app` (migrations), `app_rw` (runtime/`tests/db`), `app_ro_analytics` (analytics) · `.env` configured locally (gitignored)

## Completed so far (M0 → M7)
- **M0 + M0b (`3a95bf2`):** Core foundations, baseline migrations `0001–0010` (50 tables, 32 triggers, 7 views, least-privilege grants), `DB-01..DB-40`, `I-1..I-8`.
- **M1 (`fa332a4`):** `ADM-01`, `ADM-02`, `ADM-04` core, `AI-H01`, `AI-H02`, `AI-H05` API.
- **M2 (`8c45625`):** `ADM-03`, `SAL-01..03`, `AI-H03`, `AI-H08` request API.
- **M3 (`46c779d`):** `PUB-01..03`, `PUB-05`, `AI-H06`.
- **M4 (`85b0e36`):** `SAL-04..06`, `PUB-04`, `app/core/files.py`.
- **M5 (`71a2218`):** `SAL-07..09`, `PAY-01..04`, migration `0011` (`D-44`).
- **M6 (`6c6e51a`):** `TRN-01..05` (`app/modules/resources/`, `app/modules/transport/`, `NEG-06..10`, `E2E-01`).
- **M7 (current commit):** `RNT-01..05` (`app/modules/rental/`, shared transport+rental calendar concurrency, handover/return reports + notes + attachments, `NEG-11`, `E2E-02`; `41 + 22 + 7 + 2` tests passing, 111 mypy files, 183 ruff files).

## Remaining milestones (M8 → M10)
1. **M8 (`WHS-01..06`):** `app/modules/warehouse/` (lot lines, `INBOUND`/`OUTBOUND` ledger + `trg_whs_post`, linked `TRANSPORT`, `adjustment_requests`, lot close, `NEG-12..15`, `E2E-03`, ledger reconciliation).
2. **M9 (`ADM-05/06`, `ADM-04` UI, `AI-H05` UI, `AI-H08` metrics):** `dashboard`, `exports`, `/api/v1/metrics/{id}`, audit UI filters, feature flag admin UI.
3. **M10 (`DB-WP5`, NFRs & UAT):** `scripts/seed_uat.py`, `scripts/seed_perf.py`, `tests/perf/`, `scripts/backup.sh` & `restore_check.py`, `docs/runbook.md`, full E2E/security/permission sweeps, push & release tag.
