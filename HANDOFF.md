# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: Starting **M10** (Seeds, NFR Hardening, Security/RBAC Sweeps, Runbook & Release) — **M0..M9 DONE & committed**
Last completed story: `ADM-04`, `ADM-05`, `ADM-06`, `AI-H05`, `AI-H08` (All 40 SRS stories implemented!)
Branch / commit / tag: `main` (head commit = M9; Alembic head = `0011_fix_outbox_event_type_regex`)

## Environment
Python 3.12 (`.venv`, Phase 1 deps only) · PostgreSQL 16.16 running locally (`logistics_ops`, `logistics_ops_test`) · Roles: `logistics_app` (migrations), `app_rw` (runtime/`tests/db`), `app_ro_analytics` (analytics) · `.env` configured locally (gitignored)

## Completed so far (M0 → M9)
- **M0 + M0b (`3a95bf2`):** Core foundations, baseline migrations `0001–0010` (50 tables, 32 triggers, 7 views, least-privilege grants), `DB-01..DB-40`, `I-1..I-8`.
- **M1 (`fa332a4`):** `ADM-01`, `ADM-02`, `ADM-04` core, `AI-H01`, `AI-H02`, `AI-H05` API.
- **M2 (`8c45625`):** `ADM-03`, `SAL-01..03`, `AI-H03`, `AI-H08` request API.
- **M3 (`46c779d`):** `PUB-01..03`, `PUB-05`, `AI-H06`.
- **M4 (`85b0e36`):** `SAL-04..06`, `PUB-04`, `app/core/files.py`.
- **M5 (`71a2218`):** `SAL-07..09`, `PAY-01..04`, migration `0011` (`D-44`).
- **M6 (`6c6e51a`):** `TRN-01..05` (`resources/`, `transport/`, `NEG-06..10`, `E2E-01`).
- **M7 (`efb93b4`):** `RNT-01..05` (`rental/`, shared calendar concurrency, `NEG-11`, `E2E-02`).
- **M8 (`59a9982`):** `WHS-01..06` (`warehouse/`, `trg_whs_post`, linked `TRANSPORT`, `NEG-12..15`, `E2E-03`).
- **M9 (current commit):** `ADM-04/05/06`, `AI-H05/H08` (`dashboard/`, `exports/`, `/api/v1/metrics/{id}`, audit/flag web UI, `NEG-24`, `46 + 22 + 8 + 3` tests passing).

## Remaining (M10 — Final Gate)
- `DB-WP5` (`scripts/seed_uat.py`, `scripts/seed_perf.py`), `tests/perf/` NFR-04 latency/Locust check, `scripts/backup.sh` & `scripts/restore_check.py`, `docs/runbook.md`, full parameterized permission matrix (`tests/permissions/test_full_role_matrix.py`) & security sweep (`tests/security/test_full_security.py`), full check gate + release commit & tag.
