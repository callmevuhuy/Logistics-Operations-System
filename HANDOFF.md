# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-12-08 by Antigravity
Active milestone: **Phase 1 + Phase 1.1 + Stage 2 (`S0 → S8`, 18/18 academic prototype) + Stage 2 Overhaul IN PROGRESS**
Last completed milestone: **Enterprise Web UI Overhaul, 100% Browser Stage 2 Demo Workbench (`demo.workbench`), `gemini-4-hydrogen` Default Model, Before-vs-After Demo Script & Deferred AI Report**
Branch / commit / tag: `main` (tags `phase1-v1.0.0`, `stage2-v1.0.0`; Alembic head = `0012_ai_export_views`)

## Environment
- **Phase 1 (`app/`):** Python 3.12 (`.venv`, zero AI/LLM packages) · PostgreSQL 16.16 (`logistics_ops`, `logistics_ops_test`, least-privilege `logistics_app`/`app_rw`/`app_ro_analytics`).
- **Stage 2 (`ai_enhancement/`):** Isolated virtualenv (`ai_enhancement/.venv`) with `google-genai`, `jsonschema`, `fastapi`, `pypdf`, `nh3`, `sqlalchemy`; default offline `rule` backend + hardened `gemini` API backend (`D-49`, `D-55`, default verified model `gemini-3.5-flash-lite` with failover to `gemini-3.5-flash`/`gemini-3.6-flash`). Known limitation (`Q-18`/`D-52`): academic prototype evaluated on synthetic + locked hand-written holdout data (no real production history yet).

## Delivered Summary
- **Phase 1 + Phase 1.1:** 40/40 SRS stories, 50 tables, 32 triggers, 10 views (incl. `H-07` anonymized `ai_export_*`), `H-09` pure-HTTP AI UI proxy (`/ui/ai/slot/{slot}`, `/ui/ai/feedback`, incl. `demo.workbench`), attachment download RBAC, `/bookings`, full REST aliases & outbox events.
- **Enterprise Web UI (`app/web/`):** Crisp light SaaS CSS/JS (zero external CDNs, CSP-safe, Swagger CSP scoped to `/api/v1/docs`), natural role labels (`Admin`, `Manager`, `Sales`, `Dispatcher`, `Warehouse`, `Finance`), flexible `DD/MM/YYYY` & kg-only public `/request` normalization, double-submit `los_csrf` cookie, role-scoped Operations tabs (`REQ` search/filter/completeness/timeline, `ORD` PDF/debt/409 over-collection guard test, `DSP` shared bookings/rentals/eligible-vehicles/maintenance guard test, `WHS` per-unit ledger detail), 1-click ADM Stage 2 / Kill Switch toggle, and 8-button browser AI Demo Workbench.
- **Stage 2 (`ai_enhancement/` — 18/18 APPROVED AI capabilities):**
  - `S0/S3 Knowledge (`OKA-01/02/04`)`: 8 `Business_Documents` Markdown files (`public`/`staff`/`mgr_admin`, ACTIVE vs SUPERSEDED v1.0), H2 chunker, SHA-256 index bundle + `active_index.json` hot-rollback, claim-evidence & version checks.
  - `S4 Intake (`SRI-01..05`)`: ID/plate/qty-safe normalizer, phone/route duplicate detector, rule+LLM classifier (`D-40`), local Vietnamese field extractor + PII masker (`D-35`), completeness-driven clarifier.
  - `S5 Agents (`WAA-01/02/05`)`: Bounded orchestrator, Draft 2020-12 JSON-Schema & RBAC dispatcher, redacted trace, A1 `pending_action` protocol, EOD `I-1..I-6` reconciler.
  - `S6 Docs, Anomalies & Analytics (`IDP-02/04`, `PAD-04/05`, `MAA-01/02/05`, `outbox_consumer`)`: Attachment/PDF consistency & anti-liability summaries, warehouse/booking anomaly flags, semantic `/metrics/{id}` QA, role briefings, `ai_runs`/`ai_feedback`/registry telemetry.
  - `S2/S8 Eval & Security`: 11 zero-leakage synthetic datasets (`dev`/`test`/`holdout`), baseline vs AI eval passing **18/18** on both `test` and `holdout` splits (`ai_enhancement/artifacts/evaluation_report_*.md`, `model_cards.md`), 7/7 Stage 2 tests + 14/14 live `8000↔8100` AI slots passing.

## Deliverables
- [PROJECT_REPORT.md](PROJECT_REPORT.md) · [DEMO_SCRIPT.md](DEMO_SCRIPT.md) · [DEFERRED_AI_FEATURES_REPORT.md](DEFERRED_AI_FEATURES_REPORT.md) · [README.md](README.md) · [presentation/Logistics_Operations_AI_Presentation.pptx](presentation/Logistics_Operations_AI_Presentation.pptx) · [presentation/SPEAKER_NOTES.md](presentation/SPEAKER_NOTES.md) · [docs/15_STAGE2_OVERHAUL_RUNBOOK.md](docs/15_STAGE2_OVERHAUL_RUNBOOK.md)

## Next
- **Stage 2 Overhaul (`D-50`..`D-54`, `WAA-06`):** Execute phased overhaul per [docs/15_STAGE2_OVERHAUL_RUNBOOK.md](docs/15_STAGE2_OVERHAUL_RUNBOOK.md) (`P-1` Baseline → `P0` Gateway security → `P1` Honest eval & `P2` Honest demo → `P3` Agent Trace UI → `P4` Dynamic Bounded ReAct Agent `WAA-06` → `P5` Cleanup & docs).
- **Locked decisions:** `D-50` (`WAA-06`), `D-51` (gateway hardening + loopback-only behind port 8000 proxy), `D-52` (honest eval/demo), `D-53` (step-driven runs for 60 s TTL), `D-54` (signed `roles`/`feature_key` in delegation JWT). Only `Q-25` (default Gemini model) remains open pending `P1.4` live probe.
