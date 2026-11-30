# 08 — Domain Rules Cheat Sheet (condensed SRS; the PDFs remain authoritative)

## 1. Roles and permissions (backend-enforced; effective rights = union of assigned roles)

| Capability | GST | SAL | DSP | WHS | FIN | MGR | ADM |
|---|---|---|---|---|---|---|---|
| View public content, submit request, lookup own file (code+token) | ✔ | | | | | | |
| Customers, requests, communication log, quotes, create order, set/update due date, reissue token | | ✔ | | | | view | |
| Propose surcharge (on order types they handle) | | ✔ | ✔ | ✔ | | | |
| Approve/reject surcharge; confirm cancel; approve warehouse adjustment; exceptional ops | | | | | | ✔ | |
| Fleet/driver CRUD, hold/assign vehicles, transport & rental execution | | view | ✔ | | | view | |
| Warehouse lots, inbound/outbound docs, request adjustment, close service | | view | linked info | ✔ | | view | |
| Record payment / reverse payment / debt lookup / update due date | | view bal. | | | ✔ | view | |
| Users, roles, catalogs, CMS content | | | | | | | ✔ |
| Full dashboard + audit | | | | | | ✔ | scoped* |

\* Decision D-06: ADM sees audit only for auth/role/catalog/CMS objects. MGR does NOT inherit SAL/DSP/WHS/FIN rights. ADM alone cannot take payments, post stock, or edit orders. Drivers have no accounts (DSP enters their updates).

## 2. General business rules (BR)

- **BR-01** unique, system-issued, immutable codes (request, customer, quote, order, trip, lot, document).
- **BR-02** one service type per request; required fields depend on type; changing type after quote issued = close old request + new linked request.
- **BR-03** quote line: qty > 0, unit price ≥ 0, at least one line > 0. Line total rounded to whole đồng; total = sum of rounded lines. VND only, no tax computation.
- **BR-04** one pending (SENT) quote per request; issuing a new one → old becomes SUPERSEDED. Only SENT + not expired + not superseded can be ACCEPTED/REJECTED. Validity until 23:59:59 local on the validity date.
- **BR-05** ≤1 order per request (from ACCEPTED quote). Acceptance + order creation atomic; retry returns the existing order.
- **BR-06** completion ≠ payment (COMPLETED while unpaid is valid; PAID does not complete an order).
- **BR-07** ranges `[start,end)`, end > start; overlap iff `A.start < B.end AND B.start < A.end`. Transport + rental share one calendar source; driver checked against transport.
- **BR-08** only ACTIVE vehicle with enough capacity and no maintenance/inactive block; only ACTIVE driver. Conflict check + hold safe under concurrency.
- **BR-09** vehicle not actually returned / trip not ended ⇒ cannot start next trip/handover even if planned end passed. Extension causing future overlap ⇒ report conflict, DSP resolves, never silently overwrite.
- **BR-10** each lot line has a fixed unit (kiện/thùng/pallet…) and positive integer quantity; no summing or converting units; lot weight (kg) stored separately when transport needed.
- **BR-11** stock = Σ POSTED inbound − Σ POSTED outbound per line. Drafts don't change stock. Outbound confirm prevents negative stock and double posting under concurrency. Draft cancel allowed; POSTED immutable.
- **BR-12** corrections via adjustment documents linked to source, with reason and MGR approval. Decrease needs enough stock; inbound adjustment cannot go below quantity already issued; cumulative adjustments ≤ source quantity.
- **BR-13** unpaid-cancel-free order: receivable = quote price + MGR-APPROVED surcharges; collected = valid payments − their reversals; outstanding = receivable − collected; never over-collect, never negative. Valid cancelled order: effective receivable 0, original quote price kept for history, excluded from collection lists.
- **BR-14** payment = positive record against an order; POSTED payments immutable; FIN reverses a whole payment with reason, max once per payment. No bank refund orders, no deposits/advances in system.
- **BR-15** cancel only if not started and no effective payment; release held bookings in same action. Not allowed: transport picked up, rental handed over, warehouse with POSTED inbound. Exceptions are out-of-system.
- **BR-16** no hard delete of referenced objects; deactivate/hide/close.
- **BR-17** audit actor, time, object, action, before/after, reason (cancel/adjust/reverse).
- **BR-18** public sees only: public status, milestones, service type, support info. Never internal notes, cost, balances, other customers' data, driver private info, internal handover docs.

## 3. State machines (reject everything else, no data change)

- **ServiceRequest:** NEW → CLARIFYING → QUOTING → CONFIRMED. NEW/CLARIFYING → CLOSED_LOST (reason). QUOTING → CLARIFYING; QUOTING → CLOSED_LOST only if no ACCEPTED quote. CONFIRMED only when order created; never downgraded.
- **Quote:** DRAFT → SENT → ACCEPTED | REJECTED | SUPERSEDED. EXPIRED = SENT past validity (computed on read, cannot accept). Only DRAFT editable. New DRAFT may be based on REJECTED/EXPIRED/previous version. After an order exists: no new price-changing quote (use surcharge).
- **Order (general):** CONFIRMED → IN_PROGRESS → COMPLETED; CONFIRMED → CANCELLED (BR-15). COMPLETED/CANCELLED never reopen.
- **Transport:** UNASSIGNED → ASSIGNED → PICKED_UP(order IN_PROGRESS) → IN_TRANSIT → DELIVERED → COMPLETED(order COMPLETED). ASSIGNED → UNASSIGNED before pickup. PICKED_UP rejects if actual weight exceeds vehicle capacity (keep ASSIGNED, TRN-03). DELIVERED needs time, receiver, result, ≥1 evidence file; failed delivery keeps IN_TRANSIT + incident. COMPLETED needs evidence + no PENDING surcharge; records actual resource release time.
- **Rental:** UNASSIGNED → RESERVED → HANDED_OVER(order IN_PROGRESS) → RETURNED → COMPLETED(order COMPLETED). RESERVED → UNASSIGNED before handover. COMPLETED needs both reports + no PENDING surcharge.
- **Warehouse:** WAITING_RECEIPT → IN_STORAGE (first POSTED inbound; order IN_PROGRESS) → COMPLETED. Close only if every line on-hand = 0, no DRAFT docs, no pending adjustments/surcharges, and WHS confirms no more receipts. Not auto-closed at zero stock.
- **Warehouse doc:** DRAFT → POSTED | CANCELLED. Adjustment doc POSTED keeps source link.
- **Payment:** POSTED → REVERSED (via linked reversal record; reversal itself cannot be reversed). Payment status: UNPAID (collected=0) / PARTIALLY_PAID / PAID / NOT_APPLICABLE (cancelled). OVERDUE is a separate flag: today(local) > due date AND outstanding > 0 (due date itself is not overdue).
- **Surcharge:** PENDING → APPROVED | REJECTED; APPROVED immutable; re-approve is idempotent. None after order COMPLETED/CANCELLED; PENDING must be resolved before completion; PENDING/APPROVED surcharge blocks cancellation.
- **Incident:** OPEN → RESOLVED (needs resolution). Delay/overdue operational flags never skip statuses.

## 4. Validation conventions

Names 1–200 chars, notes ≤2000, trim whitespace. Phone required, optional leading +, 8–15 digits after normalization; email optional but valid. Phone or email match never auto-merges customers (warn, user chooses or creates separately with reason, SAL-01). Weight kg > 0. Odometer ≥ 0 and return ≥ handover. Plate unique after normalization (uppercase, strip spaces/separators). Money exact to đồng. Concurrent edit → no silent overwrite.

**Intake completeness (D-17):** WEBSITE requests must contain all PUB-02 service fields. INTERNAL requests may be saved incomplete; the missing field names are stored (`intake_missing_fields`) and audited; contact basics stay required; a quote cannot be SENT until the request is complete.

## 5. NFR quick list

NFR-01 authz on every API incl. direct-ID access · 02 hashing, secrets, session invalidation · 03 public token (≥128-bit, hashed, not in URL/log, 10 fails/IP/15 min) · 04 perf: 50 internal + 200 public sessions, ≥100k orders, ≥1M warehouse transactions, 30 vehicles, p95 reads ≤2 s, writes ≤3 s, ≥30 min run · 05 consistency for confirm/hold/post/payment · 06 pagination/search, 1366×768 and 390 px · 07 attachments PDF/JPG/PNG ≤5 MB · 08 correlation ids, readable audit, no secrets in logs · 09 daily backup, RPO ≤24 h, RTO ≤8 h, restore test · 10 API contract, backend validation, no stack traces · 11 env config, versioned migrations, health check, runbook, rollback, immutable release tags, HTTPS · 12 XSS-safe, sanitized CMS, submit limit 5/IP/10 min.

## 6. Mandatory worked examples (use as test fixtures)

- Payment: price 2,000,000 + APPROVED 200,000 + PENDING 100,000 → receivable 2,200,000; collect 1,000,000 → outstanding 1,200,000; reverse → collected 0, outstanding 2,200,000; rejecting pending changes nothing.
- E2E-01: 1,200 kg, vehicle 2,000 kg, quote 2,000,000; payments 1,000,000 + 1,000,000; order COMPLETED before PAID.
- E2E-02: rental 3,000,000 + surcharge 300,000 → receivable 3,300,000.
- E2E-03: 100 kiện: 60 + 40 inbound; draft out 30 (stock stays 100) → post → 70; link 70 outbound to separate transport order → 0.
- NEG-12: stock 10, two drafts of 7 → one posts, other stays DRAFT, stock 3.
- NEG-13: in 100, out 80 (stock 20): decrease-inbound adjustment of 30 rejected; return-5-outbound adjustment → stock 25.
- NEG-06: bookings 08:00–10:00 and 10:00–12:00 allowed, but second cannot start until the first vehicle is actually released.
