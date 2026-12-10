# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-12-10 by Antigravity
Active milestone: **Phase 1 + Phase 1.1 + Stage 2 (`S0 → S8` + Overhaul `P-1 → P5` + AI Enhancement Redo `WAA-01..05` & Guest Policy RAG) COMPLETE (Academic Prototype)**
Last completed milestone: **Stage 2 Redo (Steps 1–3): Enterprise UI Redesign, Guest Public Policy Q&A (`/policies`, 5 `POL-PUB-*` docs), Full `WAA-01..05` Agent Hub (`/internal/ai`), Complete AI Audit Trail & Unified `demo/` Pack (Step 4 Slides deferred)**
Branch / commit / tag: `main` (tags `phase1-v1.0.0`, `stage2-v1.0.0`, `pre-overhaul`, `overhaul-v1.0.0`; Alembic head = `0012_ai_export_views`)

## Environment
- **Phase 1 (`app/`):** Python 3.12 (`.venv`, zero AI/LLM packages) · PostgreSQL 16.16 (`logistics_ops`, `logistics_ops_test`, least-privilege `logistics_app`/`app_rw`/`app_ro_analytics`).
- **Stage 2 (`ai_enhancement/`):** Isolated virtualenv (`ai_enhancement/.venv`); loopback-only gateway (`127.0.0.1:8100`, `ai_enhancement/gateway/server.py`) behind Phase 1 port `8000` proxy (`scripts/run_demo.py`); default offline `rule` backend + live-verified `gemini` API (`D-55`, default `gemini-3.5-flash-lite` with failover `gemini-3.5-flash`/`gemini-3.6-flash`). Known limitation (`Q-18`/`D-52`): academic prototype evaluated on synthetic + locked hand-written holdouts (no real historical operations data yet).

## Delivered Summary
- **Phase 1 + Phase 1.1:** 40/40 SRS stories, 50 tables, 32 triggers, 10 views (`ai_export_*`), pure-HTTP AI proxy (`/ui/ai/slot/{slot}`, `/ui/ai/feedback`, `/ui/ai/agent/*`, `/ui/ai/pending-actions/*/resolve`), signed `roles` & `feature_key` delegation JWTs (`D-54`), Enterprise Web UI (CSP-safe, light SaaS, live WAA-06 Investigation panel + Agent Trace + Guard demo buttons).
- **Stage 2 Overhaul (`P-1 → P5`):**
  - `P0` Gateway security (`D-51`, `D-54`): 100% route authentication (`15/15` non-healthz routes), signed JWT roles (fail-closed 403), JTI ingress replay guard (`ai_jti_seen`, immediate `<1ms` commit preventing SQLite concurrency lock contention), atomic `pending_action` resolve (verified under 8-thread race), `/api/llm/*` ADM-only + rate limit (incl. live `POST /api/llm/config` model/backend selector), zero exception leakage, loopback bind guard.
  - `P1` Honest eval & probe (`D-52`, `D-55`): executed baselines (`eval/baselines.py`), 8 SHA-256 locked hand-written holdout files (`HOLDOUT_LOCK.json`), live Gemini probe (`docs/handoff/overhaul/gemini_probe.md`), both `rule` and live `gemini` reports with 95% Wilson CIs & failure analysis (`SRI-03`: `rule` `0.5672` vs `gemini` `0.8040` macro-F1), 6-digit PII business-code preservation.
  - `P2` Honest demo: extracted `demo/scenarios.py`, `Simulated data` / `Live data` badges, `<500ms` stored `eval_holdout` + ADM async trigger.
  - `P3` Agent Execution Trace UI: `ai_agent_runs`/`ai_agent_steps` redacted persistence, owner/MGR/ADM RBAC, step table + status chips + CSRF pending-action buttons, RBAC & Budget Guard demos.
  - `P4` Dynamic Bounded ReAct Agent (`WAA-06`, `D-50`, `D-53`): `ai_enhancement/agents/react/` with `Gemini` (Function Calling), `Heuristic`, and `Replay` planners, step-driven fresh `<=60s` JWT per step + CAS serialization, untrusted observation data framing + indirect-injection firewall (`20/20`), deterministic code claim-check (`100%`), **10/10 ACs PASS** (`evaluation_report_waa06.md`: Baseline F1 `0.25` vs Heuristic `0.9382` vs live Gemini `0.9337`).
  - `P5` Cleanup & Stage 2 Redo (Steps 1–3):
    - **Public & Internal UI Redesign:** Clean customer homepage (`/`) with 3 custom service visuals; public policy RAG Q&A (`/policies`) backed by 5 `POL-PUB-*` public docs with BR-18 internal-doc blocking; clean `/internal/` dashboard with 4 role-scoped financial KPIs, 4 deterministic `"Rà soát toàn bộ ..."` scanners, enriched AI slots (`request.detail.assist`, `order.detail.assistant`, `trip.detail.risk`), deep-link row highlighting, and collapsible `MGR`/`ADM`-only Agent Execution Trace.
    - **Full `WAA-01..05` Agent Hub (`/internal/ai`):** Flexible NLP+LLM intake + polite calming drafts (`WAA-01`), incident assistant + Manager review (`WAA-02`), newly implemented **Complaint Triage (`WAA-03`)** with DB/POD fact-check, CCCD/phone PII masking (preserving `LOT-`/`ORD-` codes cleanly) & `communication_logs` drafts, newly implemented **Proactive Portfolio Scan & Deterministic Change Analysis (`WAA-04`)** with SRS staff recommendations (`4A` 4-order scan incl. `ORD-000011`, `4B` MGR SAL-08 `+700k` rule, `4D` FIN PAY-04 `due_date`, `4C-1`/`4C-2` hard blocks `BR-15`/`BR-09`), and **Idempotent EOD Reconciliation (`WAA-05`)** with 5-owner routing, deep links, and closer tracking.
    - **Audit Log Completeness:** Every Phase 1 business/admin action plus Stage 2 `AI_ACTION_APPROVE` / `AI_ACTION_REJECT` / `AI_ACTION_FORBIDDEN`, `EOD_ISSUE_CLOSE`, `AI_FEEDBACK_*`, `AI_KILL_SWITCH`, `AI_ENABLE_ALL`, and `ai.llm.config` is recorded in immutable `audit_log` with `entry_source` (`DIRECT`/`AI_ASSISTED`) displayed in `/internal/admin/audit`.
    - **Demo Consolidation:** Unified all demo guides & merged Excel workbook under `demo/` (`demo/DEMO_SCRIPT.md`, `demo/DEMO_SCENARIOS_AI.xlsx`, `demo/WAA_01_05_DEMO_SCENARIOS.md`). Step 4 (Presentation slides) intentionally deferred to next session.

## Deliverables
- [demo/DEMO_SCRIPT.md](demo/DEMO_SCRIPT.md) · [demo/DEMO_SCENARIOS_AI.xlsx](demo/DEMO_SCENARIOS_AI.xlsx) · [demo/WAA_01_05_DEMO_SCENARIOS.md](demo/WAA_01_05_DEMO_SCENARIOS.md) · [PROJECT_REPORT.md](PROJECT_REPORT.md) · [README.md](README.md) · [docs/15_STAGE2_OVERHAUL_RUNBOOK.md](docs/15_STAGE2_OVERHAUL_RUNBOOK.md) · [ai_enhancement/artifacts/evaluation_report_waa06.md](ai_enhancement/artifacts/evaluation_report_waa06.md) · [docs/handoff/overhaul/gemini_probe.md](docs/handoff/overhaul/gemini_probe.md)

## Next
- Start local demo via `python scripts/run_demo.py` (Phase 1 on `http://127.0.0.1:8000`, Stage 2 internal loopback `127.0.0.1:8100`); ADM enables `ai.enabled` and `ai.waa-06.enabled` in Feature Flags to run live WAA-06 investigations.
- Rotate `GEMINI_API_KEY` if `.env` was ever shared externally.
