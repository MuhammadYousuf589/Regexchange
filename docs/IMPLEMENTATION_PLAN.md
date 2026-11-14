# Task plan
All initially NOT_STARTED. T01 blocked until consolidated scope approval.
Every task includes implementation, relevant tests, review/fix loop, evidence, traceability
and mentor handoff. Main conversation alone verifies completion. No calendar promises.
Statuses NOT_STARTED, IN_PROGRESS, IN_REVIEW, TESTING, BLOCKED, COMPLETED.

| ID | Requirements | Description | Dependency | Owner | Acceptance/Definition of Done | Status | Evidence |
|---|---|---|---|---|---|---|---|
| T01 | NFR-004,NFR-007 | Scaffold package, tools and CI | none | developer | Install package; real quality commands runnable; no empty-suite success claim. | COMPLETED | docs/evidence/T01.md (CI NOT_RUN) |
| T02 | FR-001,FR-002 | Language front end | T01 | developer | LANG-01/02 including spans and unsupported syntax pass. | COMPLETED | docs/evidence/T02.md |
| T03 | FR-003,FR-004,FR-013 | NFA/DFA and budget enforcement | T02 | developer | AUTO-01/02 and allocation-limit tests pass. | COMPLETED | docs/evidence/T03.md |
| T04 | FR-005,FR-008 | Minimization and tracing | T03 | developer | AUTO-03/TRACE-01 preserve acceptance. | COMPLETED | docs/evidence/T04.md |
| T05 | FR-006,FR-007,FR-014 | Product comparison and reports | T04 | developer | CMP-01/02 shortest witnesses, epsilon and unknown status pass. | COMPLETED | docs/evidence/T05.md |
| T06 | FR-010,FR-011 | CLI and regression bundles | T05 | developer | EXPORT-01/CLI-01 round trips, codes and overwrite checks. | COMPLETED | docs/evidence/T06.md |
| T07 | FR-013,FR-014,NFR-005 | Local API and bounded worker | T06 | developer | API-01/LIMIT-01 HTTP limits/cleanup/origin verified. | COMPLETED | docs/evidence/T07.md (QA 101; full suite 3092 passed, 4 skipped) |
| T08 | FR-009,FR-012,NFR-006 | UI and safe graph rendering | T07 | developer | UI-01/02 real-browser journey and safe text rendering. | NOT_STARTED | Not run |
| T09 | NFR-001,NFR-002,NFR-003,NFR-004,NFR-007,NFR-008 | Release validation/docs | T08 | devops-engineer | Clean wheel install, CI OS matrix, independent review and benchmark evidence. | NOT_STARTED | Not run |
Task handoff: ID, requirement IDs, input/output contracts, owned files, dependencies,
acceptance, status, actual commands/exit codes, findings, evidence paths and next action.
