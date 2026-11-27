# Milestone handoff — M<N> <name> (<date>)

**Author:** | **Commit/tag:** | **Exit gate:** PASS / FAIL

## 1. Scope delivered
Stories: <ids with status> · Not delivered / deferred: <ids + reason>

## 2. Evidence
| Check | Command | Result |
|---|---|---|
| Lint/types | ruff, mypy | |
| Unit/integration/negative | pytest -q | n passed |
| Concurrency | pytest tests/concurrency | |
| Migrations up/down/up | alembic | |
| Demo script on fresh seed | scripts/seed_uat.py | |

## 3. SRS coverage
BR: <ids> · NFR: <ids> · NEG/E2E: <ids> · Test ids and files.

## 4. Decisions and open questions
New D-xx / Q-xx, and answers received.

## 5. Interfaces to be used by later milestones
Service functions / endpoints / events added (name, purpose, invariants).

## 6. Data and schema changes
Migrations added, new constraints/triggers, seed changes.

## 7. Known gaps, risks, tech debt
Explicit list with severity.

## 8. Phase 2 notes
Any new free-text fields, events, whitelists, or knowledge-source considerations.

## 9. How to resume
First 3 commands, first task, files to read.
