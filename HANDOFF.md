# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: M0 / M0b DB gate (ready to start implementation)
Last completed story: none (docs v2.1 + DB roles verified; M0 scaffold from v1 commit `e2cae8a` to be aligned with ERD v2.1)
Branch / commit / tag: main

## Environment
Python 3.12 (`.venv` installed, Phase 1 dependencies only) · PostgreSQL 16.16 running on localhost:5432 (`logistics_ops`, `logistics_ops_test`) · Roles verified: `logistics_app` (owner/migrations, `D-43`), `app_rw` (runtime/`tests/db`, no DDL), `app_ro_analytics` (read-only) · `.env` configured locally (gitignored)

## Done since last handoff
- Audited updated v2.1 + Stage 2 documentation pack (`AGENTS.md`, `AGENTS_STAGE2.md`, `docs/00`..`14`, `docs/srs_stage2/`).
- Removed duplicate `docs/stage 2 srs/` folder; fixed minor doc cross-references (`D-04` -> `Q-03`, `BR-01` in `04_BACKLOG_TRACEABILITY.md`, `SAL-01` email warning & `TRN-03` pickup weight in `08_DOMAIN_RULES.md`, `0011+` in `09_ERD_AND_DB_DESIGN.md` §5).
- Resolved `Q-11` (`D-41`), `Q-12` (`D-42`), and recorded local DB role mapping (`D-43`).
- Verified all 3 PostgreSQL 16 roles (`logistics_app`, `app_rw`, `app_ro_analytics`) + trusted extensions (`btree_gist`, `pg_trgm`) on both `logistics_ops` and `logistics_ops_test`, and generated local `.env`.

## In progress
- Ready for owner go-ahead to align M0 core to ERD v2.1 and build M0b (`0001–0010` baseline migrations + `tests/db` DB-01..DB-40 + I-1..I-9).

## Next 3 tasks
1. Align M0 `app/core/*` (`config`, `sequences`, `audit`, `idempotency`, `models`, `db`, `pyproject.toml`) to ERD v2.1 (`D-18`..`D-27`, Stage 2 hooks H-01..H-06).
2. M0b: implement baseline revisions `0001–0010` + `migrations/sql/` (50 tables, 32 triggers, views, grants) and pass `pytest -q tests/db` (`DB-01..DB-40`, `I-1..I-9`) + `alembic upgrade/downgrade/upgrade` + `tests/concurrency`.
3. M1: `ADM-01` login/session, `ADM-02` accounts/roles, `ADM-04` audit core + Stage 2 hooks `H-01`, `H-02`, `H-05`.

## Open questions / blockers
See `docs/06_DECISIONS.md` (`Q-11`/`Q-12` resolved via `D-41`/`D-42`; Phase 1: nothing blocking). Stage 2: S0 blocked on `Q-14` (Mock Project Stage 2) and `Q-15` (`Business_Documents`); Phase 1 hooks (`docs/12` §12) proceed now.

## Known issues / tech debt
- Existing v1 M0 files (`0001_m0_foundation.py`, `app/core/sequences.py`, `app/core/audit.py`, `app/core/idempotency.py`, `app/core/models.py`) need alignment to ERD v2.1 before running M0b migrations.

## Gotchas for the next agent
- Policy docs are missing (`Q-01`); do not invent rules.
- Never connect app runtime or `tests/db` as owner/superuser (`app_rw` only); use `MIGRATION_DATABASE_URL` (`logistics_app`) only for Alembic migrations.
- Run full checks (`ruff`, `mypy`, `pytest -q`, `pytest -q tests/db`, `pytest -q tests/concurrency`, `alembic upgrade/downgrade/upgrade`) after touching `core/`, state machines, or migrations.
