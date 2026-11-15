# Architecture v0.1 — APPROVED 2026-11-14 (docs/APPROVAL.md)
Layered Python monolith: pure core, CLI adapter, FastAPI loopback adapter, vanilla JS UI.
Core pipeline: lexer -> recursive-descent AST -> validation -> Thompson NFA -> subset DFA
-> partition-refinement minimization -> product BFS -> report/traces/case export.
Core does not depend on HTTP or a regex/automata library.

Proposed modules (future implementation, not shipped application):
src/regex_change/language/: tokens.py, lexer.py, ast.py, parser.py, validation.py
src/regex_change/automata/: models.py, nfa.py, dfa.py, minimize.py, trace.py
src/regex_change/analysis/: compare.py, budget.py, report.py, cases.py
src/regex_change/: cli.py, web.py, worker.py, static/
Tests: unit, property, integration, security; merge tiny modules when clearer.

Data model: immutable AST nodes with kind/children/spans/char sets/bounds; NFA integer states
with epsilon and labeled edges; DFA canonical integer states, transition table and accepting
set; comparison report and exported cases use schema versions. No relational persistence.

Technology decisions: Python 3.12+ for inspectability; FastAPI for typed requests; uvicorn
local server; plain HTML/CSS/JS avoids Node. Graphs rendered from bounded JSON using safe DOM
SVG creation, not raw user SVG/HTML or shell Graphviz. Provide accessible transition table.
Proposed dev tools pytest/Hypothesis/ruff/mypy/build/coverage/pip-audit; resolve compatible
versions at T01, pin reproducible versions and run checks. Do not invent current versions.

Security: web CPU work in child process, Windows spawn compatible, __main__ guard, timeout,
termination and join; single active worker. Never block event loop with automata construction.
Bind 127.0.0.1 only; validate Host/Origin localhost/127.0.0.1 with configured port; no wildcard
CORS. JSON-only mutation endpoints; measure body before parse; escape all displayed data.
Use textContent for user input, no innerHTML. No persistent input logging, outbound calls,
dynamic execution or uploads. CLI cooperative budget; hard isolation required for HTTP.

Build: Python wheel packages static assets; console command regex-change. Windows/Linux CI
runs quality gates, actual tests, clean wheel install and CLI smoke checks. No hosting action.
Potential exponential DFA growth is managed by honest failure, not hidden approximation.

Event order: user submits -> validate body/origin -> reserve worker -> parse/compile/compare
-> worker returns -> parent joins/cleans -> render; timeout follows cleanup and inconclusive.

## Component diagram
~~~mermaid
flowchart TD
    UI["Local web interface"] --> API["Loopback API"]
    API --> WORKER["Bounded worker process"]
    WORKER --> CORE["Compiler and comparison core"]
    CLI["Command line"] --> CORE
    CORE --> REPORT["Report, trace and cases"]
~~~

## Change-review use cases
One local user compares patterns, traces witnesses, inspects automata and exports cases.
No database ERD is applicable: transient typed structures are the data model.
