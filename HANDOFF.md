# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: **Phase 1 + Phase 1.1 + Stage 2 (`S0 → S8`) COMPLETE (`18/18 APPROVED capabilities in PILOT`)**
Last completed milestone: **Stage 2 (`ai_enhancement/` package + `H-07` `0012` views + `test` & `holdout` 18/18 PASS)**
Branch / commit / tag: `main` (Phase 1 tagged `phase1-v1.0.0`; Alembic head = `0012_ai_export_views`)

## Environment
- **Phase 1 (`app/`):** Python 3.12 (`.venv`, zero AI/LLM packages) · PostgreSQL 16.16 (`logistics_ops`, `logistics_ops_test`, least-privilege `logistics_app`/`app_rw`/`app_ro_analytics`).
- **Stage 2 (`ai_enhancement/`):** Isolated virtualenv (`ai_enhancement/.venv`) with `google-genai`, `jsonschema`, `fastapi`, `pypdf`, `nh3`, `sqlalchemy`; default offline `rule` backend + hardened `gemini` API backend (`D-49`).

## Delivered Summary
- **Phase 1 + Phase 1.1:** 40/40 SRS stories, 50 tables, 32 triggers, 10 views (incl. `H-07` anonymized `ai_export_requests`, `ai_export_orders`, `ai_export_warehouse_ledger`), `H-09` AI UI proxy (`/ui/ai/slot/{slot}`, `/ui/ai/feedback`), attachment download RBAC, `/bookings`, full REST aliases & outbox events.
- **Stage 2 (`ai_enhancement/` — 18/18 APPROVED AI capabilities):**
  - `S0/S3 Knowledge (`OKA-01/02/04`)`: 8 `Business_Documents` Markdown files (`public`/`staff`/`mgr_admin`, ACTIVE vs SUPERSEDED v1.0), H2 chunker, SHA-256 index bundle + `active_index.json` hot-rollback, claim-evidence & version checks.
  - `S4 Intake (`SRI-01..05`)`: ID/plate/qty-safe normalizer, phone/route duplicate detector, rule+LLM classifier (`D-40` labels), local Vietnamese field extractor + PII masker (`D-35`), completeness-driven clarifier.
  - `S5 Agents (`WAA-01/02/05`)`: Bounded orchestrator, Draft 2020-12 JSON-Schema & RBAC dispatcher, redacted trace, A1 `pending_action` protocol, EOD `I-1..I-6` reconciler.
  - `S6 Docs, Anomalies & Analytics (`IDP-02/04`, `PAD-04/05`, `MAA-01/02/05`, `outbox_consumer`)`: Attachment/PDF consistency & anti-liability summaries, warehouse/booking anomaly flags, semantic `/metrics/{id}` QA, role briefings, `ai_runs`/`ai_feedback`/registry telemetry.
  - `S2/S8 Eval & Security`: 11 zero-leakage synthetic datasets (`dev`/`test`/`holdout`), baseline vs AI eval passing **18/18** on both `test` and `holdout` splits (`ai_enhancement/artifacts/evaluation_report_*.md`, `model_cards.md`), 7/7 Stage 2 unit/contract/security tests passing.

## Deliverables
- [PROJECT_REPORT.md](PROJECT_REPORT.md) · [DEMO_SCRIPT.md](DEMO_SCRIPT.md) · [README.md](README.md) · [presentation/Logistics_Operations_AI_Presentation.pptx](presentation/Logistics_Operations_AI_Presentation.pptx) · [presentation/SPEAKER_NOTES.md](presentation/SPEAKER_NOTES.md)

## Next
Optional: Set `AI_LLM_BACKEND=gemini` + `GEMINI_API_KEY` in `.env` and call `GET /api/llm/check` when ready to demonstrate live Gemini API inference alongside the offline `rule` baseline.
