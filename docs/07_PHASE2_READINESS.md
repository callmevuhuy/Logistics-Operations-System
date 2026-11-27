# 07 — Phase 2 Readiness (AI Enhancement): constraints on Phase 1

Phase 2 treats the finished Phase 1 app as an independent running product and adds AI features around it (build → evaluate → deploy). Phase 1 therefore must be a clean, observable, well-bounded system. **No AI code in Phase 1.**

## 1. Design rules applied in Phase 1
1. **Stable API boundary.** Versioned `/api/v1`, OpenAPI, consistent error envelope, pagination, filters. Phase 2 components call the API (or a read-only DB role/exports), never import Phase 1 internals.
2. **AI is an actor, not a bypass.** `user.actor_type` = HUMAN | SERVICE. A future AI service account gets a narrow role through the same RBAC, state machines, audit and idempotency. AI never gets MGR-like exceptional power. Authoritative decisions (quote acceptance, cancel, adjustments, reversals) remain human (SRS: staff decide, system enforces).
3. **Audit + outbox.** Append-only audit and `outbox_event` with stable event types (`request.created`, `quote.sent`, `order.confirmed`, `booking.held`, `doc.posted`, `payment.posted`…). Gives Phase 2 triggers and training/eval traces.
4. **Text is data.** Free-text fields (request description, clarification notes, communication logs, incident descriptions, handover remarks, surcharge reasons) are stored with author, time, source, original vs. later edits/corrections (never overwritten). Keep structured fields alongside text (typed request tables) so AI outputs can be compared to ground truth.
5. **Field classification.** Each schema field tagged PUBLIC/INTERNAL/SENSITIVE (code constant, used by public whitelist serializers). AI-facing public features reuse these whitelists → BR-18 safe by construction.
6. **Knowledge sources.** Keep CMS pages/FAQ as versioned content with status; keep policy/SOP docs (when provided) in `knowledge/` with ACTIVE/SUPERSEDED metadata (POL-COM-003) so RAG retrieves ACTIVE only.
7. **Data realism.** `seed_perf.py`/`seed_uat.py` generate realistic Vietnamese records (names, addresses, notes) with controlled distributions and known "truth" labels (e.g., service type, correct vehicle class) usable as evaluation sets later.
8. **Privacy hygiene.** No PII/secrets in logs or audit (NFR-08) so traces can be reused for LLM observability; anonymization script reused from UAT dataset.
9. **Config and flags.** All behavior via env + feature flags table; Phase 2 features ship dark.
10. **Observability.** `correlation_id` end to end; structured JSON logs; request timing — reusable for AI latency/cost tracing.
11. **Read models.** Dashboard queries live in a `read_models` layer (views/SQL) so analytics/forecast features reuse them.
12. **Idempotent, retriable writes** so AI-driven automation cannot double-act.

## 2. Candidate AI use cases (for planning only)
| Candidate | Phase 1 hooks it needs |
|---|---|
| Intake assistant: extract/classify fields from free-text request, spot missing data | typed request tables, request text + SAL clarification history |
| Quote drafting assist (suggest lines from similar past quotes; human edits; no auto-pricing — out of scope) | quote/lines history, order outcomes, accepted/rejected flag |
| Dispatch recommendation (rank vehicle/driver; explain conflicts) | booking calendar API, capacity, incident/delay history |
| Policy/SOP/FAQ assistant for staff (RAG) | versioned knowledge docs, role-aware retrieval |
| Public tracking chatbot | whitelist serializer, token throttling, no internal fields |
| Anomaly detection (stock vs ledger, unusual adjustments/reversals, overdue risk) | ledger, audit, payment history, outbox |
| Delay/overdue risk prediction | planned vs actual milestones (occurred_at/entered_at) |
| Document extraction from uploaded evidence (OCR of delivery notes) | attachment API with metadata and permission checks |

## 3. Phase 2 entry criteria
Phase 1 passed UAT gate (all Must, 3 E2E, NEG suite, NFRs), tagged release, OpenAPI published, anonymized UAT dataset available, outbox verified, restore tested. Phase 2 work lives in a separate package/service (`ai_enhancement/`), with its own eval harness (offline datasets, metrics, human review), rollout plan (shadow → assist → limited), and rollback switch.
