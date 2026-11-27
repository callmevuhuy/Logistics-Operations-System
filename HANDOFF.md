# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-27 by Antigravity
Active milestone: M0 (not started)
Last completed story: none
Branch / commit / tag: (no git repo yet)

## Environment
Python 3.12 · PostgreSQL 16 (confirmed; pending local install by owner before M0) · run: `docker compose up -d db && pytest -q` (fill after M0)

## Done since last handoff
- Audited all 9 SRS PDFs and all project docs A–Z (`AGENTS.md`, `docs/00..08`, `README.md`, `HANDOFF.md`).
- Confirmed 9 SRS PDFs are the sole authoritative source (`D-17`, resolving `Q-01`) and PostgreSQL 16 is confirmed (`D-01`).
- Updated `AGENTS.md` (`permissions/` test suite listing), `docs/00_SRS_ANALYSIS.md` (§8 status), `docs/02_ARCHITECTURE.md` (triggers nuance, `warehouse_info`, `handover_report_note`, `request_clarification`, `public_rate`), `docs/04_BACKLOG_TRACEABILITY.md` (`BR-01` and full `NEG` traceability), `docs/06_DECISIONS.md` (`D-04` ref fix, `D-17`, `Q-11..Q-16`), and `docs/08_DOMAIN_RULES.md` (email duplicate warning, `TRN-03` pickup weight check, `SAL-08` role scope).
- Designed full ERD and PostgreSQL 16 DB schema in `docs/09_ERD_AND_DB_DESIGN.md` (48 tables, hard constraints, triggers, reconciliation invariants, M0–M9 migration map).

## In progress
- (none)

## Next 3 tasks
1. M0: repo skeleton, docker-compose, DB/migrations, core (config, errors, clock, audit, idempotency, permissions), CI checks
2. M0: test harness with real PostgreSQL and concurrency helpers
3. M1: ADM-01 login/session

## Open questions / blockers
See docs/06_DECISIONS.md (`Q-01` resolved via `D-17`; `Q-02..Q-16` open with conservative defaults). Env blocker: PostgreSQL 16 / Docker not yet installed locally.

## Known issues / tech debt
- (none)

## Gotchas for the next agent
- Policy docs are missing (Q-01); do not invent rules.
- Run full suite after touching core/, state machines, migrations.
