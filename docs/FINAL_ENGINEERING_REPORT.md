# Final engineering report and release-readiness decision

Date 2026-11-15. Commit under review `c8b85b2` plus the release-check edits. Local only; nothing
was pushed, deployed or published. One Windows 11 machine, CPython 3.15.2, Chrome 157.

## Decision: CONDITIONAL PASS
The software is complete and verified locally against the approved scope. It is **not** unconditionally
releasable, because the portability requirement (NFR-004) cannot be satisfied without CI, which has
never run.

## Evidence for PASS
- Full suite: 3477 passed, 3 skipped (POSIX-only), exit 0, run by MAIN on the working tree and by DevOps
  on a clean clone. ruff, format, mypy, pip check, verify.py all exit 0.
- Wheel and sdist build; wheel-only venv install; installed-package smoke (via `python -m`), benchmark
  (all 90 samples per mode COMPLETE within 2 s, one machine).
- Live HTTP probes: Host/Origin/Sec-Fetch-Site/Content-Type/size/traversal/timeout behaviour as designed.
- Independent static reviews of frozen HEAD: code review PASS, security audit PASS (no high/medium).
- Requirements audit: every FR/NFR mapped to evidence; gaps listed below.

## Blocking conditions (user decisions)
1. NFR-004: run CI (needs a remote and permission to push) or waive.
2. FR-009: omitted graph stages lack a table fallback (ISS-019); approve the change or waive.
3. LICENSE (ISS-030).
4. ISS-012 launcher block, to be confirmed on a Windows CI job.

## Non-blocking
Accessibility measured in Chrome only (NFR-006 partial); no memory cap on worker; two missing UI tests;
unpinned dependency floors and mutable Action tags; low code-review notes. Full list in
KNOWN_ISSUES_AND_REMAINING_WORK.md and docs/KNOWN_ISSUES.md.

## Not claimed
CI, Linux, macOS, Python 3.12-3.14, Firefox, Safari, screen-reader and axe testing were NOT performed.
No PCRE compatibility, originality, formal verification or business-demand claim is made.
