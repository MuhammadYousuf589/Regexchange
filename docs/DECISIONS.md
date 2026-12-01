# Decisions
D-001 APPROVED 2026-11-14 ASCII full match; D-002 APPROVED Python/FastAPI/vanilla JS;
D-003 APPROVED own algorithms, oracle-only external engines;
D-004 APPROVED inconclusive on limits; D-005 APPROVED main-thread agent orchestration.
(User approval recorded in APPROVAL.md.) D-006 superseded: implementation starting.
Record actual approval, alternatives, rationale and affected requirements for changes.

## Interpretations within approved text (main coordinator, 2026-11-14, from auditor preflight)
These pick one reading of ambiguous approved text; none changes approved semantics.
- D-007 Pattern length (256 raw source chars), group nesting depth (32) and repeat bound (100)
  are VALIDATION diagnostics (invalid: compare exit 2 / HTTP 422), per FR-002 "before automata
  expansion". Only NFA/DFA/product/deadline limits yield INCONCLUSIVE (exit 3 / HTTP 200).
- D-008 "AST depth" = group nesting depth (bounds parser recursion).
- D-009 Budget trip rule: N allowed, abort on attempt to create N+1. DFA count includes the
  materialized rejecting sink. Product budget counts visited pairs. 2s deadline uses a
  monotonic clock and covers one whole request (both compiles + comparison).
- D-010 Witness order: shortest, then lexicographically smallest by ASCII code 0..127. BFS
  checks acceptance before expansion ("" first), expands symbols ascending, first parent kept.
  If symbol classes are used, emit the smallest code in the class. Verify vs brute force.
- D-011 INCONCLUSIVE with one verified witness: top-level relation/booleans null, compare exit 3,
  per-direction completeness flags retained.
- D-012 CLI export when inconclusive: write no file, exit 3 (matches API). check-cases exit:
  malformed bundle 2, limit 3, mismatch 1.
- D-013 Class range endpoints: single-character escapes (\n \r \t \xHH, escaped metachars)
  allowed; set escapes (\d \w \s \D \W \S) not allowed. \xHH accepts either hex case, 00-7F only.
- D-014 FR-008 "trace through both DFAs": trace command/endpoint traces one pattern (per API);
  comparison UI/report traces witnesses through both sides by invoking it per side.
- D-015 T01 declares no console entry point (cli.py is T06); FastAPI/uvicorn deps added at T07.
  `serve` (FR-011) is verified at T07; T05 covers API-01 report schema only, HTTP parity at T07.
## T02 interpretations (developer-proposed, judged spec-consistent by independent review 2026-11-14)
- D-016 (A1) \A \z \Z \G \b \B => unsupported_syntax (anchor escapes); other unknown escapes => unknown_escape.
- D-017 (A2) Stacked/lazy/possessive quantifiers => unsupported_syntax; quantifier with no atom => syntax_error.
- D-018 (A3) Bounds parsed by decimal value; leading zeros accepted (a{007} = a{7}).
- D-019 (A4) \f \v \a \e rejected (spec lists only \n \r \t \xHH); \s still includes FF(12) and VT(11).
- D-020 (A5) Class whose set is empty (e.g. [^\x00-\x7F]) is valid and denotes the empty language.
- D-021 (A6) Unescaped hyphen that cannot be a range separator ([a-], [-a], [a-b-c]) => invalid_range.
- D-022 (A7) Lengths and spans count Python code points. T07/T08 must convert for JS UTF-16 if needed.
- D-023 (A8) Limits MAX_PATTERN_LENGTH/MAX_GROUP_DEPTH/MAX_REPEAT_BOUND are defined in
  language/validation.py; T03 budget module imports them, never redefines.
- D-024 One syntax diagnostic per pattern (first by position); invalid characters reported together.
- D-025 validate() hardening for hand-built ASTs: MAX_AST_NODES=1024 (expanded count), MAX_AST_DEPTH=256
  (all node kinds), exact node types, plain ints (bool rejected), child spans within parent => invalid_ast.
  parse() output stays well below (<400 nodes, height ~135 at 256 chars).
- D-026 Diagnostic caps: <=20 per-character diagnostics + 1 summary; pattern_too_long span fixed [256,257);
  repeat bounds longer than 6 digits are not echoed in messages.
## T03 interpretations (developer-proposed 2026-11-14; accepted by independent code review)
- D-027 DFA sink id = its BFS discovery position (not fixed); DFA.sink is None when no transition is missing.
- D-028 Per-side counters are per automaton build (peak kept), not cumulative across rebuilds.
- D-029 Deadline trips only when elapsed > limit (exactly 2.0s allowed); NFA build checks every 256 allocations.
- D-030 Limits may be lowered (>=1) only via Budget constructor (tests); values above defaults raise ValueError.
- D-031 Symbol classes: coarsest partition of 0..127 preserving every edge label, ordered by smallest code;
  canonical DFA ids equal those of a per-code ascending BFS. T04 minimization performs language reduction.
- D-032 Budget immutable after construction (read-only mapping/properties; guards request-driven or
  accidental change, not same-process malicious code). Clock: bad first reading => ValueError; bad or
  backwards later reading => deadline exceeded (fail closed); constant fake clock allowed.
- D-033 Hand-built ASTs that exhaust Python recursion => ValueError("AST too deep") at build_nfa boundary;
  parse() output cannot reach it. compile_pattern checks the deadline before parsing.
- D-034 automata.joint_classes(a, b): joint symbol partition ordered by smallest code, for T05 product BFS.
## T04 interpretations (developer-proposed 2026-11-14; accepted by independent code review)
- D-035 MinimizedDFA is a separate model; its `sink` = the unique dead state (rejecting, absorbing, cannot
  reach acceptance), None if none. Differs from DFA.sink (empty NFA subset). Source metadata only in
  MinimizationResult.blocks (sorted original ids).
- D-036 Minimization merges symbol classes to the coarsest partition preserving the minimal transition
  function, then BFS-numbers states by ascending smallest code, so equal languages => equal MinimizedDFA.
- D-037 Minimization admits no count budget (never adds states); it checks the shared request deadline.
  Unreachable states dropped; `before` = input num_states; report minimized_states = after.
- D-038 Trace: check order automaton -> max_length (0..4096, cannot be raised) -> str type -> length
  (span [max_length, max_length+1)) -> first non-ASCII char (exact span). No budget for trace (<=4096 steps).
- D-039 Trace input must be exactly `str` (subclasses => TypeError); max_length non-int/bool => TypeError,
  out of 0..4096 => ValueError. DFA/MinimizedDFA containers must be exact tuples/frozensets, start exactly int 0.
- D-040 dfa.accepts is an internal helper (no 4096 cap). CLI/HTTP adapters (T06/T07) must validate trace
  input via check_trace_input; T05 product BFS runs on MinimizedDFA where `sink` is the unique dead state.
## T05 interpretations (developer-proposed 2026-11-14; accepted by independent code review)
- D-041 Product BFS prunes pairs from which no unresolved direction can still be witnessed (added needs
  new side alive, removed needs old side alive; alive = not MinimizedDFA.sink). visited_pairs counts
  admitted (discovered) pairs incl. start; product budget N allowed, N+1 aborts.
- D-042 A witness found before a limit trips is final and complete (BFS discovery order = shortlex order).
  metrics.partial is true exactly when status is INCONCLUSIVE; "changed" proved early is not partial.
- D-043 compare_patterns raises InvalidPatternsError (subclasses Exception, NOT ValueError) carrying both sides'
  diagnostics; report.diagnostics is therefore always [] (field kept for schema). Adapters must catch
  InvalidPatternsError before generic ValueError.
- D-044 Graph JSON per side {nfa, dfa, minimized}; each {kind, omitted, reason, states, start, accepting,
  sink, edges} (extra `sink` key for UI). Labels printable ASCII; space shown as \x20; - and ^ escaped.
- D-045 Witness length is not capped (bounded by product budget); may exceed trace limit 4096 — T06/T08
  must handle tracing long witnesses (e.g. skip/truncate trace with explanation).
- D-046 analyze_patterns(old, new) -> Analysis(report, old/new SideAnalysis{ast, nfa, dfa, minimized})
  for T06 export / T07; compare_patterns = analyze_patterns(...).report. Graph labels: single code bare,
  one run of >=3 codes "a-c", any other set bracketed ("[ab]").
## T06 interpretations (developer-proposed 2026-11-14; accepted by independent code review)
- D-047 CLI: unexpected exceptions (incl. ValueError) and Ctrl-C => exit 4 with a one-line sanitized
  message (stays within 0-4 contract). Usage errors => 2. Output ASCII; witnesses quoted/escaped,
  "" shown as `"" (empty string)`; direction null shown as "none (proved)" or "unknown (search incomplete)".
- D-048 JSON shapes: compare --json = canonical_json(report); invalid => {schema_version, dialect,
  status:"INVALID", diagnostics[{code,message,side,start,end}]} exit 2. trace --json = {schema_version,
  dialect, status COMPLETE|INCONCLUSIVE, pattern_valid, accepted|null, states|null (minimized DFA ids),
  input_length, reason|null}; trace diagnostics sides "pattern"/"input".
- D-049 --output: no file for invalid input; exclusive create without --force; --force = temp file in same
  dir + os.replace; directory or empty path refused even with --force; confirmation on stderr.
- D-050 Bundle: build_bundle(analysis, *, old, new); witnesses first, then <=20 representatives (shortlex
  length 0..3 over sorted smallest codes of joint_classes), dedupe; witnesses >4096 chars excluded with
  warning; origin prefix "model:". Loader: 3 MiB cap before parse, UTF-8 without BOM, duplicate keys/NaN
  rejected, exact keys/types; origin 1..64 printable ASCII; duplicate inputs allowed; invalid pattern in
  bundle => invalid-pattern error (exit 2). BundleError subclasses Exception (not ValueError).
- D-051 T06 fix round: check-cases and --output refuse non-regular files and (on Windows) reserved device
  names incl. \.\ and \?\ prefixes (blocks legitimate long-path names too); writes clean up on any
  BaseException; stdout buffered per command and a broken pipe keeps the command's exit code; at most
  20 mismatches listed; export warns (exit 0) when excluded witnesses mean the bundle may not capture the
  change; non-finite JSON floats rejected as invalid_constant. Shared payload builders in analysis/report.py
  (canonical_dumps, diagnostic_dict, invalid_payload, trace_payload) for CLI and HTTP parity.
- D-052 Generated-pattern Hypothesis tests discard examples that legitimately exceed budgets (reject());
  budget overflow is covered by explicit tests (incl. the found pattern => dfa_states 2000).
## T07 interpretations (developer-proposed 2026-11-14; pending independent review)
- D-053 HTTP status additions beyond API.md: 400 bad/duplicate Host or bad Content-Length; 403 POST with
  Origin present but not http://127.0.0.1:PORT or http://localhost:PORT (incl. "null"); 415 POST non-JSON
  Content-Type; 429 with Retry-After: 1. Non-422 errors use {status:"ERROR", message} (fixed text).
  POST without Origin allowed (non-browser clients); GET not Origin-checked. Request-shape 422 uses code
  invalid_request, side null, span 0-0, fixed messages.
- D-054 Worker: fresh spawn child per request; non-blocking single slot (busy => 429, no queue);
  5.0 s wall clock; timeout => terminate, join(1), kill, join(1), then INCONCLUSIVE "worker timeout".
  timeout=/target= are test-only parameters never reachable from HTTP. Results are builder dicts.
- D-055 Runtime deps fastapi>=0.110, uvicorn>=0.29 (installed fastapi 0.162.7, uvicorn 0.54.0, pydantic
  2.14.3 cp315 wheels); dev httpx>=0.27. docs/openapi disabled; access log and proxy headers off;
  serve default port 8765, host fixed 127.0.0.1, exclusive bind on Windows.
## T07 fix round (developer-proposed 2026-11-14; pending independent review)
- D-056 D-053 completeness (HTTP codes beyond API.md): 408 body not complete within 10 s (Connection: close);
  403 also for POST with Sec-Fetch-Site present and not same-origin/none (GET not checked); 503 plain text
  from uvicorn above 16 concurrent connections; 400 for malformed/duplicate Content-Length on any method
  (incl. GET); 404/405 sanitized; every non-422 error body is {status:"ERROR", message:<fixed text>}.
  400/403/413/415/408 rejections send Connection: close because the body is not consumed, so no later request
  can ride on a half-read connection.
- D-057 Header-phase timeout: a uvicorn H11Protocol subclass (web._HeaderTimeoutProtocol, passed as
  uvicorn http=) closes any connection that has not completed a request head within
  HEADER_TIMEOUT_SECONDS (10 s) of connecting or, on an idle keep-alive connection, of the first byte of the
  next request. Slow-drip sends do not reset it. Fixes slow-header exhaustion of the 16-connection cap
  (stalled connections previously caused permanent 503). No new dependency.
- D-058 Logging: configure_logging adds one root handler that prints only fixed uvicorn/starlette/fastapi
  message text; records of other loggers (asyncio, h11, ...) print only logger name and level ("details
  suppressed"); tracebacks and stack info are never printed. Nothing request-derived reaches stderr.
- D-059 Cross-Origin-Resource-Policy: same-origin added to every response.
- D-060 Worker _stop raises WorkerFailure if the child is still alive after terminate, kill and two bounded
  joins (internal error, never a verdict; slot released by the finally). The pipe's sender end is closed also
  when Process construction fails.
- D-061 pydantic>=2 declared explicitly as a runtime dependency (web.py imports it directly); the lock
  already pins pydantic==2.14.3, so it is unchanged.
- D-062 Lone-surrogate JSON strings (e.g. "\ud800") already give 422 (INVALID); regression tests added.
- D-063 uvicorn is bounded to the tested range (pyproject uvicorn>=0.29,<0.55; lock has 0.54.0) because
  web._HeaderTimeoutProtocol uses H11Protocol internals (loop, transport, cycle, cycle.response_complete,
  connection_made/data_received/handle_events/connection_lost). A test asserts they exist and names the
  uvicorn version when they do not.
- D-064 Fault visibility: every swallowed fault (outer guard, _dispatch, the app Exception handler) and every
  WorkerFailure writes ONE fixed stderr line "request failed: <ExceptionClassName>" (worker.log_fault); never
  message, args, traceback or request data. A WorkerFailure is logged where it is raised, so _dispatch does
  not log it a second time.
- D-065 Slot contract clarified, semantics unchanged: the worker slot is released by run_job's finally
  after the stop attempt (terminate, join, kill, join). If a child survives kill() the call raises
  WorkerFailure (internal error) and the slot is released anyway. The earlier docstring claim "released only
  after the child is confirmed dead" was inaccurate and was reworded.
- D-066 Identical duplicate Content-Length headers (e.g. two "Content-Length: 5") answer 422, not 400:
  uvicorn's h11 layer merges them before the guard sees one header, so the guard's repeated-Content-Length
  400 applies only to values it still sees separately. Accepted; no code change.
- D-067 Accepted limitations recorded as ISS-018: slow-reader (no write timeout) and a residual 503 window of
  up to about 10 s under repeated stalled loopback connections.
- D-068 (T08a) Static files are served by an explicit allowlist (web.STATIC_ASSETS, relative path to
  Content-Type, read once at startup), not a directory mapping; anything else, including traversal, is 404.
  /favicon.ico returns the same SVG (it was a 404 before). Assets ship as package-data `static/**/*`.
- D-069 (T08a) Final CSP: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self';
  connect-src 'self'; font-src 'none'; worker-src 'none'; manifest-src 'none'; object-src 'none';
  base-uri 'none'; form-action 'none'; frame-ancestors 'none'; require-trusted-types-for 'script'.
  Tightened from T07 (data: images dropped, form-action 'self' -> 'none'). The UI creates no script sink.
- D-070 (T08a) Cross-Origin-Opener-Policy: same-origin added to every response (with the existing CORP).
- D-071 (T08a) Witness semantics correction: report.py forbids an incomplete direction carrying a witness,
  so there is no "incomplete witness" state. The UI distinguishes: proved witness, proved none (complete and
  null), Unknown (incomplete and null), and a proved witness inside an INCONCLUSIVE result. validateReport in
  the UI enforces the same contract. A real-engine INCONCLUSIVE with a witness could not be reproduced; that
  shape is tested synthetically only.
- D-072 (T08a) Stale-result design: after the patterns are edited, the displayed result is labelled
  "Previous result" and the old pattern text is shown as "Previously:"; it is not presented as the verdict for
  the current text, and exports describe the result they actually contain (fix for review finding F1).
- D-073 (T08a) Clipboard copy is explicit about format: escaped (visible-escape) text versus raw text, so a
  witness with control or non-printing characters is not copied ambiguously (review finding F2).
- D-074 (T08a) Playwright is a dev-only dependency (playwright==1.65.2, greenlet==3.5.6 in the lock; pyproject
  dev extra playwright>=1.40) used by tests/browser. Fixtures are module-scoped because session-scoped
  Playwright leaked an asyncio loop into the full suite.
- D-075 (T08a) UI logic is also tested with node (tests/ui/*.test.mjs, 27 tests) through the pytest wrapper
  tests/integration/test_ui_logic.py; a regression test (test_css_classes.py) guards the CSS defect found by eye.
- D-076 (M1/T08a) docs/mockups is a design reference only, not the shipped UI and not evidence of behaviour.
- D-077 (T08b) The Trace tab calls POST /api/trace sequentially (old pattern, then new pattern) with one exact
  input; "Trace this" on a witness sets that witness as the exact input. A stale exact value is cleared when the
  user types. A 422 with an old/new-side diagnostic is shown as an error. No new endpoint.
- D-078 (T08b) The trace endpoint traces the MINIMIZED DFA, so trace state ids match graphs.<side>.minimized,
  not graphs.<side>.dfa. T08c must link trace state ids to the minimized graph.
- D-079 (T08b) Honest trace display: an INCONCLUSIVE comparison shows "Could not trace", never "Rejected";
  non-ASCII input gets an ASCII message and the text is kept; control characters are shown escaped (\x0a);
  dead states are labelled; long traces are windowed (200 rows) with a Show all toggle.
- D-080 (T08b) UI robustness: identical toasts refresh the timer instead of stacking; state ids above
  MAX_STATE_ID (1000000) are rejected by the UI guard; the busy flag is cleared in try/finally.
- D-081 (T08b) AUDIT-9: the wall-clock test tests/qa/test_t04_acceptance.py (2000-state DFA under 1 s) flaked
  once under load; not changed in T08b; to be made robust in T09.
- D-082 (T08c) Automata tab renders from the existing compare report only (no new endpoint). SVG is built with
  createElementNS and textContent only; a real transition table is the accessible alternative (default below
  720 px). Default view Minimized DFA, Old side. Layout is simple BFS layers; parallel edges are merged with
  an " | " joiner; labels are escaped and capped (200 graph, 300 tooltip, 20 per arrow in the table).
- D-083 (T08c) The UI mirrors the diagram limits (150 states, 1000 edges), pinned by
  test_ui_graph_limits_and_label_rules_match_the_server; over the limit the UI shows an "invalid" message.
- D-084 (T08c) D-078 implemented: "Show in Automata" on a trace row opens the Minimized stage of that side and
  marks the state, never on the plain DFA (test with (a|b)c: 5 DFA vs 4 minimized states).
- D-085 (T08c) Honest handling of missing data: INCONCLUSIVE keeps the tab enabled with "Not built" per missing
  stage; omitted stages show "Omitted: <reason>" with the table toggle disabled, because the server sends
  empty states/edges for them. A table fallback would need an API/engine change and user approval (ISS-019).
- D-086 (T08d) The input underline uses the --edge token (3:1 non-text contrast) instead of the decorative
  --rule token (about 1.4:1); forced-colors rules keep state readable without fill colour (selected tab
  underlined, spinner on system colours). tokens.css unchanged because no token failed. The contrast test
  models the CSS in Python and does not measure every pixel. The text-spacing test uses bypass_csp only in its
  own browser context; the production CSP is unchanged.
- D-087 (T08e) Dialog close restores focus to the opener only when focus is on body, documentElement or inside
  the closed dialog. The close event is queued, so an unconditional opener.focus() could take focus from a field
  the user had already reached (defect D-T08e-1). No independent reviewer pass on this fix; the regression
  test fails on the old handler and passes on the new one (MAIN verified).
## T09 decisions (local parts; recorded by the documentation engineer from MAIN's report, 2026-11-15)
- D-088 (T09) CI installs `pip install -e ".[dev]"` without requirements-dev.lock, so it resolves the newest
  compatible versions; the lock was frozen on Windows/Python 3.15 and may not install on 3.12 or Linux
  (ISS-002). The cost is that CI is not reproducible against the lock; add `-c requirements-dev.lock` for a
  pinned run. CI has not run, so neither choice is verified.
- D-089 (T09) The NFR-008 benchmark step in CI is non-gating (continue-on-error) because NFR-008 is a proposed
  target to be judged on a documented machine, and hosted runners are not that machine. The benchmark's own
  pass rule is the p95 of all samples against 2 s.
- D-090 (T09) Performance tests use Budget(clock=lambda: 0.0). Budget() has a real 2 s deadline (not raisable
  above 2.0, D-030), which fails these tests under CPU load for reasons unrelated to what they check. A
  constant clock is a legitimate clock (D-032). Wall-clock guards are 10-20 s, best of 3, and state-count and equivalence assertions are unchanged.
## Public demo hosting (2026-12-01, user-requested scope change, APPROVAL.md)
- D-091 `serve --public`: binds 0.0.0.0; port from --port, else PORT, else 8765; allowed hosts from
  REGEX_CHANGE_PUBLIC_HOSTS (comma list) else RENDER_EXTERNAL_HOSTNAME; none => usage error (exit 2).
  Host names are validated (lower-case DNS names, no port/scheme/wildcard). The guard additionally accepts
  exactly those Host values and Origin https://<name>; every other check (body cap, Content-Type,
  Sec-Fetch-Site, worker slot and timeout, CSP) is unchanged. proxy_headers stay off. Without --public the
  server is byte-for-byte the old loopback server. Hosting target Render (render.yaml, free plan, Python
  3.12.8); Vercel rejected because the spawn-per-request worker needs an always-running server.
