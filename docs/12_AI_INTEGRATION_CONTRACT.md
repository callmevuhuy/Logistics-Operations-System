# 12 — AI Integration Contract (Phase 1 app ↔ Stage 2 AI service)

Status: v1.0, binding for both sides. Phase 1 is an independent production application (D-28); Stage 2 adds AI features around it. This contract lists exactly what Phase 1 exposes and what the AI side may and may not do. Source requirements: `srs_stage2/00_Overall_Proposal.pdf`, `01_AI_Requirements.pdf`; analysis in `10_STAGE2_AI_ANALYSIS.md`.

## 1. Principles

| # | Principle | Consequence |
|---|---|---|
| P1 | **Automation level A0/A1 only** (D-29) | AI never writes business data. Humans commit through normal Phase 1 endpoints |
| P2 | **Acts with the user's authority** (D-30) | Runtime AI calls carry a delegation token; effective rights = user's *live* roles ∩ credential scopes; scopes are read-only |
| P3 | **No coupling through the database** (D-31) | Runtime reads via Phase 1 API; events via `outbox_events`; batch/training via anonymized `ai_export_*` views on `app_ro_analytics` |
| P4 | **Facts come from code** | Money, stock, schedule, status come from API/queries/views, never from an LLM |
| P5 | **Content is data, not instructions** | Customer text and retrieved documents never grant tool use; AI tools are read-only |
| P6 | **Minimise personal data** (D-35) | Identifiers are extracted by local rules; LLMs see masked text; events carry no PII |
| P7 | **Failure never blocks the core** | AI slots fail closed to "unavailable"; flags can switch any feature off even when the AI service is down |
| P8 | **Everything AI-assisted is traceable** | `entry_source = AI_ASSISTED` + `ai_run_id` on the committing write; audit stores delegation |

## 2. Topology

```mermaid
flowchart LR
  B[Browser] --> P1[Phase 1 app<br/>UI + API + AI proxy]
  P1 -- "slot request + delegation JWT" --> GW[AI gateway]
  GW --> NLP[NLP/ML]
  GW --> KS[Knowledge service]
  GW --> AG[Agent orchestration]
  GW -- "service key + delegation JWT (read-only)" --> P1API[Phase 1 /api/v1]
  P1DB[(Phase 1 DB)] -- outbox_events --> ING[Event ingestion]
  P1DB -- ai_export_* views --> BATCH[Batch/training jobs]
  ING --> AIDB[(AI database)]
  NLP --> AIDB
  KS --> AIDB
  AG --> AIDB
  GW --> LLM[LLM / embedding provider]
```
The browser talks only to Phase 1. The AI gateway is never exposed publicly and never receives the user's session cookie.

## 3. Authentication and authorization

1. **Service credential (H-01).** A `SERVICE` user owns a row in `service_credentials` (`key_hash`, `scopes`, `expires_at`). Key = ≥256-bit random, shown once, sent as `Authorization: Bearer <key>`. Scopes are read-only (`read:requests`, `read:orders`, … see doc 09 #48b). Revocation takes effect on the next request.
2. **Delegation token.** When a user opens an AI slot, the Phase 1 proxy mints a JWT (HS256/EdDSA, secret from env): `iss=phase1`, `aud=ai-gateway`, `sub=<user_id>`, `jti`, `iat`, `exp ≤ 60 s`, `ctx={entity_type, entity_id, slot}`, `run_id` (UUID chosen by Phase 1 for this interaction), plus signed `roles` (user's live role list) and `feature_key` (`D-54`). The AI gateway derives effective roles exclusively from this verified JWT (never from query/body parameters), rejects missing/empty `roles` (`403`) and replayed `jti` at ingress (`401`), and forwards the token to Phase 1 API calls in `X-Delegation`.
3. **Evaluation at Phase 1 API.** For a call with key + delegation: user must be `ACTIVE`; permission = user's *current* roles (union) ∩ credential scopes; object-level checks as normal (NFR-01). Audit rows get `actor_type = SERVICE`, `actor_user_id` = service user, `on_behalf_of_user_id` = human, `ai_run_id`.
4. **Calls without delegation** (scheduled jobs such as the daily brief, end-of-day reconciliation, scoring): allowed only for the credential's own roles ∩ scopes (read-only); never for endpoints that return another user's private data beyond those roles.
5. **No write scopes exist.** A human acting on an AI suggestion uses the ordinary browser session and endpoint. Adding any `write:*` scope needs a decision record and an automation-level change approved by the Product Owner.
6. **Errors:** `401` invalid/expired key or token, `403` insufficient rights, `409` stale state (AI must reload), `429` rate-limited. The AI side must not retry `403/409` blindly.

## 4. Data access

| Need | Allowed path | Not allowed |
|---|---|---|
| Interactive context for one record | Phase 1 `GET /api/v1/...` with delegation | Direct SQL against Phase 1 tables |
| Event/feature history (`PAD-*`, `MAA-*`, metrics) | Consume `outbox_events` (poll rows with `txid` below the snapshot xmin; keep offset in AI DB) | Reading `audit_log` as an event stream |
| Training / evaluation text | `ai_export_*` views: pseudonymized ids, PII columns excluded or hashed, `privacy_notice_version` filter applied, Data Steward approval recorded | `service_requests.initial_*` raw columns, token hashes, sessions, idempotency rows |
| Files (IDP) | `GET /api/v1/attachments?owner_type=...&owner_id=...` & `GET /api/v1/attachments/{id}/download` with delegation (`read:attachments` + permission of the owning object) | Reading the file volume directly |

## 5. Event catalog (`outbox_events`, event_version 1)

All events: `event_type`, `aggregate_type`, `aggregate_id`, `aggregate_code`, `occurred_at`, `actor_type`, `actor_user_id`, `correlation_id`, `payload`. **Payload allowlist = ids, codes, enums, from/to status, amounts (đồng), quantities, timestamps.** No names, phones, emails, addresses, notes or free text; those are fetched via API when needed.

| Event type | Emitted by | Payload keys |
|---|---|---|
| `<aggregate>.status_changed` | trigger #31 (requests, quotes, orders, surcharges, cancel requests, payments, trips, incidents, rentals, lots, documents, adjustments, bookings) | `from`, `to` |
| `request.created` | service | `service_type`, `source`, `intake_missing_count`, `privacy_notice_version` |
| `request.clarified` | service | `field_name`, `entry_source` |
| `request.assigned` | service | `assignee_id` |
| `quote.sent` / `quote.superseded` / `quote.responded` | service | `request_id`, `version_no`, `total_amount`, `valid_until`, `outcome` |
| `order.confirmed` / `order.cancelled` | service | `request_id`, `quote_id`, `service_type`, `quoted_amount`, `due_date`, `committed_start_at`, `committed_end_at` |
| `order.due_date_changed` | trigger #29 | `old_due_date`, `new_due_date` |
| `surcharge.proposed` / `surcharge.decided` | service | `order_id`, `amount`, `decision` |
| `payment.recorded` / `payment.reversed` | service | `order_id`, `amount`, `method` |
| `booking.held` / `booking.released` | service | `vehicle_id`, `driver_id`, `start_at`, `end_at`, `source` (`TRANSPORT`/`RENTAL`) |
| `trip.assigned` / `trip.milestone_recorded` | service | `trip_id`, `vehicle_id`, `driver_id`, `milestone`, `occurred_at`, `entered_at` |
| `incident.opened` / `incident.resolved` | service | `trip_id`, `incident_type` |
| `rental.held` / `rental.handed_over` / `rental.returned` / `rental.completed` | service | `rental_id`, `report_type`, `odometer_km` |
| `whs_doc.posted` | service | `lot_id`, `doc_type`, `line_count`, `total_qty_by_unit` |
| `adjustment.proposed` / `adjustment.approved` / `adjustment.rejected` | service | `source_document_id`, `adjustment_type`, `decision` |
| `warehouse_lot.completed` | service | `lot_id` |
| `attachment.added` | service | `owner_type`, `owner_id`, `mime_type`, `size_bytes` |
| `cms.page_published` | service | `page_type`, `service_type` |
| `security.role_changed` / `security.credential_issued` / `security.credential_revoked` | service | `target_user_id`, `role_code`, `action` |

Tests: DB-38 (status events exist and roll back with the transaction), DB-39 (payload allowlist), integration test per domain event.

## 6. Phase 1 API surface for AI (read-only, `/api/v1`, OpenAPI documented)

- **Lists with filters + keyset pagination** (NFR-06): requests (status, service_type, source, assignee, created range, phone-normalized hash match, text search on code), customers (limited), quotes, orders, trips, rentals, bookings (vehicle, range), lots, documents, payments, incidents, surcharges.
- `GET /requests/{id}/completeness` → `{missing_fields[], intake_missing_fields[]}` (wraps `fn_request_missing_fields`).
- `GET /requests/{id}/timeline` and `/orders/{id}/timeline` → merged status/milestone/clarification/communication history (ids, types, times; text bodies only for users allowed to read them).
- `allowed_actions[]` on `GET /requests|orders|trips|rentals|lots/{id}`: computed by backend policy + state machine (also drives the UI, SAL screens must show valid actions).
- `GET /metrics/{metric_id}` (S6): controlled metrics backed by the `v_dashboard_*` views, with filters and role scoping; no free SQL.
- `GET /feature-flags` (cached by callers ≤ 30 s).
- **Writes used by humans from an AI panel** (ordinary endpoints): record clarification, record communication, update request details. They accept optional body fields `entry_source` (`DIRECT` default | `AI_ASSISTED`) and `ai_run_id` (UUID); Phase 1 stores them opaque and enforces the CHECK pairing (DB-37). Idempotency keys apply as usual.

## 7. UI integration (Phase 1.1, flag-gated)

Phase 1 pages contain **slots**; each slot is a server-side include that calls the AI proxy `GET /ui/ai/slot/{slot}?entity_id=...` and renders the returned sanitized HTML fragment (or nothing).

| Slot | Page | Stage 2 requirements |
|---|---|---|
| `request.detail.assist` | Request detail | SRI-01/03/04/05, SRI-02, WAA-01 |
| `request.list.badges` | Request inbox | SRI-02, SRI-03 |
| `request.detail.knowledge` / `order.detail.assistant` | Detail pages | OKA-01/02/04 |
| `trip.detail.risk`, `payments.list.risk`, `lot.detail.alerts` | Ops/finance | PAD-* |
| `doc.upload.extract` | Evidence/document upload | IDP-* |
| `dashboard.brief`, `dashboard.ask` | Dashboard | MAA-*, WAA-05 |

Rules: slot timeout default 3 s, then render "AI không khả dụng" and continue (AINFR-02); proxy checks `ai.enabled` and `ai.<id>.enabled` (and `allowed_roles`) **before** calling the gateway, so the kill switch works when the AI service is down; fragments carry `data-ai-run-id`; Accept / Edit / Reject buttons post to `POST /ui/ai/feedback` (proxied; AINFR-04); CSP forbids inline script in fragments; all AI text is escaped.

## 8. `pending_action` protocol (agents, WAA-*)

1. Agent proposes a sensitive action → AI DB row `ai_pending_actions` {id, run_id, user_id, target, preview(before/after), expires_at, status}.
2. Slot shows the preview with Confirm / Reject.
3. Confirm → the **browser** calls the normal Phase 1 endpoint (e.g. clarification, communication, or a state operation the user is authorized for) with `Idempotency-Key = pending_action.id`, `entry_source=AI_ASSISTED`, `ai_run_id`.
4. Phase 1 re-checks permission and state, executes or rejects (409 if stale), audits.
5. The proxy reports the outcome to the gateway; pending action closes. Cancellation/refusal/expiry leave Phase 1 untouched.

## 9. Feature flags and kill switch

Keys: `ai.enabled` (global), `ai.<requirement_id>.enabled` (e.g. `ai.sri-01.enabled`). `feature_flags.allowed_roles` restricts pilots. Phase 1 proxy and the gateway both evaluate flags; flipping a flag needs no deploy (AINFR-07). Prompt/model/index rollback is done in the AI registry (doc 13), independent of Phase 1 releases.

## 10. PII and masking policy (gateway)

| Class | Examples | Handling |
|---|---|---|
| Identifiers | phone, email, plate, order/request codes, amounts, dates, quantities+units | Extracted by local deterministic rules; kept verbatim (AINFR-08); never altered by an LLM |
| Direct PII | person/organization names, addresses, free-text notes | Replaced by placeholders (`[NAME_1]`, `[ADDR_1]`) before any external model call; re-linked after |
| Secrets | tokens, keys, password hashes | Never leave Phase 1; never in prompts, traces or events |

Logs/traces store masked text, hashes and references (`entity_type`, `entity_id`), not full records (AINFR-01). Retention for traces and datasets is set by the Data Steward (Q-20).

## 11. Failure and fallback

Timeouts, circuit breaker, bounded retries and cost limits live in the gateway (AINFR-02/06). Phase 1 treats any non-2xx/timeout as "AI unavailable". Long jobs (documents, indexing) run in the AI worker with status, idempotent job keys and rerun on pipeline-version change; they never create duplicate drafts.

## 12. Phase 1 hook work list

| Hook | Deliverable | Milestone | Acceptance |
|---|---|---|---|
| H-01 | `service_credentials`, key issue/revoke screen (ADM), guard trigger | M0b (schema) + M1 (ADM screen, auth) | DB-36, API tests: revoke effective next request |
| H-02 | Delegation verification, `on_behalf_of_user_id` in audit, scope ∩ role evaluation | M1 | Permission matrix tests with delegation; `NEG-21` extended |
| H-03 | `entry_source` / `ai_run_id` accepted on clarification/communication/detail writes | M2 | DB-37; API test of pairing |
| H-04 | Outbox emitter helper (`emit(event_type, aggregate, payload)`), trigger #31, domain events per catalog | M0b + each module's milestone | DB-38/39; DoD: every state change/new fact has an event test |
| H-05 | Feature flags API + `allowed_roles`, ADM flag screen | M1/M9 | Flag tests |
| H-06 | `privacy_notice_version` on public submit; CMS notice versioning | M3 | DB-40 |
| H-07 | `ai_export_*` views + role grants (anonymized) | Stage 2 S2 | Export leak test (no PII columns) |
| H-08 | Read API additions (filters, completeness, timeline, `allowed_actions`, `GET /bookings`, `GET /attachments/{id}/download`, `/feature-flags`, metrics) | M2…M9 + Phase 1.1 (**DONE**) | OpenAPI + permission tests |
| H-09 | AI proxy router (`/ui/ai/slot/{slot}`, `/ui/ai/feedback`) + slot partial (`_ai_slot.html`) | Phase 1.1 (**DONE**) | Slot failure never blocks the page; flag-off renders nothing; `nh3` XSS stripping |

## 13. Versioning

Contract and event schemas are versioned (`event_version`, `/api/v1`). Additive changes allowed; removing/renaming a field or event requires a new version and a deprecation period. The AI side must ignore unknown payload keys.
