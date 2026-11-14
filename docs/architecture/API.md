# Interface contracts v1
Status: the CLI (T06) and the loopback HTTP API (T07) are IMPLEMENTED and verified locally on Windows
(docs/evidence/T06.md, docs/evidence/T07.md). The browser UI (T08) is NOT implemented; GET / currently
serves only a small static placeholder page. Linux/CI runs are NOT_RUN.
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
GET /api/dialect: dialect and limits; GET /: local UI (T08; placeholder page until then)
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

Response headers on every response: Content-Security-Policy (`default-src 'self'; script-src 'self';
style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none';
form-action 'self'`), X-Content-Type-Options: nosniff, Referrer-Policy: no-referrer, X-Frame-Options:
DENY, Cache-Control: no-store, Cross-Origin-Resource-Policy: same-origin. No CORS headers are ever sent.
OpenAPI/docs pages are disabled; access log and proxy headers are off; nothing is stored.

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
