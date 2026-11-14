# Project status
2026-11-14: Scope APPROVED as written (APPROVAL.md). Local git repo (no remote).
Environment: Python 3.15.2, git 2.55.0, Claude Code 2.1.323.
T01 COMPLETED (local evidence docs/evidence/T01.md; CI NOT_RUN, ISS-002).
T02-T07 COMPLETED (QA 395/441/349/93/153/101). T09 NOT_STARTED.
T07 (loopback HTTP API, worker, serve): evidence docs/evidence/T07.md.
T08 COMPLETED with limits (see T08e entry below; history follows). T08a (UI foundation) COMPLETED: evidence docs/evidence/T08a.md. Full suite
(default order, includes browser): 3305 passed, 3 skipped (2 POSIX FIFO, 1 POSIX permission bits), 443 s.
Browser suite 71 tests (Chrome 157, Playwright 1.65.2) and 27 node UI-logic tests pass.
2026-11-15: T08b (Trace tab) COMPLETED: evidence docs/evidence/T08b.md. Full suite (includes browser):
3362 passed, 0 failed, 3 skipped, exit 0; ruff, format, mypy, pip check, verify all exit 0; real-Chrome
trace journey 15/15 checks (Windows, Chrome 157 only). Trace state ids refer to the minimized DFA (D-078).
2026-11-15: T08c (Automata tab) COMPLETED: evidence docs/evidence/T08c.md. Full suite (includes browser):
3391 passed, 0 failed, 3 skipped (POSIX only), exit 0; ruff, format, mypy, pip check, verify, git diff --check
all exit 0; real Chrome 157 screenshots (light/dark/320 px). Trace state links to the minimized graph (D-078).
Limits: Windows+Chrome only; omitted stages have no table fallback (ISS-019, needs user approval for an
API/engine change); dense graphs can overlap edge labels; contrast of graph colours was audited later in T08d (see below).
2026-11-15: T08d (accessibility/responsive polish) COMPLETED for measured items: evidence docs/evidence/T08d.md.
Full suite (includes browser): 3454 passed, 0 failed, 3 skipped (POSIX only), exit 0; ruff, format, mypy,
pip check, verify, git diff --check all exit 0. Production changes: input underline uses --edge, forced-colors
rules added, index.html id typo fixed. Measured in Chrome 157/Windows: 49 contrast pairs pass, no horizontal
scroll at 320 px, targets >= 24 px, keyboard walk, reduced motion, forced-colors emulation, text spacing.
Not measured: screen reader, axe/Lighthouse, other browsers, real High Contrast/zoom/touch, print stylesheet
(none exists), dialog focus-ring contrast. No independent reviewer pass on the T08d tests (MAIN only).
2026-11-15: T08e (browser journeys, privacy and static safety) COMPLETED: evidence docs/evidence/T08e.md.
tests/browser/test_t08e_journeys.py, 20 tests in real Chrome 157/Windows. Full suite (includes browser):
3474 passed, 0 failed, 3 skipped (POSIX only), exit 0; ruff, format, mypy src, pip check, verify, git diff
--check all exit 0. Defect D-T08e-1 found by QA and fixed: the dialog close handler could steal focus from a
field the user was already typing in (dialogs.js now restores focus only when it was left unclaimed).
T08 umbrella (T08a-T08e) COMPLETED with limits: Chrome/Windows only at 1280x900 headless, no screen reader, no
axe, UI vs CLI equivalence checked only for the journey pairs, no independent reviewer pass on the T08d/T08e
tests or the dialogs.js fix (QA wrote, MAIN verified). Observation: 16-connection server cap (ISS-023).
Open: T09 (next). AUDIT-9: one wall-clock test (tests/qa/test_t04_acceptance.py, 2000-state DFA under 1 s) flaked once
under load; fix in T09.
Not verified: Linux/other Python and non-Chrome browsers (T09 CI), screen reader and axe runs, clean wheel
install of the UI. The console launcher regex-change.exe ran on this machine (ISS-012 not reproduced); open
until CI/clean install.
Accepted T07 limitations: ISS-015..018. ISS-014 RESOLVED (HTTP codes documented in API.md).
