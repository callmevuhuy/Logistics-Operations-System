# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-27 by Antigravity
Active milestone: M0 (in progress — waiting on `.env` / PostgreSQL 16 DB credentials for exit gate)
Last completed story: none (M0 core + migration + tests implemented)
Branch / commit / tag: main

## Environment
Python 3.12 (`.venv` installed, Phase 1 dependencies only) · PostgreSQL 16 service running on localhost:5432 (`scram-sha-256`) · `.env` not yet configured

## Done since last handoff
- Committed and pushed `docs/09_ERD_AND_DB_DESIGN.md` (`551f057`).
- Created isolated `.venv`, `pyproject.toml`, `.env.example`, `docker-compose.yml`.
- Implemented `app/core/*` (`config`, `clock`, `errors`, `logging`, `db`, `money`, `permissions`, `pagination`, `sequences`, `audit`, `idempotency`, `models`, `security`), `app/main.py`, `app/web/templates/base.html`.
- Added Alembic setup + `migrations/versions/0001_m0_foundation.py` (`btree_gist`, `pg_trgm`, `trg_immutable_code`, `trg_append_only`, M0 tables).
- Added `tests/conftest.py` (PostgreSQL + barrier concurrency helper), `tests/unit/test_m0_core.py` (6 passed), `tests/concurrency/test_m0_infra_concurrency.py`.
- Verified `ruff check .`, `ruff format --check .`, `mypy app`, `pytest -q` (6 passed).

## In progress
- M0 exit gate: awaiting `.env` (`DATABASE_URL`, `TEST_DATABASE_URL`, `SECRET_KEY`) to run `alembic upgrade head && alembic downgrade -1 && alembic upgrade head` and `pytest -q tests/concurrency`.

## Next 3 tasks
1. Configure `.env` with local PostgreSQL 16 databases (`logistics_ops`, `logistics_ops_test`) and pass M0 exit gate (`alembic` + `tests/concurrency`).
2. M1: `ADM-01` login/session management.
3. M1: `ADM-02` accounts and role assignment + `ADM-04` core audit viewer.

## Open questions / blockers
- **Blocker (M0 exit gate):** PostgreSQL 16 is running with `scram-sha-256`, but `.env` with `DATABASE_URL` / `TEST_DATABASE_URL` credentials is needed to create/migrate the DB and execute `tests/concurrency`.
- Open questions: See `docs/06_DECISIONS.md` (`Q-01` resolved via `D-17`; `Q-02..Q-16` open with conservative defaults).

## Known issues / tech debt
- (none)

## Gotchas for the next agent
- Policy docs are missing (Q-01); do not invent rules.
- Run full suite after touching core/, state machines, migrations.
