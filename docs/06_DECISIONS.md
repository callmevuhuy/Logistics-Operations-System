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
| D-17 | Owner confirmed the 9 SRS PDFs in `docs/srs/` are the sole authoritative requirement source (`Q-01` resolved); no external POL/SOP/TPL/FAQ/GUIDE/ORG documents will be provided; `A-01..A-07` apply | Owner confirmation (2026-11-27) |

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
| Q-01 | Can the missing POL/SOP/TPL/FAQ/GUIDE/ORG documents be provided? | RESOLVED -> D-17 (build strictly from the 9 SRS PDFs + A-01..A-07) |
| Q-02 | When a trip/rental extension (new expected end) conflicts with a future booking: store it or not? | Do not apply; show conflicting bookings; vehicle stays blocked by actual-state rule (BR-09); extension stored as `proposed_end` for DSP to resolve |
| Q-03 | Fractional quantities and rounding mode for quote lines? | D-04 |
| Q-04 | Exact per-role field visibility of customer data (A-03)? | A-03 |
| Q-05 | Is an APPROVED surcharge on a never-started order really a cancel blocker (SAL-09 says yes)? | Yes, block |
| Q-06 | Production hosting (cloud/on-prem), domain, TLS, backup storage target? | Docker Compose + Caddy, local backup dir |
| Q-07 | Quote PDF branding/legal text/company details? | Neutral template, company data from CMS |
| Q-08 | Retention period for evidence files? | Indefinite (A-06) |
| Q-09 | Delay thresholds ("quá hạn") use planned end only, no grace? | No grace |
| Q-10 | Should a lost-token reissue notify the customer by any channel? | No (out of scope), SAL tells customer manually |
| Q-11 | When a `QUOTING` request moves to `CLARIFYING` or `CLOSED_LOST` (SRS §4.1), what happens to a pending `SENT` quote? | Block `CLOSED_LOST` while an active `SENT` quote exists (must be rejected/expired first); disallow quote acceptance while request is `CLARIFYING` |
| Q-12 | Can an internal request with complete data move `NEW -> QUOTING` directly (SRS §4.1 only lists `NEW -> CLARIFYING -> QUOTING`)? | Enforce `NEW -> CLARIFYING -> QUOTING` strictly (requiring verification/clarifying step before quoting) |
| Q-13 | Which fields on a `NEW` request may be incomplete prior to clarification (`SAL-02`, `08_Acceptance` §2 vs `PUB-02`)? | Public submit enforces `PUB-02` required fields; internal `NEW` intake may save incomplete operational fields; `SAL-04` quote issue requires ACTIVE linked customer and all service fields complete |
| Q-14 | Is `due_date` mandatory when SAL confirms a quote into an order (`SAL-06`, `PAY-04`)? | Mandatory input by SAL at order creation (updatable later with reason + audit by SAL/FIN per `PAY-04`) |
| Q-15 | When linking a warehouse outbound document to a transport order (`WHS-04`), are `DELIVERED`/`COMPLETED` transport orders blocked? | Block linking to `CANCELLED`, `DELIVERED`, or `COMPLETED` transport orders; must be same customer with `pickup_is_warehouse=true` |
| Q-16 | Which service types may each role propose surcharges on (`SAL-08`)? | `SAL` on all service types; `DSP` on `TRANSPORT` and `RENTAL`; `WHS` on `WAREHOUSE` |
