Phase: P0        Status: DONE
Branch/commits: main (pending commit)
Changed:
  - Phase 1: app/core/security.py, app/modules/admin/service.py, app/modules/ai_proxy/service.py, docs/12_AI_INTEGRATION_CONTRACT.md, tests/security/test_p0_delegation_claims.py, scripts/run_demo.py
  - Stage 2: ai_enhancement/db.py (AiJtiSeen + SQLite WAL/busy_timeout), ai_enhancement/phase1_client.py, ai_enhancement/agents/pending_actions.py, ai_enhancement/agents/dispatcher.py, ai_enhancement/gateway/auth.py, ai_enhancement/gateway/server.py, ai_enhancement/gateway/app.py, ai_enhancement/tests/security/test_p0_gateway_hardening.py, ai_enhancement/tests/contract/test_gateway_and_phase1_contract.py
Checks:
  - Stage 2 ruff check/format & mypy . (strict, 43 files): PASS
  - Stage 2 pytest -v -m "not postgres and not slow and not live": 15 passed, 1 deselected (5.20s)
  - Phase 1 mypy app (133 files) & ruff check: PASS
  - Phase 1 pytest tests/security/test_p0_delegation_claims.py tests/integration/test_phase1_1_stage2_readiness.py: 4 passed (10.62s)
Exit-gate evidence:
  - P0.1 / P0.1b: pending_action resolve requires delegation JWT, ignores client acting_user_id, atomic SQL UPDATE guard verified under 8 concurrent threads (exactly 1 winner, 7 replays; previously 3 winners).
  - P0.2 / P0.3: registry/bootstrap (ADM), maa-05/summary (ADM/MGR), /api/llm/models & /api/llm/check (ADM + 5/min sliding window rate limiter -> 429).
  - P0.4: JWT carries signed roles + feature_key (D-54); gateway ignores ?roles= and fails closed (403) when roles missing.
  - P0.5: Zero raw exception text / stack traces / SQL paths in slot HTML, auth envelopes, or dispatcher tool errors; structured {code, message, correlation_id}.
  - P0.6: JTI replay rejected (401 token_replayed via ai_jti_seen); feature_key verified against slot allowlist (403 mismatch).
  - P0.7: Loopback-only bind guard (ai_enhancement/gateway/server.py) + 1-command launcher outside app/ (scripts/run_demo.py).
  - P0.8 / P0.9: test_p0_8_and_p0_9_every_gateway_route_requires_auth_and_minimal_healthz PASS; docs/handoff/overhaul/route_inventory_p0.json shows 7/8 routes authenticated (/healthz only unauthenticated).
  - P0.10: .env git-ignored; zero secrets found in source scan. Reminder: rotate GEMINI_API_KEY if ever shared externally.
Decisions / open questions: D-51, D-54 implemented; Q-22, Q-24 resolved.
Known gaps / not run: Full Phase 1 suite + Stage 2 postgres test will run at final gate (P5).
Suggested follow-ups: none
