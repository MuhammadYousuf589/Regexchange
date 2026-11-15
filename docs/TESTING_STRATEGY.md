# Verification strategy
Application tests exist and run locally (see docs/PROJECT_STATUS.md and docs/evidence/ for actual counts); environment verification is not application verification. CI has never run.
Hand-checked fixtures: acceptance-cases.json. Compare CLI/HTTP and all core representations.
Independent oracle: generate small ASTs over {a,b}, enumerate strings length 0..5; compare
NFA, DFA, minimized DFA and translated common subset using Python re.fullmatch with ASCII.
Run oracle in time-limited subprocess with tiny pattern/input bounds; never arbitrary input.
Finite enumeration checks implementation, not universal equivalence.
For shortest witnesses test both acceptance asymmetry and absence of shorter examples on
tiny finite domains. Include epsilon, sink completion, overlapping classes and minimization.
Metamorphic tests: r|r=r, r versus (r), r{2}=rr, complement directional relation symmetry.

Suite IDs:
LANG-01 tokens/classes/escapes/errors; LANG-02 spans/depth/repeats/non-ASCII.
AUTO-01 epsilon closure/Thompson; AUTO-02 determinization/sink/acceptance;
AUTO-03 reduction and preservation; CMP-01 witnesses/shortestness/tie order;
CMP-02 equivalence/inclusion/unknown; TRACE-01 prefix sequences/empty input.
EXPORT-01 round trip/schema/overwrite; CLI-01 subprocess codes;
API-01 HTTP parity/sanitized errors; UI-01 graph/table bounds; UI-02 keyboard workflow.
LIMIT-01 each expansion budget, parent timeout, worker cleanup, busy concurrency, pre-parse
body limit, origin/host, no definitive verdict on incomplete traversal.
Security: HTML/script-looking input stays text; no shell/execution; import files bounded.
Real browser journey: compare -> trace -> export -> recheck. If unavailable mark NOT_RUN,
never pretend HTTP tests equal browser verification.

After T01: python scripts/verify.py --application
Runs ruff check, ruff format --check, mypy src, pytest, build and pip check.
Security audit: python -m pip_audit when installed and network permitted; network failure
means audit unverified, not clean. CI Windows/Linux; wheel install in clean venv and smoke.
Collect branch coverage and inspect missing critical paths; no fabricated coverage target.
Evidence: command, environment, exit code, summary, task/requirement IDs, report paths.
Release requires actual Windows/Linux and browser evidence plus no unresolved high/critical
findings. Performance target benchmarked on documented hardware/corpus, never assumed.
