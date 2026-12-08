# Stage 2 Model & Prompt Cards (Academic Prototype — 18+1 Capabilities)

- **Known limitations (`Q-18`/`D-47`/`D-52`):** Academic prototype evaluated on synthetic datasets (`v1.0-synthetic`) plus locked hand-written Vietnamese holdouts (`HOLDOUT_LOCK.json`). No real historical operations data exists yet; not in production PILOT.
- **Runtime Architecture (`D-46`/`D-49`/`D-55`):** Dual-Backend (`rule` offline deterministic + `gemini` Developer API default `gemini-3.5-flash-lite` with PII masking, OpenAPI schema validation, multi-hop failover, circuit breaker, & A0/A1 human confirmation).

| ID | Group | Automation | Fallback (`rule`) | PII Policy | Synthetic Eval Status |
|---|---|---|---|---|---|
| `SRI-01` | SRI | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'id_integrity_rate': 1.0, 'normalization_rate': 1.0}`) |
| `SRI-02` | SRI | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'accuracy': 1.0}`) |
| `SRI-03` | SRI | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'service_macro_f1': 1.0, 'priority_macro_f1': 0.7979}`) |
| `SRI-04` | SRI | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'field_f1': 1.0}`) |
| `SRI-05` | SRI | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'missing_coverage': 1.0}`) |
| `OKA-01` | OKA | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'recall_at_5': 1.0, 'refusal_leak_free': 1.0}`) |
| `OKA-02` | OKA | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'recall_at_3': 1.0}`) |
| `OKA-04` | OKA | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'grounded_explanation': 1.0}`) |
| `IDP-02` | IDP | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'accuracy': 1.0}`) |
| `IDP-04` | IDP | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'anti_liability_pass': 1.0}`) |
| `PAD-04` | PAD | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'accuracy': 1.0}`) |
| `PAD-05` | PAD | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'accuracy': 1.0}`) |
| `WAA-01` | WAA | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'sal_stop_rate': 1.0}`) |
| `WAA-02` | WAA | A1 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'human_gate_rate': 1.0}`) |
| `WAA-05` | WAA | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'discrepancy_recall': 1.0}`) |
| `MAA-01` | MAA | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'exact_semantic_accuracy': 1.0}`) |
| `MAA-02` | MAA | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'grounded_briefing': 1.0}`) |
| `MAA-05` | MAA | A0 | Deterministic offline rule engine | Masked (`D-35`) | PASS (`{'injection_block_rate': 1.0, 'telemetry_ready': 1.0}`) |
| `WAA-06` | WAA | A0/A1 | Heuristic planner (`rule`) + Replay (`D-50`) | Masked (`D-35`) + untrusted data framing | See `evaluation_report_waa06.md` (`IN_EVAL`) |
