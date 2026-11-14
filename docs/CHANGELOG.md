# Changelog
2026-11-14 v0.1: proposed docs, nine agents, ten commands, scripts, fixtures and approval gate.
No application code implemented.
2026-11-14: Scope approved as written by user; local git repo initialized; Python missing blocks T01.
2026-11-14: Python 3.15.2 installed; environment checks pass; ISS-001 resolved.
2026-11-14 T01: package scaffold, quality gates (ruff/mypy/pytest/build/pip check), CI workflow, .gitattributes; 75 smoke tests; review fixes applied.
2026-11-14 T02: lexer, parser, immutable AST with spans, validation and diagnostics; 430 tests total; review/security fixes applied.
2026-11-14 T03: Thompson NFA, subset DFA with sink and symbol classes, immutable budgets enforced during expansion; 1151 tests.
2026-11-14 T04: Hopcroft minimization with canonical numbering, MinimizedDFA, bounded tracing; review/security fixes; 1756 tests.
2026-11-14 T05: product BFS comparison with shortest lexicographic witnesses, honest INCONCLUSIVE, ComparisonReport + canonical JSON, bounded graph JSON; 2306 tests.
2026-11-14 T06: regex-change CLI (compare/trace/export/check-cases), strict case bundles, safe file output, device-path refusal; flaky budget-generator tests fixed; 2595 tests.
2026-11-14 T07: loopback HTTP API (compare/trace/export/dialect), spawn-per-request worker with 5 s limit, `serve` command; extra HTTP codes (400/403/404/405/408/415/503) verified and documented in API.md with user approval; slowloris header-timeout fix; 3092 passed, 4 skipped. ISS-014 resolved.
2026-11-14 M1: UI/UX blueprint and clickable workspace mockup (docs/UI_UX_BLUEPRINT.md, docs/mockups/).
2026-11-14 T08a: web UI foundation (static allowlist route and favicon, tokens/theme, compare flow, verdict band, Differences and Metrics tabs, report/cases downloads, dialect and shortcuts sheets, error and stale-result states); CSP tightened (no data: images, form-action none, connect-src, require-trusted-types-for) and COOP added; playwright dev dependency, tests/browser (71) and tests/ui (27 node); 3305 passed, 3 skipped. T08 stays IN_PROGRESS: Trace tab, Automata graphs/table, a11y polish remain.
2026-11-15 T08b: Trace tab (Trace this on witnesses, trace textarea, sequential old/new POST /api/trace, per-side Step/Consumed/State table, summary, dead-state label, escaped control characters, windowed long inputs, non-ASCII and INCONCLUSIVE handling); toast de-duplication, exact-input lifecycle, MAX_STATE_ID guard; web.py STATIC_ASSETS gained trace-logic.js and view/trace.js; 3362 passed, 3 skipped. T08 stays IN_PROGRESS; next T08c.
2026-11-15 T08c: Automata tab between Trace and Metrics (Old/New and NFA/DFA/Minimized switches, SVG graph built with createElementNS/textContent, transition table default below 720 px, accepting/dead/start markers, merged parallel edges, escaped and capped labels, UI limits 150 states/1000 edges, "Not built" and "Omitted: reason" states, "Show in Automata" from trace rows per D-078); web.py STATIC_ASSETS gained graph-logic.js and view/automata.js; tests/browser/test_t08a_a11y.py tab order updated; 3391 passed, 3 skipped. No table fallback for omitted stages (ISS-019). T08 stays IN_PROGRESS; next T08d.
