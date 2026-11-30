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

## 3. Registry (all 28)

| ID | Tier | Status | Process Owner | Blocking dependency |
|---|---|---|---|---|
| SRI-01, SRI-03, SRI-04, SRI-05 | T1 | PROPOSED | TBD | Q-14, Q-17, labeled dataset |
| OKA-01 | T1 | PROPOSED | TBD | **Q-15** |
| WAA-01 | T1 | PROPOSED | TBD | SRI-01..05, OKA-01 |
| MAA-05 | T1 | PROPOSED | TBD | Foundation (S1) |
| SRI-02, OKA-02, OKA-04, WAA-05, MAA-01, MAA-02, IDP-02 | T2 | PROPOSED | TBD | T1 pilot; Q-15 for OKA; metrics layer for MAA-01 |
| IDP-01, PAD-01, PAD-03, PAD-04, WAA-04 | T3 | PROPOSED | TBD | scans/history/process definition |
| OKA-03, IDP-03, IDP-04, PAD-02, PAD-05, WAA-02, WAA-03, MAA-03, MAA-04 | T4 | PROPOSED | TBD | Deferred |
