# 06 — Decisions, Assumptions, Open Questions (append-only)

Status: ACCEPTED (default, owner may override) | OPEN. When the owner overrides, add a new entry; never rewrite history.

## Accepted decisions
| ID | Decision | Why |
|---|---|---|
| D-01 | Stack: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, Pydantic v2, Jinja2+HTMX | Exclusion constraints/row locks needed for BR-08/NFR-05; SQLite cannot meet NFR-04/05 |
| D-02 | Sync SQLAlchemy + sync endpoints | Simpler transactions; load (50+200 sessions) is modest |
| D-03 | Modular monolith, API-first (`/api/v1`) + server-rendered UI over the same services | NFR-10 contract + simple ops + Phase 2 can wrap the API |
| D-04 | Money BIGINT VND; quote quantity Decimal(12,3) allowed; line total = ROUND_HALF_UP(qty × unit price) to đồng | BR-03 silent on fractional qty/rounding mode (see Q-03) |
| D-05 | Store UTC `timestamptz`; display Asia/Ho_Chi_Minh; validity/due dates are local dates | SRS §1.1, BR-04 |
| D-06 | MGR sees all audit; ADM sees audit only for auth/role/catalog/CMS objects | SRS gives MGR audit; ADM "no implicit business rights" |
| D-07 | Transport trip has `pickup_is_warehouse` flag; warehouse→transport link requires true | WHS-04 needs "pickup point is the warehouse" but SRS defines no identifier |
| D-08 | Request detail stored in typed per-service tables (not free JSON) | Searchable, validatable, AI-friendly later |
| D-09 | Cancel flow has a `cancel_request` record (SAL proposes, MGR confirms with reason) | SAL-09 "SAL gửi đề nghị hoặc MGR mở thao tác hủy" |
| D-10 | Server-side sessions in DB; role revoke/lock effective on the next request | ADM-01/02, NFR-02 |
| D-11 | Public token: 256-bit random (≥128 required), SHA-256 hash stored, sent only in POST body/header, shown once; same token serves request and its order | NFR-03, PUB-04 |
| D-12 | Optimistic locking via `version`; 409 on stale save | SRS §5 |
| D-13 | Attachments on local volume outside web root, metadata in DB, magic-byte check | NFR-07 |
| D-14 | UI language Vietnamese (strings centralized, i18n-ready); code/identifiers/docs for agents in English | Business users are Vietnamese |
| D-15 | First admin created by CLI `create-admin` with env-provided password, forced change on first login; no default credentials | ADM-01 |
| D-16 | Domain-event outbox written now, unused by Phase 1 features | Phase 2 readiness |
| D-17 | **INTERNAL requests may be saved with missing service fields; the exact missing fields are recorded** (`service_requests.intake_missing_fields`, immutable, + audit). WEBSITE requests must be complete (PUB-02). Contact basics (name, contact person, phone) always required. A quote cannot be SENT until `fn_request_missing_fields` is empty | Owner decision on ERD review; SAL-02 says info is completed before quoting |
| D-18 | Schema is created by one baseline migration group (`0001–0010`) in the M0b DB gate; milestones add logic/seed; later changes are `0011+` revisions with doc 09 updated | v1 per-milestone creation broke FK order and SAL-06 needs order/ops tables at M4 |
| D-19 | No identity-document copies are stored; `attachments` has no `ID_DOCUMENT` category or retention column | RNT-03; re-introduce only via a new decision + retention policy |
| D-20 | Human codes come from native PostgreSQL sequences (`fn_next_code`), gaps allowed | Avoids row-lock contention of a counter table (NFR-04) |
| D-21 | Exclusive-arc FKs replace polymorphic references (`resource_bookings`, `attachments`); mandatory evidence via deferred constraint triggers | Referential integrity, no circular evidence FK |
| D-22 | `service_orders.collected_total` and `approved_surcharge_total` are maintained only by `trg_order_totals_sync`; `CHECK (collected_total <= quoted_amount + approved_surcharge_total)` guards BR-13 | DB-level over-collection protection |
| D-23 | `lot_lines.on_hand` is written only by `trg_whs_post`; ledger reconciliation (I-1) is a standing test | BR-11 under concurrency |
| D-24 | DB roles `app_owner` / `app_rw` / `app_ro_analytics` with column-level grants; app never connects as owner/superuser | Triggers are a second line of defense; Phase 2 read-only access |
| D-25 | Idempotency unique key is `(scope, actor_key, idempotency_key)`; public receipt token stored only encrypted (`response_secret`, TTL ≤ 1 h), never in `response_body` | NFR-03/08; v1 design could leak the token |
| D-26 | `docs/09_ERD_AND_DB_DESIGN.md` v2 is the schema authority; other docs only point to it | Single source of truth |
| D-27 | Adjustment document types are `ADJUST_REDUCE_INBOUND` / `ADJUST_REVERSE_OUTBOUND` | Names match `adjustment_requests.adjustment_type` and the stock effect |
| D-28 | Stage 2 AI is a separate service/package (`ai_enhancement/`) with its own database; Phase 1 never imports it and it never imports Phase 1 internals | "Phase 1 as an independent running app" |
| D-29 | Stage 2 automation level is A0/A1 only; AI has no write access to Phase 1 business data; humans commit through normal endpoints; agent proposals use `pending_action` confirmed by the human | Proposal §2.2, §5 |
| D-30 | Delegated authority: service key + ≤60 s delegation JWT minted by Phase 1; effective rights = user's live roles ∩ read-only scopes; audit records `on_behalf_of_user_id` | Proposal §3 "quyền hiệu lực của người dùng hoặc service account tối thiểu" |
| D-31 | AI runtime reads via Phase 1 API; events via `outbox_events`; batch/training via anonymized `ai_export_*` views | No DB coupling, row-level authorization reused |
| D-32 | Status-change events are emitted by a generic DB trigger (#31) plus service domain events; payloads are allowlisted and PII-free | Reliable features/metrics without PII |
| D-33 | AI-assisted human writes carry `entry_source = AI_ASSISTED` + `ai_run_id` (clarifications, communication logs, audit) | AINFR-01/04 traceability |
| D-34 | `privacy_notice_version` is stored on website requests; AI evaluation/training use of customer text needs Data Steward clearance; no fine-tuning on personal data by default | Proposal §2.2, §5 |
| D-35 | Identifiers (phone, email, plate, codes, amounts, dates, quantity+unit) are extracted by local deterministic rules and kept verbatim; LLMs see masked text; the gateway re-links values | Resolves SRI-04 vs data minimisation |
| D-36 | Default AI tech: Python/FastAPI, separate PostgreSQL DB + pgvector, provider-agnostic LLM adapter, multilingual embeddings chosen by Recall@5, own eval harness and tracing — all subject to Q-16 and evaluation | Same stack, minimal new infrastructure |
| D-37 | The MAA-01 semantic layer = Phase 1 `v_dashboard_*` views via a `/metrics` endpoint with role scoping; no free SQL | Proposal MAA-01 |
| D-38 | AI requirements follow the lifecycle PROPOSED → APPROVED → IN_BUILD → IN_EVAL → PILOT → LIVE/RETIRED with a card (doc 14); doc 10 holds the initial scoring and tiers | Proposal §7 |
| D-39 | Feature flag keys `ai.enabled` (global) and `ai.<requirement_id>.enabled`; `allowed_roles` for pilots; Phase 1 proxy honors flags even when the AI service is down | AINFR-07 |
| D-40 | WAA-03 (complaints) and WAA-04 (change requests) are deferred until the Process Owner defines the process/entity (Phase 1 has none); SRI-03 intent labels "complaint/change" are labels only | Gap between Stage 2 and Phase 1 scope |
| D-41 | Website warehouse requests (`PUB-02`) require `expected_inbound_at` only; `expected_outbound_at` is optional (resolves `Q-11`) | Owner confirmation (2026-11-30) |
| D-42 | Incomplete `INTERNAL` requests (`D-17`) still require contact basics (customer/org name, contact person, phone) per SRS §5 (resolves `Q-12`) | Owner confirmation (2026-11-30) |
| D-43 | Local PostgreSQL 16 role mapping: `logistics_app` acts as `app_owner` (migrations/object owner), `app_rw` for runtime & `tests/db`, `app_ro_analytics` for read-only reporting/Stage 2 exports | Local DB setup confirmed with owner (2026-11-30) |
| D-44 | Relax `outbox_events.ck_outbox_event_type` prefix to `^[a-z_]+(\.[a-z_]+)+$` via migration `0011` | Trigger #31 emits `cancel_request.status_changed`, which contains an underscore before the dot |
| D-45 | **Stage 2 Approved Scope (18/28 AI requirements):** Approve `SRI-01..05` (5), `OKA-01/02/04` (3), `IDP-02/04` (2), `PAD-04/05` (2), `WAA-01/02/05` (3), `MAA-01/02/05` (3). Defer 10 high-risk/blocked items (`IDP-01/03`, `OKA-03`, `PAD-01/02/03`, `WAA-03/04`, `MAA-03/04`) | Owner approval (2026-11-30): target ~2/3 scope with highest success probability & lowest data/entity risk |
| D-46 | **Stage 2 LLM Provider:** Plan external Gemini API integration behind provider-agnostic `LLMClient` adapter with strict local PII masking (`D-35`), JSON schema output, token budget limits, and manual kill-switch fallback | Owner direction (2026-11-30) resolving `Q-16` direction |
| D-47 | **Academic Project Mode & Mandatory Dual-Backend (`gemini` + `rule` offline):** Treat this project as an academic/mock system using synthetic/UAT data (`seed_uat.py`), allowing Gemini Developer API (AI Studio free/dev tier) and streamlined non-enterprise sign-offs while **strictly preserving all SRS/BR business rules, PII masking (`D-35`), A0/A1 no-direct-write safety (`D-29`), RBAC delegation (`D-30`), and evaluation/security rigor**. Stage 2 must run in both `gemini` mode and zero-network deterministic `rule` offline mode | Owner clarification (2026-11-30) resolving `Q-16`/`Q-17`/`Q-20` pragmatically for academic delivery |
| D-48 | **Approved Reuse Inventory for Stage 2 (`ai_enhancement/`):** Re-implement cleanly for the Logistics domain selected proven patterns from two prior repos — (1) `AI Agent Development`: dual-backend `rule`+`gemini` gateway (`TurnBudget`, `LLMCallMeta`, Post-Generation Guard), bounded `orchestrator`, server-side JSON-Schema/RBAC `dispatcher`, redacted `trace`, RAG `versioning` (`ACTIVE` vs `SUPERSEDED`) & `claim_evidence_check`; (2) `RAG ( Done )`: versioned H2 chunker + SHA-256 `active_index.json` hot-rollback + offline Vietnamese word/char-trigram embedder, local Vietnamese entity/phone/address/qty extractor (`D-35`), Vietnamese prompt-injection `SAFETY_PATTERNS` & clause splitter, JSONL dev/holdout eval harness. Exclude travel/e-commerce domain logic, SQLite `mock_systems/`, React frontend, and any direct DB-write paths | Owner approval (2026-11-30) after codebase audit |
| D-49 | **Gemini API Hardening Playbook (Lessons from Travel Agent `llm.py`):** Every Gemini integration in `ai_enhancement/` must enforce: (1) explicit `HttpOptions(client_args={"timeout": ...}, retry_options=HttpRetryOptions(attempts=1))` to prevent hidden SDK retry stalls; (2) JSON Schema Draft 2020-12 → Gemini OpenAPI Schema converter (strip `additionalProperties`/`allOf`, map nullable unions, validate via `types.Schema.model_validate`) + `400 INVALID_ARGUMENT` fallback to plain JSON prompt with fence stripping; (3) model-aware `ThinkingConfig` (`thinking_budget=0` on 2.5 Flash; `ThinkingLevel.LOW/MINIMAL` on 3.x/4.x) + automatic retry without `thinking_config` on 400; (4) live model discovery (`models.list`) + multi-hop failover (≤4 hops) on 404/503/504 + fast `/api/llm/check` probe; (5) regex API key redaction (`AIza...` → `[REDACTED_KEY]`) in all errors/telemetry; (6) Round-1 deterministic safety gate BEFORE API calls and truthful `backend="rule"` telemetry when Gemini is not invoked | Owner experience & full code audit of `AI Agent Development/src/travel_agent/llm.py` (2026-11-30) |

## Assumptions (SRS silent)
- A-01 Referenced POL/SOP/TPL/FAQ/GUIDE/ORG documents are not available; rules are taken only from the 9 SRS PDFs. Templates (handover/receipt forms) are implemented with fields named in SRS user stories.
- A-02 "Quản lý vận hành" (RNT-05) = role MGR.
- A-03 DSP sees customer name/phone/receiver only for transport/rental orders; WHS only for warehouse orders and linked trip delivery data; FIN sees customer name and order values.
- A-04 Public intake never creates a Customer; SAL reconciles (PUB-02).
- A-05 Vehicle types and units come from catalogs (ADM-03); vehicle `capacity_kg` is the declared load limit.
- A-06 Evidence/attachments retained indefinitely until a retention rule is approved; no ID-document copies stored (RNT-03).
- A-07 Company, contact and service content comes from CMS seed data written by us (GUIDE-PUB-001 not provided).

## Open questions (owner to answer; default applies meanwhile)
| ID | Question | Default in code |
|---|---|---|
| Q-01 | Can the missing POL/SOP/TPL/FAQ/GUIDE/ORG documents be provided? | Build from SRS only |
| Q-02 | When a trip/rental extension (new expected end) conflicts with a future booking: store it or not? | Do not apply; show conflicting bookings; vehicle stays blocked by actual-state rule (BR-09); extension stored as `proposed_end` for DSP to resolve |
| Q-03 | Fractional quantities and rounding mode for quote lines? | D-04 |
| Q-04 | Exact per-role field visibility of customer data (A-03)? | A-03 |
| Q-05 | Is an APPROVED surcharge on a never-started order really a cancel blocker (SAL-09 says yes)? | Yes, block |
| Q-06 | Production hosting (cloud/on-prem), domain, TLS, backup storage target? | Docker Compose + Caddy, local backup dir |
| Q-07 | Quote PDF branding/legal text/company details? | Neutral template, company data from CMS |
| Q-08 | Retention period for evidence files? | Indefinite (A-06) |
| Q-09 | Delay thresholds ("quá hạn") use planned end only, no grace? | No grace |
| Q-10 | Should a lost-token reissue notify the customer by any channel? | No (out of scope), SAL tells customer manually |
| Q-11 | Warehouse requests from the website: is `expected_outbound_at` required, or only `expected_inbound_at`? (PUB-02 says "thời gian nhập/xuất dự kiến") | RESOLVED → D-41 (only `expected_inbound_at` required) |
| Q-12 | For INTERNAL incomplete requests, may contact basics (name/contact person/phone) also be missing? | RESOLVED → D-42 (No — always required per SRS §5) |
| Q-13 | `audit_log` retention: how long are old monthly partitions kept online before archive? | 24 months online, then detach/archive |
| Q-14 | Can you provide "Yêu cầu Mock Project Stage 2" (mandatory scope, rubric, deadline)? | RESOLVED → D-45 (18/28 approved Stage 2 requirements locked in) |
| Q-15 | Can you provide `Business_Documents` (policy/SOP/template/FAQ/company profile)? (same as Q-01, now blocking OKA/WAA) | Package ACTIVE v1.0 baseline pack from SRS + CMS in S0 for `OKA-01/02/04` & `WAA-01/02` unless real docs provided |
| Q-16 | May LLM/embedding services be hosted externally? Budget? Local GPU? | RESOLVED → D-46 + D-47 + D-49 (Gemini Developer API + mandatory offline `rule` backend + local PII masking behind `LLMClient`) |
| Q-17 | Who plays Product Owner, Process Owner, Data Steward, labelers? | RESOLVED (Academic mode, D-47) → Project owner + AI assistant share roles; synthetic golden sets reviewed explicitly per card |
| Q-18 | Is there real historical data, or only synthetic? | Synthetic/UAT only (academic project, D-47), labelled as such in model cards |
| Q-19 | Team size and calendar for Stage 2? | Academic milestone-based execution (`S0 → S8`, no fixed calendar conversion) |
| Q-20 | Does the current data-use notice cover AI processing? Retention of traces/datasets? | RESOLVED (Academic mode, D-47) → No real customer PII; synthetic/UAT data only, while keeping local PII masker & privacy notice versioning active in code |
