# 14 — AI Requirement Cards and Registry

Lifecycle (Proposal §7): `PROPOSED → APPROVED → IN_BUILD → IN_EVAL → PILOT → LIVE | RETIRED`. A requirement becomes `APPROVED` only when its card has: Process Owner, data source, representative case set, metric, threshold, automation level and fallback. Thresholds quoted below are from `01_AI_Requirements.pdf` and remain **proposals** until the Process Owner signs. Owners marked `TBD` are open (Q-17).

## 1. Card template

```
ID / title:            <e.g. SRI-04>
Group / users / slot:  <...>
Automation level:      A0 | A1
Status / date:         PROPOSED | APPROVED | ...
Process Owner / Data Steward / Labeler: <names or TBD>
Business goal & measured benefit: <...>
Inputs (Phase 1 API/events/exports; knowledge docs): <...>
Output schema (versioned): <...>
Human review UX (accept / edit / reject): <...>
Baseline (non-ML): <...>
Dataset: <source, size, labeling, split, leakage rules, PII handling>
Metrics & thresholds: <from doc 01; operating point>
Fallback & kill switch: <flag key; manual flow>
Phase 1 dependencies: <hooks H-xx, endpoints, events>
Risks & mitigations: <injection, privacy, bias, drift>
Acceptance evidence: <report ids, error analysis>
```

## 2. Cards for tier T1 (pre-filled; Process Owner/Data Steward pending)

### SRI-01 — Normalize Vietnamese request text
- **Group/users/slot:** Intake / SAL / `request.detail.assist`. **Level:** A1. **Flag:** `ai.sri-01.enabled`.
- **Inputs:** `initial_notes`, clarification history (API); never overwrites originals.
- **Output:** normalized text + change markers + warnings for ambiguous spans.
- **Baseline:** whitespace/unit/date regex normalization without ML.
- **Dataset:** ≥100 representative requests (synthetic + approved real), SAL-labeled acceptable/minor-edit/reject.
- **Metrics (proposed):** 0 errors on identifier/quantity fields in 100% of cases; ≥90% accepted or minor edit; median handling time vs no-assist.
- **Fallback:** original text shown; slot hidden.
- **Dependencies:** H-03, H-08, H-09. **Risks:** altering ids/plates/amounts → deterministic protection + validation.

### SRI-03 — Classify service, intent, priority
- **Level:** A1, SAL confirms before changing service type or queue. **Flag:** `ai.sri-03.enabled`.
- **Output:** label + score + key signals + "insufficient information". Priority rules transparent (timing, urgency, due commitments), no sensitive inference.
- **Baseline:** keyword rules / majority class.
- **Metrics (proposed):** macro-F1 ≥ 0.85 for service type on held-out test + confusion matrix; intent/priority thresholds set by label distribution, recall-first for urgent cases, false-alarm rate tracked.
- **Open item:** "complaint" and "change" intents have no Phase 1 workflow (D-40): label only.

### SRI-04 — Extract business fields
- **Level:** A1. **Flag:** `ai.sri-04.enabled`.
- **Output:** per field: value, source span, confidence, state `EXTRACTED/CONFIRMED/CORRECTED`; conflicts flagged by Stage 1 rules.
- **Baseline:** rule-based extractors (phone, date, weight, quantity+unit).
- **Metrics (proposed):** field-level F1 ≥ 0.90 for phone, date/time, weight/quantity; ≥ 0.80 for free-text address; below-threshold values are not proposed/saved.
- **Commit path:** SAL accepts → Phase 1 clarification/detail endpoint with `entry_source=AI_ASSISTED`.

### SRI-05 — Clarifying questions and handoff summary
- **Level:** A1; nothing is sent automatically. **Flag:** `ai.sri-05.enabled`.
- **Inputs:** `completeness` API (`missing_fields`), clarification history.
- **Metrics (proposed):** ≥50 cases; 95% of questions cover missing required fields; no re-asking of confirmed data; no unsupported promises; SAL usefulness ≥ 4/5.

### OKA-01 — Role-aware Q&A with citations
- **Level:** A0. **Flag:** `ai.oka-01.enabled`. **Blocked by Q-15 (Business_Documents).**
- **Metrics (proposed):** ≥80 questions across six modules incl. unanswerable; Recall@5 ≥ 0.90; ≥85% rubric-correct and source-supported; 100% of business conclusions carry a valid citation; zero unauthorized-document leakage.

### WAA-01 — Request completion agent
- **Level:** A1. **Flag:** `ai.waa-01.enabled`. **Depends on:** SRI-01..05, OKA-01.
- **Flow:** read request → normalize → duplicate check → classify → extract → completeness → policy lookup → questions/summary → SAL review.
- **Metrics (proposed):** ≥30 traces: ≥90% correct tool and arguments; 100% stop at SAL steps; no unauthorized transactional effect; ≥30% reduction in preparation time vs pilot baseline.

### MAA-05 — AI compliance and quality report
- **Level:** A0 (report). **Flag:** `ai.maa-05.enabled`.
- **Content:** usage, accept/edit/reject, errors, latency, cost, quality by use case and version; alerts when quality < threshold, feedback worsens, or a prompt/model/index changes without evaluation.

## 3. Registry (all 28 — Updated 2026-11-30 per `D-45` Scope Lock)

> **Scope Decision (`D-45`):** Owner approved **18 / 28 requirements** (~64%) prioritizing highest success rate and lowest data/entity risk; **10 / 28** are `DEFERRED`.  
> **LLM Adapter (`D-46`):** Planned via Gemini API (paid non-training tier + local PII masking) behind `LLMClient`.

| ID | Title | Group | Level | Status (`D-45`) | Flag Key | Phase 1 / S0 Prerequisite |
|---|---|---|---|---|---|---|
| `SRI-01` | Normalize Vietnamese request text | Intake | A1 | **APPROVED** | `ai.sri-01.enabled` | `H-03, H-08, H-09`; synthetic+UAT golden set (≥100) |
| `SRI-02` | Duplicate / related request detection | Intake | A1 | **APPROVED** | `ai.sri-02.enabled` | Request search API; labeled duplicate pairs |
| `SRI-03` | Classify service, intent, priority | Intake | A1 | **APPROVED** | `ai.sri-03.enabled` | Transparent priority rules; `D-40` intent labels only |
| `SRI-04` | Extract business fields | Intake | A1 | **APPROVED** | `ai.sri-04.enabled` | Local deterministic ID/phone/date extractor + masking |
| `SRI-05` | Clarifying questions & handoff summary | Intake | A1 | **APPROVED** | `ai.sri-05.enabled` | `GET /requests/{id}/completeness` (`H-08`) |
| `OKA-01` | Role-aware Q&A with citations | Knowledge | A0 | **APPROVED** | `ai.oka-01.enabled` | Package ACTIVE `Business_Documents` v1.0 at S0 (`Q-15`) |
| `OKA-02` | Situation-based SOP/template finder | Knowledge | A0 | **APPROVED** | `ai.oka-02.enabled` | Same `Business_Documents` v1.0 catalog at S0 |
| `OKA-04` | Context-aware record assistant | Knowledge | A0 | **APPROVED** | `ai.oka-04.enabled` | Phase 1 detail + `allowed_actions` APIs (`H-08`) |
| `IDP-02` | Document completeness & consistency check | Documents | A1 | **APPROVED** | `ai.idp-02.enabled` | Snapshot API comparison + tolerance rules |
| `IDP-04` | Document & incident summarization | Documents | A1 | **APPROVED** | `ai.idp-04.enabled` | Incident/attachment text extraction + anti-liability rule |
| `PAD-04` | Warehouse transaction anomaly detection | Anomaly | A0 | **APPROVED** | `ai.pad-04.enabled` | Invariants `I-1..I-6`, stock ledger stats, `outbox_events` |
| `PAD-05` | Cross-module operational anomalies | Anomaly | A0 | **APPROVED** | `ai.pad-05.enabled` | Views (`v_order_balance`, `v_trip_flags`, `v_rental_flags`) |
| `WAA-01` | Request completion agent | Agent | A1 | **APPROVED** | `ai.waa-01.enabled` | `SRI-01..05` + `OKA-01` + `pending_action` |
| `WAA-02` | Freight incident handling assistant | Agent | A1 | **APPROVED** | `ai.waa-02.enabled` | Draft `TPL-TRN-001` template in S0 + incident API |
| `WAA-05` | End-of-day reconciliation agent | Agent | A1 | **APPROVED** | `ai.waa-05.enabled` | `I-1..I-6` invariants, overdue flags, outbox |
| `MAA-01` | Natural-language analytics over semantic layer | Analytics | A0 | **APPROVED** | `ai.maa-01.enabled` | `GET /api/v1/metrics/{metric_id}` + `dashboard` (`M9`) |
| `MAA-02` | Morning operations briefing | Analytics | A0 | **APPROVED** | `ai.maa-02.enabled` | `v_dashboard_summary` + role-scoped APIs (`M9`) |
| `MAA-05` | AI compliance & quality dashboard | Analytics | A0 | **APPROVED** | `ai.maa-05.enabled` | Built in S1 (`ai_runs`, `ai_feedback`, `eval_runs`) |
| `OKA-03` | Policy diff & impact analysis | Knowledge | A0 | **DEFERRED** | — | Low frequency; no historical multi-version policy repo |
| `IDP-01` | OCR scan classification & extraction | Documents | A1 | **DEFERRED** | — | Lack of real handwritten/skewed scan corpus (`Q-18`) |
| `IDP-03` | Full multi-document bundle cross-check | Documents | A1 | **DEFERRED** | — | Depends on `IDP-01` multi-doc OCR maturity |
| `PAD-01` | Trip delay ML forecast | Anomaly | A0 | **DEFERRED** | — | No GPS/weather or real trip delay history (`Q-18`) |
| `PAD-02` | Seasonal fleet demand forecast | Anomaly | A0 | **DEFERRED** | — | Requires multi-season time-series history (`Q-18`) |
| `PAD-03` | Receivable overdue ML forecast | Anomaly | A0 | **DEFERRED** | — | No multi-month payment history; replaced safely by rule alerts in `MAA-02`/`WAA-05` |
| `WAA-03` | Complaint triage agent | Agent | A1 | **DEFERRED** | — | No complaint entity in Phase 1 (`D-40`) |
| `WAA-04` | Order change-request agent | Agent | A1 | **DEFERRED** | — | No change-request entity in Phase 1 (`D-40`) |
| `MAA-03` | Period-over-period causal KPI summary | Analytics | A0 | **DEFERRED** | — | Insufficient historical periods; high causal hallucination risk |
| `MAA-04` | Recurring incident NLP clustering | Analytics | A0 | **DEFERRED** | — | Requires large real production incident corpus |
