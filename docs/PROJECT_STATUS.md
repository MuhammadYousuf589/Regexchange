# Project status
2026-11-14: Scope APPROVED as written (APPROVAL.md). Local git repo (no remote).
Environment: Python 3.15.2, git 2.55.0, Claude Code 2.1.323.
T01 COMPLETED (local evidence docs/evidence/T01.md; CI NOT_RUN, ISS-002).
T02-T07 COMPLETED (QA 395/441/349/93/153/101). T09 NOT_STARTED.
T07 (loopback HTTP API, worker, serve): evidence docs/evidence/T07.md.
T08 IN_PROGRESS. T08a (UI foundation) COMPLETED: evidence docs/evidence/T08a.md. Full suite
(default order, includes browser): 3305 passed, 3 skipped (2 POSIX FIFO, 1 POSIX permission bits), 443 s.
Browser suite 71 tests (Chrome 157, Playwright 1.65.2) and 27 node UI-logic tests pass.
Open: T08b Trace tab, T08c Automata graphs + transition table (FR-009 NOT done), T08d accessibility and
responsive polish, T08e remaining browser journey/safety tests.
Not verified: Linux/other Python and non-Chrome browsers (T09 CI), screen reader and axe runs, clean wheel
install of the UI. The console launcher regex-change.exe ran on this machine (ISS-012 not reproduced); open
until CI/clean install.
Accepted T07 limitations: ISS-015..018. ISS-014 RESOLVED (HTTP codes documented in API.md).
