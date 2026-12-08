Phase: P-1        Status: DONE
Branch/commits: main (tagged pre-overhaul at dd3765e)
Changed: ai_enhancement/pyproject.toml, ai_enhancement/scripts/route_inventory.py, ai_enhancement/tests/contract/test_gateway_and_phase1_contract.py, docs/handoff/overhaul/baseline/*, docs/handoff/overhaul/P-1_report.md
Checks:
  - Phase 1 mypy app: PASS (0 issues, 133 files)
  - Phase 1 ruff check/format: pre-existing untracked presentation/build_deck_v2.py only; 232 tracked files formatted
  - Phase 1 pytest -q: 58 passed, 1 warning (102.75s, PostgreSQL live)
  - Stage 2 ruff check . & ruff format --check . & mypy .: PASS (40 files)
  - Stage 2 pytest -v (full w/ PostgreSQL): 7 passed (2.82s)
  - Stage 2 pytest -q -m "not postgres and not slow and not live": 6 passed, 1 deselected (4.07s)
Exit-gate evidence:
  - git rev-parse --is-inside-work-tree = true; pre-overhaul tag created on dd3765e
  - Slow-test root cause identified: Windows sandbox blocks TCP to host PostgreSQL (localhost:5432), hanging test_outbox_watermark_consumer_on_real_postgres_ro_role. Added slow/live/postgres pytest markers and known-first-party isort config.
  - Baseline reports snapshotted in docs/handoff/overhaul/baseline/
  - Baseline route inventory saved in docs/handoff/overhaul/baseline/route_inventory_baseline.json (6/8 routes unauthenticated before P0: /api/llm/check, /api/llm/models, /api/v1/maa-05/summary, /api/v1/pending-actions/{action_id}/resolve, /api/v1/registry/bootstrap, /healthz)
  - ai_enhancement/artifacts/ai_enhancement.db confirmed untracked and git-ignored
Decisions / open questions: none (D-50..D-54 already locked; Q-25 open until P1.4)
Known gaps / not run: alembic downgrade/upgrade deferred until final gate (no Phase 1 schema changes in P-1)
Suggested follow-ups: none
