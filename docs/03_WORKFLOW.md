# 03 — Workflow for Developers and Agents

## 1. Task lifecycle
1. **Pick** the next `TODO` story in `04_BACKLOG_TRACEABILITY.md` within the active milestone (`01_ROADMAP.md`). Set status `IN_PROGRESS`.
2. **Read**: `HANDOFF.md` → story row → BR/NFR in `08_DOMAIN_RULES.md` → SRS PDF only for exact wording → open `Q-xx` in `06_DECISIONS.md`.
3. **Test first**: translate each acceptance criterion into tests (happy, reject, permission, audit). Add NEG/concurrency tests named by id: `test_neg12_competing_outbound.py`.
4. **Implement** in this order: model + migration → state/policy → service → API → web → seed/fixtures.
5. **Verify**: run checks in AGENTS.md §7. Run the whole suite when touching `core/`, state machines, or migrations.
6. **Record**: update backlog status (`DONE` only if DoD met), add decisions/questions, update `HANDOFF.md`.
7. **Report** in the AGENTS.md §9 format.

## 2. Branching and commits
`main` always green. Branch `m<N>/<story-id>-<slug>`. One story (or sub-slice) per commit/PR. Message: `<STORY>: <what> (<rules>)`. Release candidates tagged `rc-x.y.z`; UAT/prod use the same immutable tag. Applied migrations are never edited; add a new one.

## 3. Definition of Done (story)
- All acceptance criteria covered by passing tests (happy + rejection)
- Permission tests for every role group (allowed and forbidden, including direct-ID access)
- Audit records asserted for each state/value/assignment/permission change
- Idempotent retry and competing-request tests for NFR-05 operations
- Migration up/down OK; seed data updated if needed
- Public responses use whitelist schemas (BR-18) where applicable
- Lint, types, tests green; backlog + HANDOFF updated

## 4. Definition of Done (milestone) — "exit gate"
Defined in `01_ROADMAP.md` per milestone. Must include: story DoD for all stories, milestone demo script run on a fresh DB (`scripts/seed_uat.py`), full-suite green, `HANDOFF.md` milestone handoff completed from `handoff/TEMPLATE_milestone.md`.

## 5. Parallel work rules (multiple agents)
- One agent owns one module at a time; shared `core/` changes need a short decision record and a full test run.
- Don't change another module's tables; request a service function.
- Migrations: one agent at a time per milestone to avoid Alembic head conflicts (rebase and regenerate if needed).
- Never reformat files you don't own.

## 6. Ambiguity protocol
1. Search `06_DECISIONS.md`. 2. If missing: choose the most conservative reading (reject rather than allow; keep data rather than change), implement behind the smallest possible code surface, write `Q-xx` (question, options, chosen default, impact), flag in the report. 3. The owner resolves → becomes `D-xx`; fix code if different.

## 7. Prompt templates (copy/paste for agents)

**Start a milestone**
> Read AGENTS.md, HANDOFF.md, docs/01_ROADMAP.md (milestone Mx), docs/04_BACKLOG_TRACEABILITY.md. Implement milestone Mx story by story following docs/03_WORKFLOW.md. Stop at the exit gate and produce the milestone handoff. Report per story in the AGENTS.md §9 format.

**Single story**
> Implement story <ID> per AGENTS.md and docs/03_WORKFLOW.md. Rules: <BR/NFR list>. Tests first. Report in §9 format.

**Review/audit pass**
> Review module <name> against docs/08_DOMAIN_RULES.md and the SRS PDFs. List violations of BR/NFR with file:line, missing tests, permission gaps, and audit gaps. Do not fix; output a findings table.

**Bug fix**
> Reproduce with a failing test first, fix minimal, add regression test, update HANDOFF known issues.

**Release candidate**
> Run full suite, E2E-01..03, NEG-01..24, security tests, perf run per docs/05_TEST_PLAN.md; produce the traceability result table (test id, story/BR/NFR, input, expected, actual, pass/fail, evidence, version).

## 8. Documentation hygiene
`HANDOFF.md` = living state (short). `handoff/` = dated milestone handoffs (immutable). `06_DECISIONS.md` = append-only. Keep the SRS PDFs unchanged; changes to scope go through a change-log entry in decisions.
