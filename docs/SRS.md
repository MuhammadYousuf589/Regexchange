# SRS v0.1 — APPROVED 2026-11-14 (docs/APPROVAL.md)
IEEE 29148-style requirements; no certification claim.
Purpose: implementation-ready local regex change analyzer.
Normative semantics: LANGUAGE_SPEC.md. Interfaces: architecture/API.md.
Sources: U1 conversation (software-only, own algorithms, learning and substantive depth).
D1 proposed engineering defaults (all detailed requirements below). Do not label D1 user-approved.
Priorities P0 critical, P1 high, P2 future. Register: DISCOVERY_REGISTER.md.
## Users and scope
One local developer role; no admin, login, role permissions, notifications or cloud accounts.
CLI and loopback UI share pure analysis core. No database, migrations, ORM or background jobs.
User explicitly saves reports; no server-side pattern persistence. No business-rule correctness proof.
## Functional requirements
- FR-001 P0: Tokenize and parse documented dialect with source spans; explicitly reject unsupported syntax. Acceptance: LANG-01; tasks T02.
- FR-002 P0: Validate AST, character ranges, repeat bounds and nesting before automata expansion. Acceptance: LANG-02; tasks T02.
- FR-003 P0: Build epsilon-NFA using Thompson construction and implement epsilon closure. Acceptance: AUTO-01; tasks T03.
- FR-004 P0: Construct DFA using subset construction with complete rejecting-sink semantics. Acceptance: AUTO-02; tasks T03.
- FR-005 P1: Minimize reachable DFA and report before/after state counts. Acceptance: AUTO-03; tasks T04.
- FR-006 P0: Use product BFS to find shortest lexicographically first added and removed witnesses. Acceptance: CMP-01; tasks T05.
- FR-007 P0: Report exact equivalence/inclusion only when justified by completed search. Acceptance: CMP-02; tasks T05.
- FR-008 P1: Trace input through both DFAs with one state per prefix and final acceptance. Acceptance: TRACE-01; tasks T04.
- FR-009 P1: Render bounded NFA/DFA/minimized graphs and provide transition table fallback. Acceptance: UI-01; tasks T08.
- FR-010 P1: Export/import versioned JSON cases with pinned old/new expectations. Acceptance: EXPORT-01; tasks T06.
- FR-011 P0: Provide compare, trace, export, check-cases and serve CLI workflows. Acceptance: CLI-01; tasks T06.
- FR-012 P1: Provide accessible local web workflow for compare/trace/graphs/export. Acceptance: UI-02; tasks T08.
- FR-013 P0: Enforce allocation/time/body/concurrency budgets and honest inconclusive status. Acceptance: LIMIT-01; tasks T03,T07.
- FR-014 P1: Expose stable structured HTTP/CLI report including dialect, diagnostics and metrics. Acceptance: API-01; tasks T05,T07.
## Nonfunctional requirements
- NFR-001 P0 Correctness: hand-checked acceptance fixtures, independent differential/property
  tests and all directional comparison/limit suites pass. Sampling never proves equivalence.
- NFR-002 P0 Resource control: apply every LANGUAGE_SPEC budget during expansion; hard web
  worker timeout 5s, max 1 active worker. Limit results never claim no differences.
- NFR-003 P1 Determinism: canonical state IDs and alphabet ordering; same inputs/config/version
  produce same semantic JSON excluding elapsed-time metrics.
- NFR-004 P1 Portability: Python >=3.12; Windows/Linux installation and execution verified in CI.
- NFR-005 P0 Security: loopback binding; bounded input; no pattern execution/eval/exec; no raw
  input logging by default; safe text rendering; restrictive Host/Origin handling.
- NFR-006 P1 Accessibility: labels, keyboard actions, visible focus, non-color status and table
  fallback for graphs; clearly display empty strings and escaped control characters.
- NFR-007 P1 Quality: ruff, formatting, mypy, pytest, package build and pip check pass;
  measure coverage and review untested critical branches without fabricating coverage targets.
- NFR-008 P1 Performance target: 95% of documented small demo corpus within 2s excluding
  process start on a documented machine. Proposed target, not measured performance.

## Behavior and workflows
Equivalent: both directional differences empty. Expanded: only new-minus-old nonempty.
Narrowed: only old-minus-new nonempty. Changed: both nonempty.
Unresolved search => INCONCLUSIVE, unknown relation. Invalid syntax is an error, not a verdict.
Enter pair -> validate -> compile -> compare -> inspect -> export. Errors preserve typed input.
CLI output files refuse overwrite absent --force. Case JSON never contains executable code.
## Models/interfaces
AST with spans, NFA, DFA, report, trace and case bundle specified in architecture docs.
No ER diagram or database/API authentication needed for a nonpersistent loopback application.
## Reliability/deployment
Structured syntax/unsupported/limit/internal errors; no stack traces in HTTP.
Kill and join over-budget worker, return honest status. No persisted jobs or recovery service.
Wheel includes static UI; local serve command. Change 2026-12-01 (APPROVAL.md, D-091): optional
`serve --public` demo hosting on Render (render.yaml); no other production hosting/deployment.
## Exclusions/future
No Unicode, backreferences, lookarounds, flags, capture extraction, search mode, anchors,
ReDoS analysis, native-code backend, AI integration, shared users or cloud hosting.
Later Unicode/source-file integration requires explicit scope change and revised tests.
## Acceptance/release
T01–T09 evidence complete; fixtures pass CLI/HTTP; Windows/Linux CI results and real browser
journey available; no unresolved high/critical defects. Full requirements matrix maintained.
## Glossary
Language: accepted strings. AST: abstract syntax tree. NFA: nondeterministic finite automaton.
DFA: deterministic finite automaton. Witness: string accepted by exactly one side.
Inclusion: L(old) subset L(new) iff old-minus-new empty. Epsilon: empty string.
Inconclusive: stopped before necessary proof completed.
