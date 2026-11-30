# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: **Phase 1 + Phase 1.1 COMPLETE (`M0 → M10 + Phase 1.1 DONE`) — Ready for Stage 2 (`S0 → S1`)**
Last completed milestone: **Phase 1.1 (`H-09` AI UI Proxy + Stage 2 Contract Sync)**
Branch / commit / tag: `main` (Phase 1 tagged `phase1-v1.0.0`; Alembic head = `0011_fix_outbox_event_type_regex`)

## Environment
Python 3.12 (`.venv`, zero AI/LLM dependencies in Phase 1) · PostgreSQL 16.16 running locally (`logistics_ops`, `logistics_ops_test`) · Least-privilege DB roles (`logistics_app` owner/migrations, `app_rw` runtime/tests, `app_ro_analytics` read-only exports) · `.env` local (gitignored)

## Phase 1 + Phase 1.1 Summary
- **Phase 1 Core (`M0 → M10`):** 40/40 SRS stories, 50 tables, 32 triggers, 7 views, strict least-privilege grants, auth/RBAC/audit, public CMS & tracking, quotes/PDF/orders/surcharges/payments, shared fleet calendar, freight transport, truck rental, transshipment warehouse ledger (`I-1..I-6`), dashboard/metrics/CSV exports, UAT/perf seeds, backup/restore & runbook.
- **Phase 1.1 Stage 2 Readiness (`H-08` completion & `H-09`):**
  - `GET /api/v1/attachments` & `GET /api/v1/attachments/{id}/download` with owner-object RBAC + `read:attachments` delegation scope + `attachment.added` outbox event.
  - `GET /api/v1/bookings` (filterable by `vehicle_id`, `driver_id`, `status`, `source`, date range).
  - Standalone contract aliases: `GET /api/v1/requests/{id}/completeness`, `GET /api/v1/requests/{id}/timeline`, `GET /api/v1/orders/{id}/timeline`, `GET /api/v1/feature-flags`.
  - Additive `surcharge.proposed` outbox event; `docs/12` §5 event catalog aligned to live Phase 1 event names; `delegation-token` `run_id` guaranteed valid UUID.
  - Pure-HTTP AI UI proxy (`app/modules/ai_proxy/`): `GET /ui/ai/slot/{slot}`, `POST /ui/ai/feedback`, `_ai_slot.html` partial (flag-checked before gateway, fail-closed 3s timeout → `"AI không khả dụng"`, strict `nh3` XSS sanitization, zero AI/LLM libs in Phase 1).

## Stage 2 Decisions Locked
- **`D-45`:** 18 / 28 APPROVED AI features (`SRI-01..05`, `OKA-01/02/04`, `IDP-02/04`, `PAD-04/05`, `WAA-01/02/05`, `MAA-01/02/05`); 10 DEFERRED.
- **`D-46` + `D-47`:** Academic project mode (synthetic/UAT data, Gemini Developer API + mandatory zero-network deterministic `rule` offline backend), strictly preserving all SRS/BR rules, PII masking (`D-35`), A0/A1 no-direct-write (`D-29`), and RBAC delegation (`D-30`).
- **`D-48`:** Approved reuse patterns from `AI Agent Development` (hybrid `rule`+`gemini` LLM gateway, bounded orchestrator, JSON-Schema/RBAC dispatcher, redacted trace, RAG versioning & claim-evidence check) and `RAG ( Done )` (versioned H2 chunker + `active_index.json` hot-rollback + VN trigram baseline, local VN entity extractor, VN prompt-injection guard, JSONL eval harness).
- **`D-49`:** Mandatory Gemini API hardening checklist (disable SDK hidden retries, Draft 2020-12 → OpenAPI Schema converter + 400 plain-JSON fallback, model-aware `ThinkingConfig` + 400 fallback, live model auto-discovery + multi-hop 404/503/504 failover + `/api/llm/check`, `AIza...` redaction, Round-1 deterministic safety gate & truthful `backend="rule"` telemetry).

## Next
Begin **Stage 2 (`S0 → S1`)** in isolated `ai_enhancement/` package per `AGENTS_STAGE2.md` and `docs/11_STAGE2_AI_ROADMAP.md`.
