Phase: P5        Status: DONE
Branch/commits: main (tagged overhaul-v1.0.0)
Changed:
  - ai_enhancement/llm/{__init__,budget,schema,failover,client}.py (modular split) + ai_enhancement/llm_client.py (re-export shim)
  - ai_enhancement/pyproject.toml (added ai_enhancement.llm)
  - ai_enhancement/tests/conftest.py (force offline LLM_BACKEND=rule on non-live tests)
  - ai_enhancement/scripts/route_inventory.py & tests/security/test_p0_gateway_hardening.py (recursive _IncludedRouter traversal)
  - ai_enhancement/artifacts/{model_cards.md,evaluation_report.md,evaluation_report_holdout.md}
  - docs/handoff/overhaul/final/route_inventory_final.json, docs/handoff/overhaul/P5_report.md, HANDOFF.md
Checks:
  - Stage 2 ruff check . & ruff format --check .: PASS (83 files)
  - Stage 2 mypy . (strict): PASS (0 errors, 67 source files)
  - Stage 2 pytest -v (full incl. PostgreSQL outbox): 32 passed (11.08s)
  - Phase 1 mypy app: PASS (0 errors, 133 source files)
  - Phase 1 ruff check app tests scripts: PASS
  - Phase 1 pytest -q: 62 passed (199.77s)
  - Phase 1 pytest -q tests/db: 23 passed (48.37s)
  - Phase 1 pytest -q tests/concurrency: 8 passed (13.72s)
  - Phase 1 alembic upgrade head -> downgrade -1 -> upgrade head: PASS (0012_ai_export_views)
Exit-gate evidence:
  - Modular llm/ split preserves 100% of existing imports and all P1.5/P4 tests without behavioral change.
  - Final route inventory (docs/handoff/overhaul/final/route_inventory_final.json): 14/14 non-healthz routes authenticated (including all 4 sub-router WAA-06 routes).
  - All 8 locked hand-written holdout files intact (HOLDOUT_LOCK.json).
  - HANDOFF.md <= 1 page; docs/06, docs/12, docs/13, docs/14, docs/runbook.md updated; model_cards.md includes WAA-06.
Decisions / open questions: D-50..D-55 complete; Q-21..Q-25 all RESOLVED.
Known gaps / not run:
  - Root .env still contains GEMINI_MODEL=gemini-4-hydrogen (left untouched to avoid modifying user local secrets; owner should update to GEMINI_MODEL=gemini-3.5-flash-lite).
  - Pre-existing uncommitted user files (DEMO_SCRIPT.md, PROJECT_REPORT.md, presentation/*_v2*) intentionally left uncommitted.
  - eval/runner.py group split deferred (eval/baselines.py, eval/handwritten_runner.py, eval/waa06.py are already cleanly modularized).
Suggested follow-ups: Run `python scripts/run_demo.py` and walk through Appendix D demo checklist in the browser.
