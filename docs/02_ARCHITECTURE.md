# 02 — Architecture

## 1. Style
Modular monolith, API-first, server-rendered UI. One deployable (app + PostgreSQL + file volume + reverse proxy). Chosen for correctness under concurrency (single DB transaction boundary), low ops cost for a 1-company system, and easy later wrapping by Phase 2 services.

## 2. Layers
`router (api/web)` → `service (use case, transaction, permission check, audit, idempotency)` → `models/queries`. Policies (`policy.py`) answer "may actor X do action Y on object Z" and are called by services, not routers. `state.py` holds transition tables. Cross-module needs go through the other module's service (e.g., orders.cancel → resources.release_for_source).

Two front doors over the same services:
- `/api/v1/...` JSON REST, OpenAPI documented (NFR-10), session cookie auth + CSRF for browsers; also usable by tests and (later) a SERVICE actor.
- `/` and `/internal/...` HTML (Jinja2 + HTMX) calling services directly. The UI never queries the DB itself.

## 3. Module map and dependencies
core → auth → admin/catalogs → customers → requests → quotes → orders(+surcharges) → payments; resources → transport, rental; warehouse (links to transport via order id); public_site (CMS, intake, lookup) depends on requests/orders read-models; dashboard/exports read-only over everything; audit & outbox in core.

## 4. Data model
The full schema (50 tables, constraints, triggers, views, DB roles, migration plan, DB test catalogue) is defined in **`09_ERD_AND_DB_DESIGN.md` (v2)** — that file is authoritative; do not duplicate or paraphrase table definitions elsewhere. Table names are plural snake_case (`service_orders`, `request_tokens`, `warehouse_document_lines`, …).

Design principles behind it (what code must respect):
- **The database enforces invariants, the service layer orchestrates.** Unique/partial-unique indexes, exclusion constraints, composite FKs and CHECKs carry BR-05, BR-07/08/09, BR-10/11, BR-13/14; triggers carry the cross-row rules (doc 09 §4.1). Services translate DB errors (stable `P0001` message codes such as `STOCK_INSUFFICIENT`, `OVER_COLLECTION`, `BOOKING_CONFLICT`) into the standard error envelope (HTTP 409/422).
- **Single writers for derived numbers:** `lot_lines.on_hand` (only `trg_whs_post`), `service_orders.collected_total` / `approved_surcharge_total` (only `trg_order_totals_sync`). App code reads them, never writes them.
- **Derived, not duplicated:** current vehicle/driver of a trip or rental comes from the active `resource_bookings` row; payment status, outstanding, overdue come from `v_order_balance`.
- **Exclusive-arc FKs** instead of polymorphic `type/id` pairs (`resource_bookings`, `attachments`).
- **Append-only history:** audit, communication/clarification logs, milestones, handover reports/notes, quote responses, due-date history, attachments, outbox.
- **Intake completeness (D-17):** WEBSITE requests strictly complete; INTERNAL may be incomplete with `intake_missing_fields` recorded; quote SEND blocked until complete.
- **Session context for triggers:** every transaction runs `SET LOCAL app.actor_id/app.actor_type/app.correlation_id` (+ `app.change_reason` when a reason is mandatory).
- **DB roles:** runtime uses `app_rw` (no DDL, restricted DELETE, column-level UPDATE limits); migrations use `app_owner`; reporting/Phase 2 uses `app_ro_analytics`.

## 5. Concurrency recipes
- Quote accept: `SELECT ... FOR UPDATE` on quote+request → verify SENT/not expired → set ACCEPTED, insert order + operational record + request CONFIRMED in one transaction; unique constraint is the last line of defense; on duplicate return existing order.
- Hold/assign: insert booking inside transaction; catch exclusion violation → 409 "resource no longer available". Change-assignment: new booking inserted and old released in one transaction; failure keeps the old one.
- Post outbound: service sets the document `DRAFT → POSTED`; `trg_whs_post` locks `lot_lines` ordered by id and applies the deltas; `CHECK (on_hand >= 0)` rejects overdraw (→ 409 `STOCK_INSUFFICIENT`); the loser stays DRAFT and sees fresh stock.
- Payment: insert the `payments` row; `trg_order_totals_sync` updates `service_orders.collected_total` (the UPDATE row-locks the order, serializing per order); the order's `CHECK (collected_total <= quoted_amount + approved_surcharge_total)` rejects over-collection (→ 409 `OVER_COLLECTION`).
- Reversal: `trg_payment_guard` (source is a POSTED PAYMENT, same order/amount/method) + `UNIQUE(reverses_payment_id)` + composite same-order FK; whole amount only.
- Every mutation with Idempotency-Key: insert `idempotency_records` first (unique `(scope, actor_key, idempotency_key)`); replay returns the stored response; a different payload with the same key → 422. The public receipt token is returned from the encrypted `response_secret` (TTL ≤ 1 h), never from `response_body`.

## 6. Cross-cutting
- **Clock:** `core.clock.now()` injectable; tests freeze time (overdue, expiry, 23:59:59 boundary).
- **Audit:** `audit.record(actor, obj, action, before, after, reason)` in the service transaction; sanitized values only.
- **Outbox:** `outbox_events` (with `txid`) inserted in the same transaction as the business change (unused by Phase 1 features; Phase 2 consumers poll only rows older than the snapshot xmin to avoid out-of-order visibility).
- **Errors:** `AppError(code, http, fields)`; global handler → envelope with `correlation_id`; correlation id in every log line.
- **Files:** `attachment` metadata + file on volume outside web root; download endpoint checks permission of the owning object.
- **PDF:** quote PDF via ReportLab with bundled Unicode font; immutable once SENT (store generated hash).
- **Rate limiting:** Postgres-backed counters (`login_attempt`, `public_rate`), keyed by IP/account.
- **Config:** env vars (pydantic-settings), `.env.example` only; secrets never in repo.

## 7. Deployment
Docker Compose: `app` (gunicorn+uvicorn workers), `db` (Postgres), `proxy` (Caddy, HTTPS), volumes for DB and uploads. `/healthz` (liveness) and `/readyz` (DB). Alembic on release. Release = git tag; UAT and prod use identical tag. Backup script: pg_dump + uploads archive daily; `restore_check.py` restores into a scratch DB and reconciles ≥1 order per service with its documents. Runbook + rollback in `docs/runbook.md` (produced in M10).

## 8. Testing architecture
pytest with real PostgreSQL (testcontainers or compose service). Layers: unit (rules/state/money), **db** (constraint/trigger tests run as `app_rw`, doc 09 §7), integration (service + DB), API permission matrix (parametrized role × endpoint), concurrency (threads/processes with barriers), e2e (E2E-01/02/03 through API, plus Playwright smoke for UI), negative (NEG-01..24 file per id), perf (Locust). See `05_TEST_PLAN.md`.

## 9. Stage 2 (AI) boundary
The AI service is a separate deployable (`ai_enhancement/`, own database) that never imports Phase 1 code. It reads Phase 1 only through (a) `/api/v1` with a service key + short-lived delegation token (effective rights = user's live roles ∩ read-only scopes), (b) `outbox_events` (allowlisted, PII-free), (c) anonymized `ai_export_*` views for batch/training. It never writes business data; humans commit through the ordinary endpoints with `entry_source = AI_ASSISTED`. Phase 1 renders AI output only through flag-gated slots served by an AI proxy router (Phase 1.1) and keeps working when the AI service is down. Full contract: `12_AI_INTEGRATION_CONTRACT.md`; AI design: `13_STAGE2_AI_ARCHITECTURE.md`.
