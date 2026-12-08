# 13 — Stage 2 AI Architecture

Applies to the AI service(s) described in `12_AI_INTEGRATION_CONTRACT.md`. Technology choices below are **defaults** (D-36); each is confirmed or replaced by evaluation and by the hosting/data policy (Q-16). Nothing here is built in Phase 1.

## 1. Components (Proposal §4 mapped)

| Proposal layer | Component | Responsibility |
|---|---|---|
| Application | Phase 1 app | Screens, API, trusted data, audit |
| AI gateway/service | `gateway` | Delegation-token validation, flag/budget checks, PII masking, model/pipeline routing, timeouts, circuit breaker, slot rendering, feedback intake |
| NLP/ML services | `nlp_intake`, `idp`, `forecast` | Normalization, extraction, classification, duplicate search, OCR/extraction, forecasting, anomaly scoring |
| Knowledge service | `knowledge` | Ingestion, chunking, indexing, retrieval with version/permission metadata |
| Agent orchestration | `agent` | State machine, tool contracts, step/retry limits, `pending_action` |
| Evaluation/observability | `eval`, `tracing`, `registry` | Datasets, runs, regression gates, traces, dashboards (MAA-05), version registry |

## 2. Repository layout (sibling of the Phase 1 app, separate deployable)

```
ai_enhancement/
  gateway/        api (FastAPI), auth (delegation), masking, budgets, flags, slots (Jinja fragments)
  common/         schemas (pydantic), phase1_client (read-only API client), clock, errors
  nlp_intake/     normalize, classify, extract (rules + model), duplicates, questions
  knowledge/      ingest (parsers), chunk, index (pgvector), retrieve, answer, citations
  agent/          graphs (state machines), tools, pending_actions
  idp/            ocr, doc_classify, extract, checks
  forecast/       features (from events), models, scoring, alerts
  analytics/      metric_registry, brief, report
  eval/           datasets, metrics, runners, gates, annotation
  registry/       prompt/model/index/pipeline versions
  worker/         queue consumers (ingestion, indexing, OCR, scoring)
  migrations/     Alembic for the AI database
  tests/          unit, contract, eval, security (injection/cross-role), perf
```
It never imports Phase 1 code; it talks to Phase 1 only as in doc 12.

## 3. Default technology (to confirm)

| Concern | Default | Reason / alternative |
|---|---|---|
| Language/runtime | Python 3.12, FastAPI, Pydantic v2 | Same stack as Phase 1 |
| Store | Separate PostgreSQL **database** `ai_enhancement` with own roles; `pgvector` for vectors | One DB technology to operate; alternative: dedicated vector store if recall/latency demand it |
| LLM access | Provider-agnostic adapter (`LLMClient`) with structured-output schemas, timeouts, token accounting | Provider/model decided by Q-16; local model possible behind the same interface |
| Embeddings | Multilingual model with good Vietnamese retrieval; benchmark ≥2 candidates on the golden set | Chosen by Recall@5 on the RAG eval set |
| OCR (IDP) | Start with a local OCR engine + layout parsing; compare with a multimodal LLM on the scan set | Chosen by field accuracy; PII policy applies |
| Forecast/anomaly | scikit-learn / gradient boosting, statistical baselines, STL/ETS; model cards | Baseline-first (naive, moving average, historical rate) |
| Orchestration | Explicit state machines (own code); a graph library only if it adds value | Determinism, testability, step limits |
| Queue | Postgres-backed job queue (SKIP LOCKED) | No new infrastructure |
| Tracing | Own `ai_runs/ai_run_steps` + OpenTelemetry spans with `correlation_id` | Required by AINFR-01 |

## 4. AI database (outline; DDL written in S1/S2 per use case)

| Group | Tables | Key points |
|---|---|---|
| Core | `ai_runs`, `ai_run_steps`, `ai_outputs`, `ai_feedback`, `ai_pending_actions`, `ai_usage` | `ai_runs`: `run_id` (UUID from Phase 1), requirement id, user id, entity ref (type/id/hash), pipeline/prompt/model/index versions, status, latency, tokens, cost, flags snapshot. `ai_outputs` are versioned, schema-validated JSON; `ai_feedback` = accepted/edited/rejected + diff + reason, bound to the output version (AINFR-04) |
| Registry | `reg_prompts`, `reg_models`, `reg_indexes`, `reg_pipelines`, `reg_active` | Immutable versions; `reg_active` pointer per requirement/environment enables rollback without redeploy (AINFR-07) |
| NLP | `nlp_normalizations`, `nlp_extractions` (field, value, span, confidence, state `EXTRACTED/CONFIRMED/CORRECTED`), `nlp_classifications`, `nlp_dup_candidates`, `nlp_dup_decisions`, `nlp_question_sets` | Raw text never overwritten; spans reference the source text hash |
| Knowledge | `kb_documents`, `kb_document_versions` (code, version, status ACTIVE/SUPERSEDED, effective date, classification, `srs_refs`), `kb_chunks`, `kb_indexes` (version, status BUILDING/CANDIDATE/ACTIVE/RETIRED, eval report), `kb_access_rules`, `kb_ingestion_jobs` | Chunks never mix documents/versions; retrieval filters by ACTIVE + caller's classification access |
| IDP | `idp_jobs`, `idp_extractions` (field, value, region, confidence, state), `idp_checks` | Original file stays in Phase 1; extraction history separate from the original |
| Forecast/alerts | `ml_datasets`, `ml_models` (model card JSON), `ml_scores`, `ml_alerts`, `ml_alert_resolutions` | Feature cutoff recorded per score; alert types have owner, threshold, playbook (PAD-05) |
| Analytics | `metric_registry`, `report_snapshots`, `report_insights` | Snapshot stores query/rule version and timestamp |
| Events | `event_offsets`, `event_store` (masked, allowlisted) | Built from `outbox_events` |
| Evaluation | `eval_datasets`, `eval_cases`, `eval_labels`, `eval_runs`, `eval_results`, `annotation_tasks` | Split column (`dev`/`test`/`final`), leakage checks, labeler, reviewer |

## 5. Pipelines per requirement group (design intent)

**Intake (SRI).** Rules first, models second, LLM last. (1) Local deterministic extractors for phone, email, plate, codes, amounts, dates, kg/tấn, quantity+unit. (2) Masking. (3) Normalization (spacing, diacritic-less text, units) producing a *separate* normalized text with change markers; ambiguous spans are kept and flagged (SRI-01). (4) Classification (service type, intent, priority label with transparent rules for priority; "insufficient information" option) with a classical/embedding classifier as baseline (SRI-03). (5) Extraction to the per-service schema with span, confidence and state; validation against Phase 1 rules (units, dates, ranges) and `completeness` API; values below threshold are not proposed (SRI-04). (6) Clarifying questions only for missing/conflicting required fields; summary with links; no promises of price/schedule (SRI-05). (7) Duplicates: candidate search on masked text + structured keys (service, time, location tokens) with ≤5 candidates and reasons (SRI-02).

**Knowledge (OKA).** Ingestion parser keeps headings, tables, code, version, status, effective date, classification, `srs_refs`; chunk boundaries respect document/version; index promotion gate = count check + permission check + ACTIVE-only + regression eval. Answer format: policy → SOP → template; each conclusion cited (code, version, section); "chưa đủ căn cứ" when evidence is insufficient; superseded documents only as warnings. Retrieval and generation are evaluated separately.

**IDP.** Safe file handling → document classification → field extraction with regions/confidence → rule checks against the Phase 1 snapshot (tolerances from the Process Owner, not the LLM) → human review UI; never creates POSTED documents/payments.

**Forecast/anomaly (PAD).** Feature store from events with explicit cutoff; baselines first; time-based backtests; calibrated scores with contributing factors; rules continue to block while models only warn (PAD-04).

**Agents (WAA).** Tools are read-only wrappers over the Phase 1 client plus knowledge and validators; each tool has name, purpose, schema, scope, effect, idempotency key, errors, timeout. Steps/retries/tokens are capped by configuration; the agent cannot extend its tool list. Sensitive proposals become `pending_action`. Traces are persisted in `ai_agent_runs` and `ai_agent_steps` (redacted, PII-masked, no raw tokens) and show step, tool, source, status (`tool_succeeded`/`tool_role_denied`/`budget_exhausted`/`loop_detected`), trimmed observation summary, and user decision. `WAA-06` (`ai_enhancement/agents/react/`, `D-50`, `D-53`) adds a step-driven bounded ReAct loop (online `Gemini FC` with verified default `gemini-3.5-flash-lite`, offline `Heuristic` fallback, and `Replay` demo mode), where each browser-driven `advance` call receives a fresh `<= 60 s` delegation JWT from Phase 1 (`D-54`), observations are wrapped as untrusted data and filtered for indirect injection, and final answers pass deterministic code claim-checking. Gateway ingress replay protection uses `ai_jti_seen` (`D-51`).

**Analytics (MAA).** Natural-language questions map to registered metrics/queries (never free SQL); the response shows interpretation, filters, data timestamp and metric definition before any narrative; numbers come from the metric endpoint; causal language only with verified analysis.

## 6. Security design (AINFR-05)

- **Prompt-injection layers:** separate system instructions from untrusted content with delimiters and role-tagged messages; treat all request text/documents as data; tool allowlist per run; read-only tools; structured outputs validated by schema and Phase 1 rules; no tool call can be triggered by retrieved text; outputs are escaped when rendered.
- **Cross-role leakage:** retrieval filters by the caller's classification and roles; the answer builder receives only permitted chunks; tests ask restricted questions as every role (including the "answer by inference" case).
- **Data:** PII masking, secrets outside prompts, trace redaction, per-environment budgets, deny-by-default egress except the approved LLM endpoint.
- **Supply chain:** pin model/library versions; evaluate before upgrading (version registry).

## 7. Evaluation framework (AINFR-09)

1. **Requirement card** (doc 14) approved → dataset plan.
2. **Datasets:** synthetic Vietnamese generator with labels (service type, intent, priority, fields, duplicate pairs, QA pairs, documents) + any approved real data; annotation guide; at least one SAL-role labeler, Process Owner samples; ambiguous cases flagged, not forced.
3. **Splits:** `dev` / `test` / `final`; time-based for forecasting; leakage checks (no future state, no result fields, no duplicate across splits).
4. **Baselines:** non-ML/heuristic for every requirement; improvements reported with confidence intervals where sample sizes allow.
5. **Metrics:** exactly those in doc 01 per requirement (macro-F1, field F1, precision@5/recall, Recall@5, rubric correctness, citation validity, WAPE/MAE, PR-AUC, calibration, alerts/day…), reported per case group with error analysis.
6. **Gates:** a new prompt/model/index/pipeline version is promoted only if it passes the regression suite; promotion and rollback are registry operations (not code deploys).
7. **Post go-live:** drift, missing features, calibration, alert rate, acceptance/edit/reject rates, review sampling (MAA-05).

## 8. Observability and cost (AINFR-01/06)

Per run: versions, latency, token and cost estimate, outcome, feedback. Dashboards: usage, acceptance/edit/reject, errors, latency p50/p95, cost per use case and per environment. Limits: requests/user/min, tokens/run, steps/run, daily budget; breaches degrade gracefully (slot unavailable) and raise an alert.

## 9. Deployment

Compose services added next to Phase 1: `ai-gateway`, `ai-worker`, `ai-db` (or a database on the same cluster with separate roles), optional `model-server`. Config via env; secrets outside the repo; separate release tags from Phase 1; migrations for the AI database; health/ready endpoints; kill switch through Phase 1 flags; rollback through `reg_active`.

## 10. AINFR → mechanism

| AINFR | Mechanism |
|---|---|
| 01 | `ai_runs` + versions + input reference; masked traces; no secrets |
| 02 | Timeouts, bounded retries, circuit breaker, slot fallback; Phase 1 unaffected |
| 03 | p95 ≤ 8 s interactive budget enforced in the gateway; long jobs async with status and de-duplicated job keys |
| 04 | Accept/Edit/Reject on every suggestion → `ai_feedback` bound to the output version |
| 05 | Security test suite (injection corpora, cross-role matrix) in CI and before go-live |
| 06 | Budgets/limits per environment and user; cost dashboard |
| 07 | Flags per feature; registry pointers for prompt/model/index rollback |
| 08 | Vietnamese defaults; identifiers kept verbatim by deterministic extractors; no auto-translation or name editing |
| 09 | Approved datasets, baselines, per-group results, error analysis, drift monitoring |
| 10 | Every consequential suggestion shows rule/data/source; model confidence is never the sole evidence |
