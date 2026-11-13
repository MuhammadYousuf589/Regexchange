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
