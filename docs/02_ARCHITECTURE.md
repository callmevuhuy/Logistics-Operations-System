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

## 4. Data model (key tables)
- identity: `user`, `role`, `user_role`, `session`, `login_attempt`
- reference: `catalog_vehicle_type`, `catalog_unit`, `company_contact`, `warehouse_info`, `cms_page`
- sales: `customer`, `service_request` (+ `request_transport`, `request_rental`, `request_warehouse`, `request_warehouse_line`), `request_clarification` (append-only, preserving original intake), `communication_log`, `request_token` (hash, status, issued_by, reason), `quote`, `quote_line`, `quote_response` (evidence), `service_order` (snapshot JSONB of quote/customer/scope, due_date), `surcharge`, `cancel_request`
- resources: `vehicle`, `driver`, `resource_booking` (vehicle_id, driver_id?, range, source_type, source_id, status HELD/IN_USE/RELEASED, actual_released_at)
- ops: `transport_trip`, `trip_milestone`, `incident`, `rental_record`, `handover_report` (HANDOVER/RETURN), `handover_report_note` (append-only supplementary notes)
- warehouse: `warehouse_lot`, `lot_line` (unit fixed, planned_qty, on_hand), `warehouse_document`, `warehouse_document_line` (source_line_id for adjustments), `adjustment_request`
- money: `payment` (POSTED/REVERSED + `reverses_payment_id` unique)
- cross-cutting: `attachment`, `audit_log` (append-only), `idempotency_record`, `outbox_event`, `sequence_counter`, `public_rate`

### Hard constraints to implement in DB (not only in code)
- `service_order.service_request_id` UNIQUE (BR-05)
- partial UNIQUE `quote(request_id) WHERE status='SENT'` (BR-04)
- `EXCLUDE USING gist (vehicle_id WITH =, tstzrange(start_at,end_at,'[)') WITH &&) WHERE status IN ('HELD','IN_USE')`; same for driver (needs `btree_gist`)
- `CHECK (end_at > start_at)`; `CHECK (on_hand >= 0)`; `CHECK (amount > 0)`; money columns BIGINT
- UNIQUE `payment(reverses_payment_id)`; UNIQUE `payment(order_id, reference)` where method = BANK_TRANSFER and status POSTED
- UNIQUE `idempotency_record(scope, key)`
- Triggers: block UPDATE/DELETE on `audit_log`; block DELETE and immutable-column UPDATE on `POSTED` warehouse documents, `POSTED` payments (allowing only `status: POSTED -> REVERSED` when linked to a reversal record), and non-`DRAFT` quotes (allowing only valid `SENT -> ACCEPTED | REJECTED | SUPERSEDED` status transitions); block change of `code` columns
- Indexes for NFR-04: order(status, created_at), order(customer_id), payment(order_id), doc_line(lot_line_id), booking(vehicle_id, range), request(status, assignee), code columns (trigram optional)

## 5. Concurrency recipes
- Quote accept: `SELECT ... FOR UPDATE` on quote+request → verify SENT/not expired → set ACCEPTED, insert order + operational record + request CONFIRMED in one transaction; unique constraint is the last line of defense; on duplicate return existing order.
- Hold/assign: insert booking inside transaction; catch exclusion violation → 409 "resource no longer available". Change-assignment: new booking inserted and old released in one transaction; failure keeps the old one.
- Post outbound: lock `lot_line` rows ordered by id → check `on_hand >= qty` → decrement + mark POSTED; loser stays DRAFT and sees fresh stock.
- Payment: lock order row → recompute outstanding → insert → recompute status.
- Reversal: unique constraint + status check.
- Every mutation with Idempotency-Key: insert `idempotency_record` first; replay returns stored response.

## 6. Cross-cutting
- **Clock:** `core.clock.now()` injectable; tests freeze time (overdue, expiry, 23:59:59 boundary).
- **Audit:** `audit.record(actor, obj, action, before, after, reason)` in the service transaction; sanitized values only.
- **Outbox:** `outbox_event(type, aggregate, payload, created_at)` inserted with business change (unused in Phase 1 except dashboard/debug; used by Phase 2).
- **Errors:** `AppError(code, http, fields)`; global handler → envelope with `correlation_id`; correlation id in every log line.
- **Files:** `attachment` metadata + file on volume outside web root; download endpoint checks permission of the owning object.
- **PDF:** quote PDF via ReportLab with bundled Unicode font; immutable once SENT (store generated hash).
- **Rate limiting:** Postgres-backed counters (`login_attempt`, `public_rate`), keyed by IP/account.
- **Config:** env vars (pydantic-settings), `.env.example` only; secrets never in repo.

## 7. Deployment
Docker Compose: `app` (gunicorn+uvicorn workers), `db` (Postgres), `proxy` (Caddy, HTTPS), volumes for DB and uploads. `/healthz` (liveness) and `/readyz` (DB). Alembic on release. Release = git tag; UAT and prod use identical tag. Backup script: pg_dump + uploads archive daily; `restore_check.py` restores into a scratch DB and reconciles ≥1 order per service with its documents. Runbook + rollback in `docs/runbook.md` (produced in M10).

## 8. Testing architecture
pytest with real PostgreSQL (testcontainers or compose service). Layers: unit (rules/state/money), integration (service + DB), API permission matrix (parametrized role × endpoint), concurrency (threads/processes with barriers), e2e (E2E-01/02/03 through API, plus Playwright smoke for UI), negative (NEG-01..24 file per id), perf (Locust). See `05_TEST_PLAN.md`.
