# AGENTS.md — Logistics Operations System (Phase 1: Software Build)

Canonical language: English. Updates may be given in EN or VN. Version 1.0.

## 0. CRITICAL RULES (read first, never violate)

1. **The SRS is the contract.** Source: `docs/srs/*.pdf` (9 files), condensed in `docs/08_DOMAIN_RULES.md`. If code and SRS disagree, the SRS wins. If the SRS is silent or ambiguous, use the decision in `docs/06_DECISIONS.md`; if none exists, add a new `Q-xx` open question, pick the most conservative interpretation, and flag it in your report. Never silently invent business rules.
2. **Backend enforces everything.** Permissions, state transitions, validation, and concurrency are checked server-side in the service layer. Hiding a UI button is never a control.
3. **Money = integer VND.** Never float. Counted quantities = positive integers. Rounding only per `docs/08_DOMAIN_RULES.md` (BR-03).
4. **Concurrency and idempotency are first-class.** Every operation listed in NFR-05 must be transactional, race-safe (DB constraints/row locks), and idempotent on retry. Test it.
5. **Immutability.** Confirmed documents, posted payments, SENT quotes, audit rows are never updated or deleted. Corrections use linked adjustment/reversal records.
6. **Audit everything in BR-17** (actor, time, object, action, before/after, reason) in the same transaction as the change.
7. **No leaks (BR-18, NFR-03, NFR-08).** Public responses contain only whitelisted fields. No secrets, tokens, passwords, or unneeded personal data in logs/audit/exports.
8. **Phase 1 contains NO AI/LLM code or dependencies.** But follow `docs/07_PHASE2_READINESS.md`: it is a design constraint, not a feature list.
9. **Implement only what the task asks.** No scope creep, no gold-plating, no features outside the SRS. No explanations in chat beyond the required report (section 9).
10. **Never mark work done without running the checks** in section 7 and reporting their results.

## 1. Precedence order (when sources conflict)

1. Explicit instruction from the project owner in the current task
2. `docs/srs/*.pdf`, esp. 00_Overall_SRS (BR/NFR) and 08_Acceptance
3. `docs/08_DOMAIN_RULES.md` (condensed SRS) and `docs/06_DECISIONS.md` (accepted decisions)
4. This file, `docs/02_ARCHITECTURE.md`, `docs/03_WORKFLOW.md`
5. Your own judgement (record it as a new decision)

Policy documents (POL-/SOP-/TPL-/FAQ-*) are referenced by the SRS but were NOT provided. Only ACTIVE versions would count (POL-TRN-001 v2.0, SOP-WHS-001 v1.1, SOP-ADM-001 v1.1, POL-COM-003 v1.1). Never treat superseded versions as expected behavior. See "Assumptions" in `docs/06_DECISIONS.md`.

## 2. Project snapshot

Internal system + small public site for one company with 3 services: freight transport, truck rental without driver, transshipment warehouse. Flow: request → quote → confirmed order → fulfilment → manual payment tracking. 7 roles (GST, SAL, DSP, WHS, FIN, MGR, ADM), 40 user stories (39 Must, 1 Should: ADM-06), 3 E2E scenarios, 24 negative tests (NEG-01..24), 12 NFRs. Currency VND, timezone Asia/Ho_Chi_Minh. Out of scope: GPS, route optimization, mobile app, multi-branch, accounting, e-invoice, payment gateway/bank integration, partner integration, auto pricing, full maintenance management.

## 3. Stack (fixed unless a decision record changes it)

Python 3.12 · FastAPI (sync endpoints) · SQLAlchemy 2.x · Alembic · PostgreSQL 16 (required: exclusion constraints, row locks) · Pydantic v2 · Jinja2 + HTMX · argon2-cffi · nh3 (HTML sanitizing) · ReportLab (quote PDF, embedded Unicode font supporting Vietnamese) · pytest, httpx, Faker(vi_VN), Locust · ruff, mypy · Docker Compose (+ Caddy for HTTPS). Details: `docs/02_ARCHITECTURE.md`.

## 4. Repository layout

```
app/
  core/        config, db, security, errors, idempotency, audit, clock, permissions, pagination
  modules/     auth, admin, catalogs, customers, requests, quotes, orders, surcharges,
               payments, resources, transport, rental, warehouse, public_site, dashboard, exports
    <module>/  models.py schemas.py service.py state.py policy.py api.py web.py
  web/         base templates, static
migrations/    Alembic (versioned; never edit an applied migration)
tests/         unit/ integration/ permissions/ concurrency/ e2e/ negative/ perf/ security/
scripts/       seed_uat.py, seed_perf.py, backup.sh, restore_check.py
docs/          index in root README.md
```
Routers call services only; services own the transaction; modules interact via service functions, never by writing another module's tables; no business logic in routers/templates; UI never touches the DB.

## 5. Non-negotiable engineering invariants

- **IDs:** system-issued human codes (BR-01), prefix + sequence, immutable (DB trigger). Internal PK is separate.
- **Time:** `timestamptz` in UTC; display Asia/Ho_Chi_Minh. Ranges are `[start, end)` (BR-07). Validity/due dates are local dates; quote validity ends 23:59:59 local. Actual times: not in the future, not before the previous milestone; store `occurred_at` and `entered_at` separately. Planned times at creation: now or future. Use the injectable `clock`, never `datetime.now()` directly.
- **State machines:** explicit transition tables in `state.py`; anything unlisted is rejected with no data change. Each machine has a test enumerating ALL illegal pairs.
- **Bookings:** PostgreSQL `EXCLUDE USING gist` on vehicle and driver ranges for active bookings, plus service-level checks (vehicle ACTIVE, capacity, driver ACTIVE, BR-09 "still in use" rule). One shared booking table for transport and rental.
- **Stock:** ledger of POSTED documents is the truth; per-line `on_hand` maintained under row lock with `CHECK (on_hand >= 0)`; a reconciliation test proves ledger == balance. Never sum different units.
- **Payments:** lock the order row when posting/reversing. Outstanding = (quote price + APPROVED surcharges) − (posted − reversed). One reversal per payment (unique constraint). Cancelled order → receivable 0, payment status NOT_APPLICABLE.
- **Optimistic locking:** `version` column on editable records; stale save → HTTP 409 with reload message (SRS §5).
- **Idempotency:** client-generated `Idempotency-Key` for public submit, quote acceptance, hold/assign, post document, record/reverse payment, approvals. Same key → same stored result.
- **Errors:** one envelope `{code, message, fields[], correlation_id}`; field-level validation keeps valid input; no stack traces to users (NFR-10).
- **Security:** argon2 hashing; server-side revocable sessions (30 min idle); lockout 5 fails/15 min; lookup token ≥128-bit random, stored hashed, only in request body/header, never URL/log; rate limits (lookup 10 fails/IP/15 min; submit 5/IP/10 min); uploads PDF/JPG/PNG ≤5 MB verified by magic bytes, stored outside web root with generated names; CSP + autoescape; CMS HTML sanitized; CSV export neutralizes formula-leading cells.
- **Lists:** paginated, filterable, searchable by code. UI usable at 1366×768; public site at 390 px.
- **Retire, don't delete:** no hard delete of referenced objects (BR-16).

## 6. How to work a task

Follow `docs/03_WORKFLOW.md`. Short form:
1. Read `HANDOFF.md` (current state) and the story rows in `docs/04_BACKLOG_TRACEABILITY.md`.
2. Read the referenced BR/NFR in `docs/08_DOMAIN_RULES.md`; open the SRS PDF only for exact wording.
3. Write failing tests first (acceptance criteria + relevant NEG/concurrency cases).
4. Implement: model → migration → service → policy → api → web.
5. Run checks (section 7). Update backlog status, decisions, and `HANDOFF.md`.
6. Commit small, one story/sub-slice per commit: `PAY-02: record payment (BR-13/14, NFR-05)`.

Work by milestone (`docs/01_ROADMAP.md`); do not start a milestone before the previous exit gate passes unless the owner says so.

## 7. Required checks before "done"

```
ruff check . && ruff format --check . && mypy app
pytest -q                      # unit + integration + permissions + negative
pytest -q tests/concurrency    # race/idempotency tests on real PostgreSQL
alembic upgrade head && alembic downgrade -1 && alembic upgrade head
```
Per-story Definition of Done: acceptance criteria tested (happy + reject); permission test per role group; audit rows asserted; idempotency/concurrency test where NFR-05 applies; migration included; backlog/decisions/HANDOFF updated; no silent TODO.

## 8. Phase 2 awareness (apply now, build later)

Treat Phase 1 as a standalone production app that Phase 2 will wrap, not modify. So: stable versioned REST API + OpenAPI; append-only audit + domain-event outbox; free-text fields kept structured and attributable; every record carries actor and source; field classification PUBLIC/INTERNAL; actor types `HUMAN | SERVICE`; seed generators produce realistic Vietnamese data; config via env/feature flags. Full list: `docs/07_PHASE2_READINESS.md`. Do not add AI libraries, prompts, or model calls.

## 9. Final report format (after each task, nothing more)

```
Task/Story: <ids>            Status: DONE | PARTIAL | BLOCKED
Changed: <key files/modules>
Checks: <commands + pass/fail counts>
SRS rules covered: <BR/NFR/NEG ids>
New decisions / open questions: <D-xx / Q-xx or none>
Known gaps: <explicit list or none>
Next suggested task: <id>
```

## 10. Delivery / cleanup (only when the owner requests a deliverable copy)

Clone the project folder to the delivery location (robocopy allowed on Windows). In the copy delete: `venv`/`.venv`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `*.pyc`, temp/log files, local DBs, `.env` and real secrets (keep `.env.example`). Keep migrations, seed scripts, docs, tests, release notes. Verify the clean copy installs and passes smoke tests, with no personal data or secrets inside.

## 11. Forbidden

Float money · hard-deleting referenced rows · editing applied migrations · business logic only in UI · default/hard-coded credentials · logging tokens/passwords · using superseded policy versions · merging with red tests · AI/LLM code in Phase 1 · silently widening scope.
