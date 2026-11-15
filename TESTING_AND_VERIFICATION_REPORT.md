# Testing and Verification Report

Refreshed 2026-11-15 (release-check). Machine: Windows 11, CPython 3.15.2, Node 24.19.0, Chrome 157,
Playwright 1.65.2. Nothing below was run on Linux, macOS, Python 3.12-3.14, Firefox or Safari.

## 1. Commands actually run and results

| Check | Who | Result |
|---|---|---|
| `ruff check .` | MAIN, DevOps | exit 0 |
| `ruff format --check .` | MAIN, DevOps | exit 0 (60 files) |
| `mypy src` | MAIN, DevOps | exit 0 (23 files) |
| `pip check` (dev venv and fresh wheel venv) | DevOps | exit 0 |
| `python scripts/verify.py` | MAIN, DevOps | PASS (structure only, not an application test) |
| Full `pytest` incl. browser tests, working tree | MAIN | **3477 passed, 3 skipped, exit 0, 476 s** |
| Full `pytest` in a clean clone of `c8b85b2` | DevOps | 3477 passed, 3 skipped, exit 0, 491 s |
| `python -m build` (wheel + sdist) | DevOps | exit 0 |
| Wheel-only install in fresh venv + `scripts/wheel_smoke.py` | DevOps | Smoke passed (all checks PASS) only when run through `python -m regex_change`; see section 3 |
| `scripts/benchmark.py --installed --runs 5` | DevOps | exit 0. In-process median 0.99 ms; HTTP median 120 ms, p95 186 ms; 90/90 samples COMPLETE and within 2 s. One machine, own corpus: not a general claim |
| Live HTTP probes against `serve` (MAIN) | MAIN | good compare 200; bad Host 400; bad Origin 403; cross-site Sec-Fetch-Site 403; text/plain 415; Content-Length 32769 -> 413; chunked 40000 bytes -> 413; `/static/../pyproject.toml` 404; unsupported syntax 422; `(.{0,100}){19}` vs `{18}` 200 in 1.12 s; stalled body 408 |

Skips (3): two POSIX FIFO tests and one POSIX permission-bit test. They cannot run on Windows.
The 3477-test count includes 71+ real-Chrome browser tests and 27 node UI-logic tests.

## 2. Independent reviews (frozen HEAD `c8b85b2`)
These were static reads by separate agents; none ran tests.
- **Code review: PASS.** No critical/high/medium findings. Four low findings (see KNOWN_ISSUES_AND_REMAINING_WORK.md).
- **Security audit: PASS.** No high/medium. Low: no OS memory cap on the worker, mutable CI action tags, unpinned runtime dependency floors.
- **Requirements audit: NOT RELEASE-READY** because of CI (NFR-004), FR-009 fallback, LICENSE, and stale docs (the stale docs are fixed in this release-check).
- **DevOps verification:** results in section 1.
- No separate QA-engineer acceptance pass was run in this release-check; earlier tasks each had one (T02-T07, T08e).

## 3. Environment limitations (not code failures)
- **Windows Application Control** blocked `regex-change.exe` in a fresh temp-directory venv (WinError 4551 / "Permission denied", exit 126), as in ISS-012. The repo's own `.venv` launcher runs. The smoke script was verified with the launcher replaced by `python -I -m regex_change` (a patched copy outside the repo). The real launcher in a fresh wheel venv is **not verified here**.
- No git remote exists, so the GitHub Actions workflow has never executed.

## 4. Not run
CI (all of it); Linux; macOS; Python 3.12, 3.13, 3.14; Firefox; Safari; WebKit; screen readers; axe/Lighthouse; real Windows High Contrast; touch devices; `pip-audit` this session; a memory-peak probe; POSIX-only tests.

## 5. Known test gaps
- No browser test feeds hostile `< > & " '` graph labels through the Automata tab (static rendering uses `textContent` only, verified by code reading and the static-safety crawl).
- No end-to-end trace test of a witness longer than 4096 characters.
- T08d/T08e tests and the T09 changes had no independent reviewer pass beyond this release-check's static review.
- CI installs unpinned dependency floors; the suite was not shown to pass on every resolvable version (ISS-031: a fresh install got fastapi 0.163.0; the dev venv has 0.162.7. DevOps's clean-clone pytest run used the dev venv).

## 6. Release verification (resumed session, 2026-11-15, HEAD `fd4d902` + one new test file)
Same machine: Windows 11 Home 10.0.26300, CPython 3.15.2, Chrome 157, Playwright 1.65.2. Run by MAIN.
Earlier MAIN/DevOps full runs (3477 passed, 3 skipped) were reused: no code changed after `ba721c3`.

| Check | Environment | Result |
|---|---|---|
| `ruff check .`, `ruff format --check .`, `mypy src`, `pip check` | dev `.venv` | all exit 0 (60 files formatted, 23 typed) |
| `scripts/verify.py`, `scripts/check_environment.py` | dev `.venv` | exit 0 |
| `python -m pip_audit` | dev `.venv` | "No known vulnerabilities found" (regex-change itself not on PyPI, skipped), exit 0 |
| ruff (project rules, `--isolated`) on `scripts/` | dev `.venv` | exit 1: 14 low findings, 4 files unformatted (ISS-032); no shell=True/eval/exec |
| `mypy --strict` on `scripts/*.py` | dev `.venv` | 2 unused `type: ignore` notes (ISS-032) |
| `benchmark.summarize('x', [])` / `--runs 0` / `--runs 2 --no-http` | dev `.venv` | clear message exit 1 / argparse exit 2 / exit 0, p95 3.56 ms, 36/36 COMPLETE within 2 s |
| Worker-timeout docs vs code | read | API.md, SRS, README, web.py and worker.py all say 5 s, INCONCLUSIVE "worker timeout" |
| `tests/browser/test_release_hostile_labels.py` | dev `.venv`, real Chrome | 2 passed; fails under two mutations of automata.js (strip `<>`; decode `&lt`), both reverted with `git checkout` |
| Full `pytest` in fresh no-lock venv (fastapi 0.163.0) run 1 | scratch venv | **contaminated, not counted**: MAIN's mutation checks edited automata.js during it (2 static-asset failures) |
| Full `pytest` in fresh no-lock venv, run 2 (clean) | scratch venv | **3478 passed, 1 failed, 3 skipped, 0 errors, 750 s**; failure = ISS-034 timing test |
| Re-run of the 3 run-1 failures, then near-budget test x5 | scratch venv, quiet | 3 passed; 5/5 passed (1.5-2.2 s each) |
| `tests/unit` subset | scratch venv | 1123 passed, 16 s |
| Near-budget pair timing, idle, 8 runs; with 2M/6M live objects | dev `.venv` | 1.20-1.73 s; 1.13-1.32 s (GC ruled out) |

Independent code review (read-only agent) of the new test, the D-T08e-1 dialog fix and the T08d/T08e
tests: **PASS**, no critical/high/medium, 10 low findings (ISS-033; F1 fixed in the new test before freezing).
Not run in this session: CI, Linux, macOS, Python 3.12-3.14, Firefox/Safari/WebKit, screen readers,
axe/Lighthouse, a new wheel build (src unchanged since the DevOps build), >4096-character witness trace.
