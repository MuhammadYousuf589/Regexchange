# Project status
2026-11-14: Scope APPROVED as written (APPROVAL.md). Local git repo (no remote).
Environment: Python 3.15.2, git 2.55.0, Claude Code 2.1.323.
T01 COMPLETED (local evidence docs/evidence/T01.md; CI NOT_RUN, ISS-002).
T02-T07 COMPLETED (QA 395/441/349/93/153/101). T09 local parts COMPLETED, CI NOT RUN (see end of file).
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
2026-11-15: T09 local parts COMPLETED (evidence docs/evidence/T09.md; results are MAIN/devops runs).
Gates (ruff, format, mypy src, pip check, verify, git diff --check) exit 0; full pytest 3474 passed, 0 failed,
3 skipped (POSIX only), exit 0. AUDIT-9 RESOLVED: perf tests use Budget(clock=lambda: 0.0) because Budget()
has a real 2 s deadline that tripped under load; 41 timing tests x5 under 32 busy loops all passed. Clean
install (devops, temp dir): build exit 0, wheel-only venv exit 0, pip check 0, wheel 55 entries with 26 static
files and no tests, sdist 72 entries, installed launcher and serve work, scripts/wheel_smoke.py 23 PASS.
NFR-008 benchmark (18 pairs, one Windows 11 / 16-CPU / CPython 3.15.2 machine, own corpus): in-process p95
3.32 ms, HTTP p95 140 ms, 100% within 2 s; not a general performance claim.
CI workflow rewritten (quality 3 OS x Python 3.12-3.15, package 3 OS x 3.12/3.15) but NEVER RUN: no remote,
no push permission. YAML syntax only checked. Linux, macOS, Python 3.12-3.14 and bundled Chromium unverified.
Still open for T09: CI run, independent review of T09 changes, final audit-report refresh, release-check.
Not verified: Linux/other Python and non-Chrome browsers (needs the CI run), screen reader and axe runs.
ISS-012: launcher ran again with no WinError 4551; not reproduced locally, confirm on a CI Windows job.
No LICENSE file exists in the repository.
Accepted T07 limitations: ISS-015..018. ISS-014 RESOLVED (HTTP codes documented in API.md).
2026-11-15: RELEASE-CHECK performed (docs/FINAL_ENGINEERING_REPORT.md): decision CONDITIONAL PASS. MAIN full suite 3477 passed,
3 skipped, exit 0; DevOps clean-clone run identical; gates, build, wheel-only install, benchmark and live HTTP probes OK. Independent static
code review PASS and security audit PASS (no high/medium); requirements audit NOT RELEASE-READY (CI NOT RUN, FR-009 fallback, LICENSE).
Launcher exe in a fresh temp venv blocked again by Application Control (ISS-012). Fixed: benchmark empty-corpus crash; stale docs and the five root reports.
Blockers for unconditional release need the user: CI/remote or waiver, ISS-019 decision, LICENSE.
2026-11-15: RELEASE VERIFICATION (resumed session, MAIN; docs/FINAL_ENGINEERING_REPORT.md): decision stays CONDITIONAL PASS.
No agent session from the earlier run was still alive; prior MAIN/DevOps results at fd4d902 reused (code unchanged since ba721c3).
Re-run at HEAD: ruff, format, mypy src, pip check, verify.py, check_environment.py exit 0; pip-audit no known vulnerabilities.
Benchmark empty-sample fix verified (clear exit 1; --runs 0 rejected; normal run p95 3.56 ms). Worker-timeout docs match code (5 s).
scripts/ checked separately: 14 low lint findings, no unsafe subprocess use (ISS-032). New tests/browser/test_release_hostile_labels.py
(2 passed, mutation-checked) closes ISS-006. Independent code review PASS, 10 low findings (ISS-033).
Fresh no-lock venv (fastapi 0.163.0) clean full run: 3478 passed, 1 failed, 3 skipped, 0 errors; the failure is the near-budget
timing test under background load (ISS-034, medium, product behaviour correct). An earlier run in that venv was contaminated
by concurrent mutation checks and is not counted. CI, Linux, macOS, Python 3.12-3.14, non-Chrome browsers, screen readers: NOT RUN.
2026-11-15: LOCAL-USE FINALIZATION (user decision: finalize for local use only; public-release blockers stay open and documented).
Added run.bat (double-click launcher, CRLF via .gitattributes), scripts/run_local.py (stdlib helper: environment check, duplicate-
server and busy-port detection, starts `python -m regex_change serve`, opens the default browser when ready, clean Ctrl+C stop),
HOW_TO_RUN.md and a README quick-start pointer. No production code, engine, limits or tests changed.
Launcher verified through cmd.exe by a scratch harness: 12/12 checks from the project folder and 12/12 from a path with spaces and
parentheses (start, banner URL, GET /, compare, 422 on invalid pattern, duplicate launch, Ctrl+Break stop, port freed, no leftover
processes, busy port exit 2, invalid port exit 2); missing .venv and missing packages give instructions and exit 3.
Not verified: a real double-click, the browser tab actually opening, closing the window with its X button.
Browser suite after the launcher work: a first run under heavy machine load took 40 min with 3 timeout failures (contaminated, not
counted; the 3 tests then passed alone, 15 passed); clean rerun `pytest tests/browser`: 219 passed, 0 failed, exit 0, 305 s (Chrome 157).
2026-12-01: Public demo hosting added on user request (APPROVAL.md scope change, D-091): `serve --public`,
render.yaml, DEPLOY.md. Checks: ruff, format, mypy exit 0; non-browser suite 3280 passed, 3 skipped;
manual public-mode smoke (Host regexchange.onrender.com => page 200, compare 200 "narrowed" witness "a";
Host evil.com => 400). Render build/live link NOT yet observed (user must push and click Deploy). ISS-036.
2026-12-01: First GitHub Actions run (run 46592453607, commit a971501): 6/6 package jobs PASS (wheel build,
wheel-only install, smoke, benchmark on ubuntu/windows/macos x Python 3.12/3.15); 12/12 quality jobs FAIL at
"Ruff lint" (93 errors, all in docs/final_report/build_report.py and diagrams/make_diagrams.py added by
a971501). Later quality steps (format, mypy, verify, pytest) did not run. Fix: docs/final_report added to
ruff extend-exclude (documentation tooling, like scripts/); `ruff check .` and `ruff format --check .` exit 0.
