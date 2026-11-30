# 05 — Test Plan

## 1. Principles
Real PostgreSQL always. Freeze time via `core.clock`. Every NFR-05 operation has: (a) retry-same-key test, (b) two-way race test with a barrier. After races assert counts and balances (orders, bookings, stock, outstanding), not only HTTP codes. Results are recorded in the format required by 08_Acceptance §1 (test id, requirement, precondition, input, steps, expected, actual, pass/fail, evidence, version).

## 2. Suites
| Folder | Content |
|---|---|
| unit | money rounding, date/range overlap, state tables (all illegal pairs), validators, token/hash, formula-safe CSV |
| db | DB-01..DB-40 (doc 09 §7): each constraint/trigger/privilege is deliberately violated as the `app_rw` role and the stable error code asserted; legitimate path also tested; invariants I-1..I-9 after randomized operations; migration up/down/up; all guard triggers enabled |
| integration | service+DB per story, audit assertions, migrations |
| permissions | parametrized role × endpoint matrix (incl. direct object-id access, multi-role union, locked account, revoked role, MGR-not-implicit) |
| concurrency | quote accept ×2; vehicle hold ×2; reassign with conflict; outbound 7+7 on stock 10; payment overpay ×2; reversal ×2; surcharge approve ×2; token lookup limits |
| negative | one file per NEG-01..24 |
| e2e | E2E-01/02/03 through API; Playwright UI smoke for login, request submit, quote, dispatch, post doc, payment |
| security | XSS payloads, oversize/wrong-type upload, CSRF, session fixation/idle timeout, no secrets in log/audit/exports, enumeration-safe lookup messages |
| perf | Locust: 50 internal + 200 public sessions, ≥30 min, dataset ≥100k orders / ≥1M stock txns / 30 vehicles; report p95 (read ≤2 s, write ≤3 s) and error rate, with environment config recorded |

## 3. NEG → test mapping (names)
NEG-01 public_form_validation_and_resubmit · 02 lookup_privacy_and_throttle · 03 duplicate_customer_warning · 04 quote_supersede_expiry · 05 double_accept_single_order · 06 resource_conflict_and_back_to_back · 07 ineligible_vehicle_driver_and_race · 08 reassign_failure_keeps_old · 09 transport_state_and_evidence · 10 extension_conflict_no_overwrite · 11 rental_return_validation · 12 competing_outbound · 13 adjustment_limits · 14 cross_customer_link_unit_integrity · 15 close_blockers · 16 surcharge_pending_vs_approved · 17 overpay_and_retry · 18 single_reversal · 19 cancel_rules_and_release · 20 overdue_boundary_and_dashboard_match · 21 role_api_matrix · 22 session_invalidation_last_admin · 23 cms_hidden_xss_upload · 24 audit_and_edit_conflict.

## 4. Additional invariants worth property-based tests
- Σ ledger == `on_hand` per line after random interleaved ops
- outstanding ≥ 0 and collected ≤ receivable for any op sequence
- no two ACTIVE bookings overlap per vehicle/driver after random hold/change/release
- every illegal transition leaves row + audit untouched

## 5. UAT dataset (scripts/seed_uat.py)
Per 08_Acceptance §2: ≥1 account per role + locked + dual-role; ≥5 customers (individual/business, inactive, 2 duplicate-contact); ≥6 vehicles (2 capacity levels; ACTIVE/MAINTENANCE/INACTIVE), ≥4 drivers (1 INACTIVE); ≥12 requests (missing data, closed-lost, converted); ≥9 orders (3/service, varied states; multi-version/expired/rejected quotes); ≥3 lots (2-unit lot, multi inbound, partial outbound, adjustment, zero-stock waiting close); payments (unpaid/partial/paid/overdue/reversed/completed-with-balance); CMS for 3 services + draft/hidden. Fully anonymized. `seed_perf.py` generates the large volume separately.

## 6. Version-history check
Grep tests/backlog for superseded policy files (POL-COM-003 v1.0, POL-TRN-001 v1.0/v1.1, SOP-WHS-001 v1.0, SOP-ADM-001 v1.0) used as expected-behavior source; only allowed in tests explicitly labeled `migration/version-history`.

## 7. Added for ERD v2
- **Incomplete INTERNAL requests (D-17):** WEBSITE request with any missing PUB-02 field is rejected; the same INTERNAL request is saved with the exact `intake_missing_fields` (and an audit row); filling fields via `request_clarifications` shrinks `fn_request_missing_fields`; SEND of a quote is blocked until it is empty (DB-04, DB-26).
- **Time control:** tests set `app.today_override` (DB) and the injectable app clock together to hit expiry (23:59:59 local), overdue (due date itself is not overdue) and idempotency TTL boundaries.
- **Privilege tests:** run the whole `tests/db` and `tests/negative` suites with the least-privileged `app_rw` connection; only migrations use `app_owner`.
- **Public token:** assert `idempotency_records.response_body` never contains the raw token (DB-31) and that the lookup response uses the whitelist serializer.

## 8. AI integration hook tests (Phase 1 side)
- **Delegation/authorization:** key + delegation token → effective rights equal the user's live roles ∩ scopes for every role group; locked user, revoked role, expired token, wrong `aud`, replayed expired `jti` all rejected; write endpoints reject service-only calls; no `write:*` scope can be created (DB-36).
- **Audit:** delegated calls record `actor_type = SERVICE`, `on_behalf_of_user_id`, `ai_run_id`; `AI_ASSISTED` writes pair with `ai_run_id` (DB-37).
- **Events:** one status event per transition and rollback leaves none (DB-38); every domain event in the catalog is emitted by its operation; payload keys ⊆ allowlist, no PII/free text (DB-39).
- **Read API:** filters/keyset pagination, `completeness`, `timeline`, `allowed_actions` match the state machine and the user's rights; stale `version` → 409.
- **Slots (Phase 1.1):** AI service down/timeout → page renders normally; flag off → slot absent without calling the gateway; fragments escaped, CSP enforced.
- **Privacy:** WEBSITE request stores `privacy_notice_version`; `ai_export_*` views contain no PII columns (H-07 test in Stage 2 S2).
