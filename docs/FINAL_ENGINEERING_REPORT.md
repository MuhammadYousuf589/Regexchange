# Final engineering report and release-readiness decision

Date 2026-11-15. First release-check on `c8b85b2` plus edits (committed as `ba721c3`, `fd4d902`);
release verification resumed on `fd4d902` plus one new test file. Local only; nothing was pushed,
deployed or published. One Windows 11 machine, CPython 3.15.2, Chrome 157.

## Decision: CONDITIONAL PASS
The software is complete and verified locally against the approved scope. It is **not**
unconditionally releasable: the portability requirement (NFR-004) cannot be met without CI, which
has never run, and the fresh-dependency full run had one timing-test failure (ISS-034).

## Evidence
- Full suite, dev venv (MAIN working tree and DevOps clean clone, code identical to HEAD):
  3477 passed, 3 skipped (POSIX-only), 0 failed, exit 0.
- Full suite, fresh no-lock venv (fastapi 0.163.0), clean run: 3478 passed, 1 failed, 3 skipped,
  0 errors. The failure is ISS-034. A first run in that venv was contaminated by concurrent
  mutation checks and is not counted.
- New `tests/browser/test_release_hostile_labels.py`: 2 passed, and fails under two deliberate
  mutations. Closes ISS-006.
- ruff, format, mypy (src), pip check, verify.py all exit 0; pip-audit found no known vulnerabilities.
- Wheel and sdist build and wheel-only install (DevOps, first release-check; src unchanged since).
- Benchmark: all samples COMPLETE within 2 s on one machine; empty-sample crash fix verified.
- Live HTTP probes: Host/Origin/Sec-Fetch-Site/Content-Type/size/traversal/timeout behave as designed.
- Independent reviews: code review PASS and security audit PASS (frozen `c8b85b2`); second code
  review PASS (new test, dialog focus fix, T08d/T08e tests), 10 low findings (ISS-033).
- Requirements audit: every FR/NFR mapped; gaps listed below.

## Blocking conditions (user decisions)
1. NFR-004: run CI (needs a remote and permission to push) or waive it.
2. FR-009: omitted graph stages have no table fallback (ISS-019); approve the change or waive it.
3. LICENSE (ISS-030).
4. ISS-012: launcher blocked intermittently by Windows Application Control; confirm on CI.
5. ISS-034: near-budget timing test (real 2 s deadline, 1.2-1.7 s idle) fails under background
   load. Product behaviour is correct (INCONCLUSIVE). Choose: accept, weaken the test, or change the budget.

## Non-blocking
Accessibility measured in Chrome only (NFR-006 partial); no memory cap on the worker;
>4096-character witness trace unverified (ISS-009); scripts/ lint (ISS-032); review lows (ISS-033);
unpinned dependency floors and mutable Action tags. Full list in KNOWN_ISSUES_AND_REMAINING_WORK.md
and docs/KNOWN_ISSUES.md.

## Not claimed
CI, Linux, macOS, Python 3.12-3.14, Firefox, Safari, screen-reader and axe testing were NOT performed.
No PCRE compatibility, originality, formal verification or business-demand claim is made.
