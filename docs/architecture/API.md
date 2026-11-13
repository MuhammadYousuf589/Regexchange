# Interface contracts v1 — PROPOSED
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
GET /api/dialect: dialect and limits; GET /: local UI
HTTP 200 complete/inconclusive, 422 invalid syntax/unsupported/request, 413 body cap,
429 busy, 500 sanitized unexpected error. Reject extra fields. Inconclusive export returns
a report, not falsely labeled cases; client checks status before download.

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
