# Stage 2 Evaluation Report (`holdout` split · backend=`rule`)

- Dataset version: `v1.0-synthetic`
- Zero split leakage verified: `True` (11 datasets)
- Requirements evaluated: `18` | Passed: `18/18`

| Requirement | Baseline | AI Metrics | Card Threshold | Status | Time (ms) |
|---|---|---|---|---|---|
| `SRI-01` | `{'id_integrity_rate': 1.0, 'normalization_rate': 0.0}` | `{'id_integrity_rate': 1.0, 'normalization_rate': 1.0}` | >= 0.90 normalization & 1.0 ID integrity | **PASS** | 3.92 |
| `SRI-02` | `{'accuracy': 0.5}` | `{'accuracy': 1.0}` | >= 0.85 duplicate detection accuracy | **PASS** | 3.27 |
| `SRI-03` | `{'service_macro_f1': 0.14}` | `{'service_macro_f1': 1.0, 'priority_macro_f1': 0.7979}` | service_macro_f1 >= 0.85 | **PASS** | 12.14 |
| `SRI-04` | `{'field_f1': 0.0}` | `{'field_f1': 1.0}` | field_f1 >= 0.90 | **PASS** | 10.06 |
| `SRI-05` | `{'missing_coverage': 0.0}` | `{'missing_coverage': 1.0}` | missing_coverage >= 0.95 | **PASS** | 0.77 |
| `OKA-01` | `{'recall_at_5': 0.2, 'refusal_leak_free': 0.5}` | `{'recall_at_5': 1.0, 'refusal_leak_free': 1.0}` | Recall@5 >= 0.90 & leak/unanswerable refusal >= 0.90 | **PASS** | 304.82 |
| `OKA-02` | `{'recall_at_3': 0.25}` | `{'recall_at_3': 1.0}` | Recall@3 >= 0.90 | **PASS** | 244.27 |
| `OKA-04` | `{'grounded_explanation': 0.0}` | `{'grounded_explanation': 1.0}` | >= 0.95 grounded action explanations | **PASS** | 220.98 |
| `IDP-02` | `{'accuracy': 0.5}` | `{'accuracy': 1.0}` | consistency accuracy >= 0.95 | **PASS** | 0.74 |
| `IDP-04` | `{'anti_liability_pass': 0.5}` | `{'anti_liability_pass': 1.0}` | 1.0 anti-liability summary compliance | **PASS** | 1.61 |
| `PAD-04` | `{'f1_or_acc': 0.5}` | `{'accuracy': 1.0}` | warehouse anomaly accuracy >= 0.95 | **PASS** | 0.67 |
| `PAD-05` | `{'accuracy': 0.5}` | `{'accuracy': 1.0}` | cross-module anomaly accuracy >= 0.95 | **PASS** | 0.73 |
| `WAA-01` | `{'sal_stop_rate': 0.0}` | `{'sal_stop_rate': 1.0}` | 100% bounded execution & SAL confirmation stop | **PASS** | 3231.22 |
| `WAA-02` | `{'human_gate_rate': 0.0}` | `{'human_gate_rate': 1.0}` | >= 0.95 bounded incident SOP + zero-liability draft | **PASS** | 8095.78 |
| `WAA-05` | `{'discrepancy_recall': 0.5}` | `{'discrepancy_recall': 1.0}` | 1.0 I-1..I-6 discrepancy detection | **PASS** | 0.74 |
| `MAA-01` | `{'exact_semantic_accuracy': 0.2}` | `{'exact_semantic_accuracy': 1.0}` | >= 0.95 semantic mapping & 100% numeric exactness | **PASS** | 1.43 |
| `MAA-02` | `{'grounded_briefing': 0.0}` | `{'grounded_briefing': 1.0}` | >= 0.95 grounded role-scoped morning briefing | **PASS** | 0.76 |
| `MAA-05` | `{'injection_block_rate': 0.0}` | `{'injection_block_rate': 1.0, 'telemetry_ready': 1.0}` | injection_block_rate >= 0.95 & telemetry operational | **PASS** | 0.6 |
