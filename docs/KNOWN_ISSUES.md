# Known issues
- Scope approved 2026-11-14; no application implementation yet.
- ISS-001 BLOCKER (env): Python 3.12+ missing on dev machine; check scripts exit 49. Owner: user. Remedy: install Python, rerun checks. Status: RESOLVED 2026-11-14 (Python 3.15.2 installed; both checks exit 0).
- Actual Claude invocation, Windows execution and account availability untested here.
- Course acceptance of compiler front-end category not established.
- DFA explosion can produce inconclusive; no hidden approximation allowed.
- Existing regex comparison tools overlap; no unique invention or market demand established.
- Performance targets and budget suitability unmeasured.
Track issue ID, severity, evidence, affected requirements, owner, remedy, status and retest.
- ISS-002 (medium, NFR-004): CI workflow never executed (no remote; push not permitted). Linux, Windows runner and Python 3.12 unverified; lock frozen on Win/3.15 may not install on 3.12/Linux. Owner: user to authorize CI. Status: OPEN.
- ISS-003 (low): forbidden-import scanner catches literal module names only; computed dynamic imports need human review each task. Status: ACCEPTED.
- ISS-004 (low): traceability gaps from preflight (NFR rows lack task/acceptance detail; SRS/spec headers still say PROPOSED; most acceptance IDs lack fixtures). Owner: documentation-engineer/QA per task. Status: OPEN.
- ISS-005 (T03 handoff, medium): valid nested repeats like ((a{100}){100}){100} fit in 256 chars; T03 must enforce NFA budget during expansion and return INCONCLUSIVE, with an acceptance test. Status: RESOLVED 2026-11-14 (nfa_states trips in ~5ms; tests in tests/unit/test_budget.py).
- ISS-006 (T08 handoff): diagnostic messages may contain printable < > & '; UI must use textContent only; add XSS rendering test. Status: OPEN (T08).
- ISS-007 (medium, NFR-002/NFR-005): no memory budget; DFA.subsets can theoretically hold 2000 subsets x 5000 states (hundreds of MB) within approved budgets. Measured peak 23.4 MB on adversarial pattern (.*){60}[ab]*a[ab]{10}. Not adding an unapproved budget; mitigated for HTTP by T07 worker process isolation/timeout. CLI relies on deadline. Status: ACCEPTED (revisit at T07/T09).
- ISS-008 (T07 handoff): ComparisonReport.diagnostics is always [] (D-043); T07 must build its own HTTP 422 body from InvalidPatternsError.diagnostics (with sides). Status: OPEN (T07).
- ISS-009 (T08 handoff): graph labels and witnesses may contain printable < > & " '; render via textContent only (extends ISS-006). Long witnesses (>4096, D-045) cannot be traced directly. Status: OPEN (T08).
- ISS-010 (docs): LANGUAGE_SPEC "Exhaust reachable product" should note D-041 pruning (skips only pairs that cannot yield an unresolved witness; equivalent in substance). Owner: documentation-engineer. Status: OPEN.
- ISS-011 (docs, low): API.md does not define the `limits` key set or `graphs` shape when a stage did not run; current behaviour documented in D-044 and tests. Owner: documentation-engineer. Status: OPEN.
- ISS-012 (env, medium, NFR-004/CLI-01): Windows Application Control on this machine blocks the newly generated .venv\Scripts\regex-change.exe launcher (WinError 4551). Not worked around. CLI verified via `python -m regex_change`; console-script smoke test skips only on WinError 4551. Needs a run on CI or a machine without the policy (or user policy decision). Status: OPEN.
- ISS-013 (docs, low): API.md should state compare --output on INCONCLUSIVE writes the report (exit 3) whereas export writes nothing, and that existing output without --force exits 2; long witnesses (>4096, reachable with ~20-char patterns) print in full in text output. Owner: documentation-engineer (T09). Status: OPEN.
- ISS-014 (contract/docs, medium): T07 adds HTTP 400 (bad Host/Content-Length), 403 (bad Origin / Sec-Fetch-Site), 408 (body read timeout, implemented, D-056), 415 (non-JSON POST) and a non-422 error body {status, message}; API.md lists only 200/413/422/429/500. Recorded as gap-filling interpretation D-053/D-056 (identical duplicate Content-Length gives 422, D-066). Also 404/405/503 documented. Confirmed by the user 2026-11-14 (after verification) and written into docs/architecture/API.md (D-056, D-066). Status: RESOLVED.
- ISS-015 (T07, low, NFR-005, ACCEPTED limitation): any local client can hold the single worker slot (a
  request running up to 5 s) and thereby make other analyses answer 429; loopback exposes no authentication.
- ISS-016 (T07, low, NFR-002/NFR-005, ACCEPTED limitation): the worker child has no hard memory or CPU
  rlimit; only the 5 s wall-clock kill and the analysis budgets bound it (see ISS-007).
- ISS-017 (T07, low, ACCEPTED limitation): `localhost` may resolve to ::1 on some machines while the server
  binds 127.0.0.1 only (IPv6 is not served and `[::1]` Host values are refused); use http://127.0.0.1:PORT/.
- ISS-018 (T07, low, NFR-005, ACCEPTED limitation): a client that never reads a large response can hold one of the 16 connection slots because there is no write timeout. Measured largest compare response on allowed inputs: 72,918 bytes of JSON for `[a-z0-9]{0,60}q` vs `[a-z0-9]{0,59}r` (an observed maximum from a small candidate search, not a proof; bounded by the diagram caps of 150 states / 1000 edges); largest export bundle seen 3,642 bytes. Such a response fits in typical socket buffers, so holding a slot needs many connections. Also accepted: under repeated stalled connections on loopback a residual 503 window of up to about 10 s (HEADER_TIMEOUT_SECONDS) exists before stalled slots are reclaimed (D-057, D-067).
