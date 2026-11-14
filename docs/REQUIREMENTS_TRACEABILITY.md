# Traceability
All detailed requirements source D1 proposed; priority and exact acceptance in SRS.
Initial status PROPOSED / NOT_IMPLEMENTED. Dependencies follow task plan.
Update implementation/test/evidence paths after each task, never mark done on assertion.

| ID | Priority | Acceptance suite | Tasks | Implementation | Test evidence |
|---|---|---|---|---|---|
| FR-001 | P0 | LANG-01 | T02 | src/regex_change/language/ | tests/unit/ PASS (docs/evidence/T02.md) |
| FR-002 | P0 | LANG-02 | T02 | src/regex_change/language/validation.py | tests/unit/test_validation.py PASS (docs/evidence/T02.md) |
| FR-003 | P0 | AUTO-01 | T03 | src/regex_change/automata/nfa.py | tests/unit/test_nfa.py PASS (docs/evidence/T03.md) |
| FR-004 | P0 | AUTO-02 | T03 | src/regex_change/automata/dfa.py | tests/unit/test_dfa.py PASS (docs/evidence/T03.md) |
| FR-005 | P1 | AUTO-03 | T04 | src/regex_change/automata/minimize.py | tests/unit/test_minimize.py PASS (docs/evidence/T04.md) |
| FR-006 | P0 | CMP-01 | T05 | src/regex_change/analysis/compare.py | tests/unit/test_compare.py PASS (docs/evidence/T05.md) |
| FR-007 | P0 | CMP-02 | T05 | src/regex_change/analysis/compare.py | tests/unit/test_compare.py PASS (docs/evidence/T05.md) |
| FR-008 | P1 | TRACE-01 | T04, T08b (UI) | src/regex_change/automata/trace.py; UI: static/js/trace-logic.js, js/view/trace.js | tests/unit/test_trace.py PASS (docs/evidence/T04.md); UI part: tests/browser/test_t08b_*.py, tests/ui/trace.test.mjs PASS locally on Chrome/Windows (docs/evidence/T08b.md) |
| FR-009 | P1 | UI-01 | T08 (T08c) | PARTIAL: Automata tab with NFA/DFA/minimized SVG graphs and a transition table (static/js/graph-logic.js, js/view/automata.js); omitted stages show the reason but have no table fallback (ISS-019) | tests/browser/test_t08c_automata.py, tests/ui/graph.test.mjs PASS locally on Chrome/Windows (docs/evidence/T08c.md) |
| FR-010 | P1 | EXPORT-01 | T06 | src/regex_change/analysis/cases.py | tests/unit/test_cases.py PASS (docs/evidence/T06.md) |
| FR-011 | P0 | CLI-01 | T06 (serve: T07) | src/regex_change/cli.py | tests/integration/test_cli.py PASS (docs/evidence/T06.md); serve PASS locally (src/regex_change/web.py; tests/integration/test_web.py, tests/qa/test_t07_web_acceptance.py; docs/evidence/T07.md; shutdown exit 0 tested) |
| FR-012 | P1 | UI-02 | T08 | PARTIAL (T08a, T08b): src/regex_change/static/ and web.py static routes: compare, verdict, Differences, Metrics, Trace tab (js/trace-logic.js, js/view/trace.js, POST /api/trace), report and cases export, dialect sheet. Graphs NOT built (T08c) | tests/browser (T08a 71; T08b files test_t08b_trace.py, test_t08b_followup.py), tests/ui (incl. trace.test.mjs) via tests/integration/test_ui_logic.py, tests/integration/test_static.py PASS locally on Chrome/Windows; full suite 3362 passed, 3 skipped (docs/evidence/T08a.md, docs/evidence/T08b.md); real-Chrome trace journey 15/15; graph part of FR-012 Not run |
| FR-013 | P0 | LIMIT-01 | T03,T07 | analysis/budget.py (core); src/regex_change/web.py, worker.py (HTTP) | core PASS (docs/evidence/T03.md); HTTP PASS locally (docs/evidence/T07.md: 413/429/408, 5 s worker timeout => INCONCLUSIVE, header timeout) |
| FR-014 | P1 | API-01 | T05,T07 | analysis/report.py (schema); src/regex_change/web.py (HTTP) | schema PASS (docs/evidence/T05.md); HTTP PASS locally (docs/evidence/T07.md; tests/qa/test_t07_web_acceptance.py, CLI byte parity) |
| NFR-001 | See SRS | See testing strategy | See plan | Not implemented | Not run |
| NFR-002 | See SRS | See testing strategy | See plan | Not implemented | Not run |
| NFR-003 | See SRS | See testing strategy | See plan | Not implemented | Not run |
| NFR-004 | P1 | CI matrix | T01,T09 | pyproject.toml, .github/workflows/ci.yml | Windows/3.15 local PASS (docs/evidence/T01.md); CI NOT_RUN |
| NFR-005 | See SRS | See testing strategy | T07 | src/regex_change/web.py, worker.py (loopback bind, Host/Origin/Sec-Fetch-Site checks, headers, bounded worker, sanitized logging) | PASS locally for HTTP surface (docs/evidence/T07.md); accepted limits ISS-015..018; UI-side safety for the T08a screens: textContent-only rendering, no external URLs, CSP with Trusted Types verified by browser tests and security re-audit PASS (docs/evidence/T08a.md); Trace/Automata screens NOT_RUN |
| NFR-006 | See SRS | See testing strategy | T08a, T08d | PARTIAL: labels, tablist/dialog markup, skip link, keyboard compare/swap/tabs/dialogs, non-color status (static/index.html, js/view/); T08d: input underline on --edge, forced-colors rules (static/css/app.css) | tests/browser/test_t08a_a11y.py, tests/browser/test_t08d_a11y.py, tests/ui/test_t08d_contrast.py PASS in Chrome 157/Windows only (docs/evidence/T08a.md, T08d.md): 49 contrast pairs, no horizontal scroll at 320 px, targets >= 24 px, keyboard walk and focus ring, reduced motion, forced-colors emulation, text spacing, headings/landmarks/ids/names. NOT run: screen reader, axe/Lighthouse, other browsers, real High Contrast/zoom/touch, print stylesheet (none), dialog focus-ring contrast, 768/1280 not separately claimed, independent review of T08d tests; omitted-stage table fallback absent (ISS-019) |
| NFR-007 | P1 | verify.py --application | T01,T09 | pyproject.toml, tests/test_smoke.py | Local gates PASS (docs/evidence/T01.md) |
| NFR-008 | See SRS | See testing strategy | See plan | Not implemented | Not run |
