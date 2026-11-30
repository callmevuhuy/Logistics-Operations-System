# Logistics Operations System — Project Pack (Phase 1)

Start here: **AGENTS.md** → **HANDOFF.md** → `docs/01_ROADMAP.md`.

| File | Audience | Purpose |
|---|---|---|
| AGENTS.md | agents/devs | Contract: critical rules, invariants, checks, report format |
| HANDOFF.md | agents/devs | Living state between sessions |
| docs/00_SRS_ANALYSIS.md | owner (VN) | Investigation, risks, ambiguities, questions |
| docs/01_ROADMAP.md | owner (VN) | Milestones M0–M10, exit gates, risks |
| docs/02_ARCHITECTURE.md | devs | Stack, layers, data model, DB constraints, concurrency recipes |
| docs/03_WORKFLOW.md | devs | Task lifecycle, DoD, prompts |
| docs/04_BACKLOG_TRACEABILITY.md | all | 40 stories ↔ milestone ↔ rules ↔ tests ↔ status |
| docs/05_TEST_PLAN.md | QA/devs | Suites, NEG mapping, UAT data, perf |
| docs/06_DECISIONS.md | all | Decisions D-xx, assumptions A-xx, open questions Q-xx |
| docs/07_PHASE2_READINESS.md | all | Constraints for the later AI phase |
| docs/08_DOMAIN_RULES.md | devs | Condensed SRS: roles, BR, state machines, examples |
| docs/09_ERD_AND_DB_DESIGN.md | all | **Schema authority (v2.1)**: ERD, 50 tables, constraints, triggers, DB roles, migration plan, DB test catalogue |
| AGENTS_STAGE2.md | agents/devs | Stage 2 (AI) rules: approved-scope only, no writes to Phase 1, delegated authority, eval-first |
| docs/10_STAGE2_AI_ANALYSIS.md | owner (VN) | Investigation of the 2 Stage 2 PDFs, readiness vs Phase 1, scoring of 28 requirements, questions |
| docs/11_STAGE2_AI_ROADMAP.md | owner (VN) | Stage 2 stages S0–S8, Phase 1 hooks per milestone, risks, go-live |
| docs/12_AI_INTEGRATION_CONTRACT.md | devs | Contract Phase 1 ↔ AI service: auth, events, APIs, slots, pending_action, PII |
| docs/13_STAGE2_AI_ARCHITECTURE.md | devs | AI service architecture, AI DB outline, pipelines, security, eval, AINFR mapping |
| docs/14_AI_REQUIREMENT_CARDS.md | all | Requirement card template, T1 cards, registry of 28 AI requirements |
| docs/handoff/TEMPLATE_milestone.md | devs | Milestone handoff template |
| docs/srs/*.pdf | all | Original SRS (authoritative) |
| docs/srs_stage2/*.pdf | all | Stage 2 proposal and AI requirements (PROPOSED, scope chosen per Mock Project) |
