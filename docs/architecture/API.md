# Interface contracts v1
Status: the CLI (T06) and the loopback HTTP API (T07) are IMPLEMENTED and verified locally on Windows
(docs/evidence/T06.md, docs/evidence/T07.md). The browser UI foundation (T08a: compare flow, verdict band,
Differences and Metrics tabs, report/cases downloads, dialect sheet, error states) is IMPLEMENTED and
verified locally (docs/evidence/T08a.md). The Trace tab (T08b: POST /api/trace from the UI) is IMPLEMENTED
and verified locally (docs/evidence/T08b.md). The Automata tab (T08c: NFA/DFA/minimized SVG graphs and a
transition table) is IMPLEMENTED and verified locally (docs/evidence/T08c.md). The accessibility/responsive
polish (T08d: CSS and markup only, no API change) is verified locally in Chrome on Windows
(docs/evidence/T08d.md). Linux/CI runs are NOT_RUN.
CLI:
regex-change compare --old PATTERN --new PATTERN [--json] [--output FILE] [--force]
regex-change trace --pattern PATTERN --input TEXT [--json]
regex-change export --old PATTERN --new PATTERN --output FILE [--force]
regex-change check-cases FILE
regex-change serve [--port PORT] (host fixed 127.0.0.1)
Compare exit 0 equivalent, 1 change, 2 invalid, 3 inconclusive, 4 internal failure.
Other commands: 0 success, 1 check-cases assertion mismatch only, 2 invalid, 3 limit, 4 internal.
No output overwrite absent --force. Document PowerShell and CMD argument quoting.

POST /api/compare {old:string,new:string}: ComparisonReport
POST /api/trace {pattern:string,input:string}: status, state sequence, accepted or inconclusive
POST /api/export {old:string,new:string}: case JSON attachment only if completed
GET /api/dialect: dialect and limits; GET /: local UI page (T08a); GET /static/<allowlisted file>;
GET /favicon.ico (see "Web UI and static assets" below)
Extra or missing fields are rejected (422). Inconclusive export returns a report with status
INCONCLUSIVE (HTTP 200, no attachment header), not falsely labeled cases; the client checks status
(or the Content-Disposition header) before saving.

## HTTP behavior (IMPLEMENTED in T07; src/regex_change/web.py, worker.py)
Status of the extra codes: the original contract listed only 200/413/422/429/500. The codes 400, 403,
404, 405, 408, 415 and 503 were added by the developer (D-053, D-056, D-066) and, after the user asked
for verification of their correctness, actual behavior and tests, were approved by the user on
2026-11-14 for documentation here (user: "Document the additional HTTP status codes in API.md, but
first verify their correctness, actual behavior, and corresponding tests"). Behavior is evidenced in
docs/evidence/T07.md. Server: 127.0.0.1 only (no host option), default port 8765, `regex-change serve
[--port PORT]`.

Response bodies are the canonical JSON the CLI prints (sorted keys, compact, ASCII); POST /api/compare
equals `compare --json` without the final newline. Export success is the `dump_bundle` text with
`Content-Disposition: attachment; filename="regex-change-cases.json"`.

| Code | When |
|---|---|
| 200 | COMPLETE or INCONCLUSIVE result. A worker timeout (5 s wall clock) is INCONCLUSIVE with reason "worker timeout", never a verdict. Invalid-pattern results are 422, not 200. |
| 400 | Host header missing, repeated, or not exactly `127.0.0.1:PORT` / `localhost:PORT` (host case-insensitive; bare host accepted only when PORT is 80; trailing dot, `[::1]`, other names refused). Malformed Content-Length, or Content-Length headers the server still sees as separate values that differ, on any method including GET. |
| 403 | POST with an Origin present that is not `http://127.0.0.1:PORT` or `http://localhost:PORT` (includes `null`, https, other host/port, trailing dot or slash, repeated Origin). POST whose Sec-Fetch-Site is present and not `same-origin` or `none`. POST without Origin is allowed (non-browser clients). GET is checked for neither Origin nor Sec-Fetch-Site. |
| 404 / 405 | Unknown path / wrong method. Sanitized, error body shape below. |
| 408 | Request body not complete within 10 s after the headers. |
| 413 | Body above 32 KiB (exactly 32 KiB is allowed). Checked before JSON parsing: a declared Content-Length above the cap is rejected without reading the body; chunked or undeclared bodies are counted and rejected once the cap is passed. |
| 415 | POST whose Content-Type is not `application/json` (a charset parameter must be utf-8). |
| 422 | Invalid or unsupported pattern syntax, invalid trace input, or invalid request body (see below). Also identical duplicate Content-Length headers (e.g. two `Content-Length: 5`): the server merges them before the guard, so the request proceeds and is judged by its body (D-066). Differing duplicates are 400. |
| 429 | Another analysis is running (one worker slot, nothing queued). Sends `Retry-After: 1`. |
| 500 | Unexpected failure, worker crash or exception. Body `{"status":"ERROR","message":"internal error"}`; no stack trace; one fixed stderr line naming only the exception class. |
| 503 | Plain text from uvicorn when more than 16 connections are open at once. |

Error bodies. Every non-422 error body is `{"status":"ERROR","message":<fixed text>}`; messages never
echo request content. 422 uses the INVALID envelope
`{schema_version, dialect, status:"INVALID", diagnostics:[{code,message,side,start,end}]}`. Pattern
problems carry side `old`/`new` (`pattern`/`input` for trace). Request-shape problems (bad JSON, wrong
types, missing/unknown/duplicate keys, BOM or non-UTF-8 body, NaN/Infinity, over-long numbers, too-deep
nesting, lone surrogates) use code `invalid_request`, side null, span 0-0 and fixed messages.
The body must be strict UTF-8 without BOM, one JSON object with exactly the endpoint's keys, each a
JSON string.

Connection: close is sent on 400, 403, 408, 413 and 415 rejections, because the body is not consumed
and no later request may ride on a half-read connection.

Timeouts and caps: worker 5 s wall clock (child terminated, then killed; fresh spawn process per
request); body 10 s; request-head (header) 10 s from connect, or from the first byte of the next
request on an idle keep-alive connection (slow-drip sends do not reset it; the stalled connection is
closed); at most 16 concurrent connections; one analysis at a time; body cap 32 KiB.

Response headers on every response (final set after T08a, D-069/D-070): Content-Security-Policy
(`default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self';
font-src 'none'; worker-src 'none'; manifest-src 'none'; object-src 'none'; base-uri 'none';
form-action 'none'; frame-ancestors 'none'; require-trusted-types-for 'script'`; the T07 text allowed
`data:` images and `form-action 'self'`, both removed), X-Content-Type-Options: nosniff,
Referrer-Policy: no-referrer, X-Frame-Options: DENY, Cache-Control: no-store,
Cross-Origin-Resource-Policy: same-origin, Cross-Origin-Opener-Policy: same-origin. No CORS headers are
ever sent. OpenAPI/docs pages are disabled; access log and proxy headers are off; nothing is stored.

## Web UI and static assets (IMPLEMENTED in T08a; src/regex_change/web.py, src/regex_change/static/)
- GET / returns static/index.html. GET /static/<path> serves only the files listed in
  `web.STATIC_ASSETS` (an explicit allowlist of relative path to Content-Type: `img/favicon.svg`,
  `css/tokens.css`, `css/app.css` and the `js/*.js` and `js/view/*.js` modules of the UI). It is not a
  directory mapping: any other path, including traversal attempts, answers the normal sanitized 404.
  Files are read once at startup from the installed package (pyproject package-data `static/**/*`).
- GET /favicon.ico returns the same SVG icon (browsers request it regardless of the page's link tag;
  before T08a it was a 404).
- All the headers above (including the CSP) apply to static responses too. The UI loads no external
  URL, uses no inline script or style, and the CSP requires Trusted Types, which the UI does not need
  because it creates no script sink (text is set only through textContent).
- The UI calls only the existing POST /api/compare, POST /api/export, POST /api/trace and GET /api/dialect.
  It adds no endpoint and no persistence. The Trace tab (T08b) sends POST /api/trace sequentially, first for
  the old pattern and then for the new pattern, with the same exact input; a 422 carrying an old-side or
  new-side diagnostic is shown as an error.
- State id mapping (D-078): the trace endpoint traces the MINIMIZED DFA. State ids in a trace response
  therefore match `graphs.<side>.minimized` in the compare report, NOT `graphs.<side>.dfa`. The Automata tab
  (T08c) links them: "Show in Automata" on a trace row opens the Minimized stage of that side and marks the
  state (never on the plain DFA).
- Automata tab (T08c) reads only `graphs.<side>.nfa|dfa|minimized` from the compare report; no new endpoint.
  The UI mirrors the diagram limits (150 states, 1000 edges); a larger graph gives an "invalid" message.
  A missing stage (INCONCLUSIVE) shows "Not built"; an omitted stage shows "Omitted: <reason>". The server
  sends empty states and edges for an omitted stage, so the UI has no transition-table fallback for it
  (ISS-019; filling it would need an API or engine change). Parallel edges are merged in the drawing with an
  " | " joiner; the transition table lists labels (at most 20 per arrow).
- Witness display states derived from the report (see D-071): proved witness, proved none (direction
  complete with null witness), Unknown (direction incomplete with null witness), and a proved witness
  shown inside an INCONCLUSIVE result. The report layer rejects an incomplete direction that carries a
  witness, so there is no "incomplete witness" state.

GET /api/dialect returns `{schema_version:"1.0", dialect:"ascii-fullmatch-v1", limits:{...}}`. The
limits keys are: pattern_length, group_depth, repeat_bound, nfa_states, dfa_states, product_pairs,
deadline_seconds, diagram_states, diagram_edges, trace_length, plus http_body_bytes, worker_timeout_seconds,
concurrent_workers, case_count, case_input_length (values come from the code constants).

Known limitations (accepted, see KNOWN_ISSUES): ISS-015 any local client can hold the single worker slot
and cause 429 for others; ISS-016 no hard memory limit in the worker child; ISS-017 `localhost` may
resolve to ::1 while only 127.0.0.1 is served, so use http://127.0.0.1:PORT/; ISS-018 no write timeout
for slow readers and a residual 503 window of up to about 10 s under repeated stalled connections.

ComparisonReport:
schema_version "1.0", dialect "ascii-fullmatch-v1",
status COMPLETE|INCONCLUSIVE, relation equivalent|expanded|narrowed|changed|null,
equivalent boolean|null, old_subset_new boolean|null, new_subset_old boolean|null,
added {complete:boolean,witness:string|null}, removed {complete:boolean,witness:string|null},
metrics {per-side nfa_states,dfa_states,minimized_states; visited_pairs; partial:boolean},
diagnostics [{code,message,side,start,end}], bounded graphs {old,new}, limits, reason|null.
Spans zero-based [start,end), UI positions one-based. INCONCLUSIVE all top-level relationship
booleans null, verified partial witnesses allowed. Direction complete+null means proved empty.
Incomplete+null means unknown. Empty string "" must remain distinguishable in UI/JSON.
Canonical serialization excludes elapsed time from semantic determinism.

Case bundle:
schema_version "1.0", dialect, old, new,
cases [{input:string,old_accepts:boolean,new_accepts:boolean,origin:string}]
Include directional witnesses and up to 20 deterministic representative strings length <=3
from supported pattern character-set representatives; deduplicate. Label expectations as
generated from model, not independent proof of business intent. User reviews them.
check-cases parses JSON as data only; strict schema, version, ASCII, length/count budgets.
No executable export, dynamic imports, external files, network or shell commands.
