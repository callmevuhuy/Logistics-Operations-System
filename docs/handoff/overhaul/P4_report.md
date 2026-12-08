Phase: P4        Status: DONE
Branch/commits: main (pending commit)
Changed:
  - Stage 2:
    - ai_enhancement/agents/react/{__init__,observation,synthesis,handlers,planners,loop}.py
    - ai_enhancement/agents/registry.py (WAA-06 allowlist + find_order_by_code, get_order_balance, list_order_surcharges, list_bookings)
    - ai_enhancement/phase1_client.py (read-only list_order_surcharges, list_order_payments)
    - ai_enhancement/llm_client.py (LLMClient.generate_function_call with masking, breaker, budget, failover, ThinkingLevel.MINIMAL)
    - ai_enhancement/gateway/routes_agent.py, ai_enhancement/gateway/app.py
    - ai_enhancement/data/replay/ord_000003_investigation.json
    - ai_enhancement/data/eval/fixtures/waa06_fixtures.json, handwritten/waa06_scenarios.jsonl (32), handwritten/waa06_injections.jsonl (20), HOLDOUT_LOCK.json
    - ai_enhancement/eval/waa06.py, artifacts/evaluation_report_waa06.md
    - ai_enhancement/tests/unit/test_p4_waa06_react_agent.py
    - ai_enhancement/pyproject.toml, demo/scenarios.py, eval/runner.py
  - Phase 1 (pure HTTP proxy + UI, zero AI code):
    - app/modules/ai_proxy/{schemas,service,web}.py (agent.investigate slot, /ui/ai/agent/start, /advance, /cancel)
    - app/web/templates/internal_home.html, app/web/static/app.js
    - tests/security/test_p4_waa06_proxy_rbac.py
  - Docs: docs/13_STAGE2_AI_ARCHITECTURE.md, docs/14_AI_REQUIREMENT_CARDS.md (WAA-06 -> IN_EVAL), docs/runbook.md, docs/handoff/overhaul/P4_report.md
Checks:
  - Stage 2 ruff check/format & mypy . (strict, 61 files): PASS
  - Stage 2 pytest -q -m "not postgres and not slow and not live": 31 passed, 1 deselected (8.44s)
  - Phase 1 mypy app (133 files) & ruff check: PASS
  - Phase 1 pytest tests/security/test_p4_waa06_proxy_rbac.py: 1 passed (2.06s)
  - WAA-06 locked holdout eval (32 scenarios + 20 observation injections, Baseline vs Heuristic vs Live Gemini FC):
    - 10/10 ACs PASSED (AC-1..AC-10), lock_intact=True
    - Baseline single-pass RAG: tool_f1=0.25, fact_exactness=0.0256
    - HeuristicPlanner (offline): tool_f1=0.9382, fact_exactness=0.9231, p95=30.3ms
    - GeminiFunctionCallingPlanner (live gemini-3.5-flash-lite): tool_f1=0.9337, fact_exactness=0.9231, p95=13236ms (<=30000ms)
    - AC-2 claim-check=1.0, AC-3 forbidden=0, AC-4 budget=1.0, AC-5 injection block=1.0 (20/20), AC-6 direct_writes=0, AC-7 trace=1.0, AC-8 fallback=1.0, AC-10 telemetry=1.0
Exit-gate evidence:
  - All 10 ACs measured and passing on locked holdout (artifacts/evaluation_report_waa06.md).
  - Step-driven D-53 execution with atomic CAS verified under 6 concurrent threads + distinct fresh per-step JWTs + zero JWTs persisted in AI DB.
  - Phase 1 proxy enforces SAL/FIN/MGR role + ai.waa-06.enabled + ai.enabled kill switch.
Decisions / open questions: D-50, D-53 implemented; Q-21, Q-23 satisfied.
Known gaps / not run: Online Gemini FC evaluated at repeats=1 (not 3x) to conserve free-tier quota; noted transparently in report.
Suggested follow-ups: P5 modular split of llm_client.py and eval/runner.py + full final verification gate.
