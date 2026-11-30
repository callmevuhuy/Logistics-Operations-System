# HANDOFF — living state (overwrite each session; keep ≤1 page)

Updated: 2026-11-30 by Antigravity
Active milestone: **Phase 1 COMPLETE (`M0 → M10 DONE`)**
Last completed milestone: **M10** (`DB-WP5`, NFRs, security/RBAC sweeps, backup/restore & runbook)
Branch / commit / tag: `main` (tagged `phase1-v1.0.0`; Alembic head = `0011_fix_outbox_event_type_regex`)

## Environment
Python 3.12 (`.venv`, zero AI/LLM dependencies in Phase 1) · PostgreSQL 16.16 running locally (`logistics_ops`, `logistics_ops_test`) · Least-privilege DB roles (`logistics_app` owner/migrations, `app_rw` runtime/tests, `app_ro_analytics` read-only exports) · `.env` local (gitignored)

## Phase 1 Summary (M0 → M10)
- **Database (`M0b` + `0011`):** 50 tables, 32 triggers, 7 views, strict column/table grants, native sequences (`fn_next_code`), exclusion constraints & deferred evidence triggers.
- **Core & Public (`M1 → M3`):** Auth/sessions/lockout/idle/first-login, user/role admin (`LAST_ADMIN_PROTECTED`), scoped audit (`MGR` vs `ADM`), Stage 2 `SERVICE` credentials & delegation tokens, feature flags (`ai.enabled`), catalogs, customers (`DUPLICATE_CUSTOMER`), internal & incomplete intake (`D-17`/`D-42`), responsive CMS site (`nh3`), public intake/tracking (`NEG-01/02/03/21/22/23`).
- **Commercial & Financial (`M4 → M5`):** Versioned quotes + Vietnamese ReportLab PDF, atomic quote acceptance -> `ServiceOrder` + operational init (`NFR-05`), surcharges (`MGR` decision), pre-execution cancellation, append-only payments & single-whole-amount reversals, debt/due-date history (`NEG-04/05/16..20`).
- **Operations (`M6 → M8`):** Shared transport+rental calendar (`resource_bookings` GIST exclusion & `IN_USE` locks), freight trips/milestones/incidents/extensions (`TRN-01..05`), rental holds/swaps/handover & return reports with mandatory attachments & notes (`RNT-01..05`), transshipment warehouse ledger (`trg_whs_post`), linked warehouse->transport outbound, `MGR` stock adjustments, explicit lot close (`WHS-01..06`, `E2E-01/02/03`).
- **Reporting, NFRs & Release (`M9 → M10`):** Role-scoped dashboard + `/api/v1/metrics/{id}` (`H-08`), formula-safe CSV exports (`ADM-06`), audit & flag web UI, UAT/perf seeds (`DB-WP5`), backup/restore invariants (`NFR-09`), `docs/runbook.md`, parameterized RBAC/security/perf test sweeps.

## Next
Phase 1 is closed (`3356bde` README rewritten; tag `phase1-v1.0.0`). Stage 2 scope is locked at **18 / 28 APPROVED AI features** (`D-45`) with planned **Gemini API** integration (`D-46`), ready to begin **S0 → S1** (`ai_enhancement/` + Phase 1.1 `H-09` slot proxy) per `AGENTS_STAGE2.md`.
