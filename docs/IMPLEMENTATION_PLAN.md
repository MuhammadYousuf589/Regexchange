# Task plan
Scope approved 2026-11-14 (docs/APPROVAL.md). Per-task state: docs/PROJECT_STATUS.md.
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
| T08 | FR-009,FR-012,NFR-006 | UI and safe graph rendering (umbrella; split below) | T07 | developer | UI-01/02 real-browser journey and safe text rendering. | COMPLETED (T08a-T08e done; next T09). Limits: Chrome/Windows only, no screen reader, no axe, no print stylesheet, no table fallback for omitted graph stages (ISS-019), no independent reviewer pass on T08d/T08e tests | docs/evidence/T08a.md, docs/evidence/T08b.md, docs/evidence/T08c.md, docs/evidence/T08d.md, docs/evidence/T08e.md |
| T08a | FR-012,NFR-006 (partial) | UI foundation: static allowlist route, tokens/theme, compare flow, verdict band, Differences + Metrics tabs, exports, dialect sheet, error states | T07 | developer | Real-browser compare journey, safe text rendering, CSP. | COMPLETED | docs/evidence/T08a.md (full suite 3305 passed, 3 skipped; browser 70, node 27) |
| T08b | FR-012,FR-008 | Trace tab and state strip (uses POST /api/trace) | T08a | developer | Trace journey in a real browser. | COMPLETED | docs/evidence/T08b.md (full suite 3362 passed, 3 skipped; real-Chrome trace journey 15/15) |
| T08c | FR-009 | Automata tab: graph layout/render, transition table fallback, omitted-graph handling | T08a | developer | UI-01 graphs and table fallback. | COMPLETED (table fallback for omitted stages not possible, ISS-019) | docs/evidence/T08c.md (full suite 3391 passed, 3 skipped; real-Chrome screenshots light/dark/320 px) |
| T08d | NFR-006 | Accessibility and responsive polish remainder (320/768/1280, reduced motion, contrast, axe-style check, keyboard run of all journeys) | T08b,T08c | developer | Documented a11y evidence. | COMPLETED for measured items (Chrome/Windows; no screen reader, no axe, no print stylesheet, 768/1280 not separately claimed) | docs/evidence/T08d.md (full suite 3454 passed, 3 skipped; no independent reviewer pass on T08d tests) |
| T08e | FR-012,NFR-005 | Browser journey tests and UI safety tests for the remaining tabs | T08b,T08c | qa-engineer | Journeys 1-6 and static safety checks. | COMPLETED for measured items (20 real-Chrome journey/privacy/static-safety tests, Chrome 157/Windows only; one defect fixed, D-T08e-1; no independent reviewer pass) | docs/evidence/T08e.md (full suite 3474 passed, 3 skipped) |
| T09 | NFR-001,NFR-002,NFR-003,NFR-004,NFR-007,NFR-008 | Release validation/docs | T08 | devops-engineer | Clean wheel install, CI OS matrix, independent review and benchmark evidence. | IN_PROGRESS: local parts COMPLETED (gates exit 0; full suite 3474 passed, 3 skipped; AUDIT-9 fixed; clean wheel install and wheel_smoke 23 PASS; NFR-008 benchmark on one machine; CI workflow rewritten but NOT RUN). Remaining: CI run (needs a remote and user permission to push), independent review of the T09 changes, final audit-report refresh, release-check | docs/evidence/T09.md |
Task handoff: ID, requirement IDs, input/output contracts, owned files, dependencies,
acceptance, status, actual commands/exit codes, findings, evidence paths and next action.
