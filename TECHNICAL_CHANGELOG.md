# Technical Changelog

Refreshed 2026-11-15. This is a summary of `git log` (22 commits, none pushed; no remote exists).
The detailed per-task log is `docs/CHANGELOG.md`; evidence per task is in `docs/evidence/`.

| Commit | Date | Change |
|---|---|---|
| b8c8842 | 2026-11-14 | Baseline: environment, approved scope, decisions |
| 74e5eff | 2026-11-14 | T01 scaffold, quality gates, CI workflow |
| 72b73e7, c52e1d0 | 2026-11-14 | T02 language front end; independent QA |
| 2b21d27, 197548b | 2026-11-14 | T03 Thompson NFA, subset DFA, budgets; QA |
| 6657a1a, 03a1c07 | 2026-11-14 | T04 minimization and tracing; QA |
| a05d335, 2dbb5cb | 2026-11-14 | T05 product comparison, reports, graph JSON; QA |
| f19e455, e16f7c2 | 2026-11-14 | T06 CLI and case bundles; QA |
| 6b34e58, 606c165 | 2026-11-14 | T07 loopback HTTP API, bounded worker, `serve`; QA |
| fdd4126 | 2026-11-14 | M1 UI/UX blueprint and mockup |
| a5d2c4b | 2026-11-14 | T08a UI foundation and compare flow |
| 83ce716 | 2026-11-15 | T08b Trace tab |
| 0aaad63 | 2026-11-15 | T08c Automata tab (SVG graphs, tables) |
| fc837ae | 2026-11-15 | T08d accessibility and responsive polish |
| e3e9a37 | 2026-11-15 | T08e browser journeys; fix for dialog focus being stolen (D-T08e-1) |
| 0dabae5 | 2026-11-15 | T09 local parts: robust timing tests, wheel smoke, benchmark, CI workflow (unrun) |
| c8b85b2 | 2026-11-15 | T09 review follow-ups: load-tolerant tests, end-to-end near-budget test, stricter scripts |

Release-check edits (2026-11-15, see commits after `c8b85b2`): benchmark no longer crashes on an empty
corpus; stale docs corrected (headers, traceability NFR-001/002/003 and FR-012, status lines); five
root reports refreshed.

Release verification (2026-11-15, resumed session): one new test file
`tests/browser/test_release_hostile_labels.py`; documentation updates only otherwise. No production
code, architecture or approved semantics changed.
