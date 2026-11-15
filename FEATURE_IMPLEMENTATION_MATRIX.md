# Feature Implementation Matrix

Refreshed 2026-11-15 at commit `c8b85b2` plus the uncommitted release-check edits. Source of truth for
status: `docs/PROJECT_STATUS.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/evidence/`.
All results are from one Windows 11 machine, CPython 3.15.2, Chrome 157. **CI has never run.**
(An earlier version of this file, dated 2026-11-14, said T07 was uncommitted and T08/T09 not started.
That was true then and is no longer true.)

| ID | Feature | Status | Main files | Evidence |
|---|---|---|---|---|
| FR-001 | Lexer/parser/AST, ASCII full-match dialect | PASS | `language/` | T02 |
| FR-002 | Validation, unsupported-syntax diagnostics | PASS | `language/validation.py` | T02 |
| FR-003 | Thompson NFA | PASS | `automata/nfa.py` | T03 |
| FR-004 | Subset-construction DFA | PASS | `automata/dfa.py` | T03 |
| FR-005 | Hopcroft minimization | PASS | `automata/minimize.py` | T04 |
| FR-006 | Product-BFS comparison, shortest witnesses | PASS | `analysis/compare.py` | T05 |
| FR-007 | Honest INCONCLUSIVE on any limit | PASS | `analysis/compare.py`, `worker.py` | T05, T07 |
| FR-008 | Trace a string through the automata | PASS | `automata/trace.py`, UI Trace tab | T04, T08b |
| FR-009 | Graph rendering | **PARTIAL** | `analysis/graphs.py`, UI Automata tab | T08c. Omitted stages have no table fallback (ISS-019, needs user decision) |
| FR-010 | Regression case bundles | PASS | `analysis/cases.py` | T06 |
| FR-011 | CLI (compare, trace, export, check-cases, serve) | PASS | `cli.py` | T06, T07 |
| FR-012 | Local web workflow | PASS with limits | `static/`, `web.py` | T08a-e. Chrome/Windows only |
| FR-013 | Resource limits (core and HTTP) | PASS | `analysis/budget.py`, `web.py`, `worker.py` | T03, T07 |
| FR-014 | Same canonical report over CLI and HTTP | PASS | `analysis/report.py`, `web.py` | T05, T07 |
| NFR-001 | Correctness (fixtures, oracle, property tests) | PASS locally | tests/unit, tests/qa | T03-T05 |
| NFR-002 | Resource control | PASS locally | budgets, worker | T03, T07. Residuals ISS-007, 015, 016 |
| NFR-003 | Determinism | PASS locally | canonical numbering | T03, T05 |
| NFR-004 | Portability (Linux/Windows, Python 3.12+) | **PARTIAL / NOT_RUN** | `ci.yml` | Windows + 3.15 only. ISS-029 |
| NFR-005 | Local safety and privacy | PASS locally | `web.py`, static JS | T07, T08a, T08e, release security audit |
| NFR-006 | Accessibility | **PARTIAL** | UI | Measured in Chrome only. No screen reader, no axe (ISS-020) |
| NFR-007 | Quality gates | PASS locally | ruff, mypy, pytest | T09, release-check |
| NFR-008 | Performance target | Measured, one machine | `scripts/benchmark.py` | T09 |

## Engineering rules (CLAUDE.md), checked by the release code review
- No regex or automata library in production code (grep of `src`: no matches). Python `re` is used only in tests and scripts.
- No `eval`/`exec`/`shell=True` in production code.
- A tripped limit gives INCONCLUSIVE, never a false equivalence. The empty-string witness `""` is kept distinct from null in the core, JSON and UI.
