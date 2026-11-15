# Known Issues and Remaining Work

Refreshed 2026-11-15 (release-check). The authoritative register is `docs/KNOWN_ISSUES.md`.
An earlier version of this file (2026-11-14) described T07 as uncommitted and T08/T09 as not
started; that is obsolete. Current state: T01-T08 complete (T08 with limits), T09 local parts complete.

## Blocking for an unconditional release (need the user)
| # | Item | Why | Decision needed |
|---|---|---|---|
| B1 | **CI has never run** (NFR-004, ISS-002, ISS-029) | The SRS says portability is "verified in CI". Linux, macOS, Python 3.12-3.14 unverified. | Permission to create a remote and push, or an explicit waiver |
| B2 | **FR-009: no table fallback for omitted graph stages** (ISS-019) | Requires an API/engine change; CLAUDE.md requires approval | Approve the change or waive |
| B3 | **No LICENSE file** (ISS-030) | Wheel/sdist carry none | Choose a licence or decide to ship without |
| B4 | **Launcher block** (ISS-012) | `regex-change.exe` in a fresh temp venv is blocked by Windows Application Control; reproduced again in this release-check | Confirm on a CI Windows job or allow the path |

## Non-blocking (accepted or low)
- ISS-006/009: UI renders with `textContent` only and escapes control characters (security audit PASS). Still no hostile-label browser test, and no >4096-character witness end-to-end test.
- ISS-007/016: no memory budget or OS memory cap on the worker (5 s wall-clock limit applies). Needs a user decision to change.
- ISS-015/017/018/023: single worker slot, localhost/::1 mismatch, no write timeout, 16-connection cap (all documented limitations).
- NFR-006: accessibility measured in Chrome on Windows only (ISS-020/021/022/026). No screen reader, axe, or print stylesheet.
- Release code review (static): worker timeout includes process spawn time, so a heavily loaded machine can return INCONCLUSIVE "worker timeout" for work that fits the budget (safe, never a false verdict). Documented here; no code change.
- Release code review: 413 is returned before 415 for an oversized body with the wrong Content-Type (undocumented order).
- Security audit lows: mutable GitHub Action tags (pin to SHAs and set `persist-credentials: false` before first CI use); unpinned runtime dependency floors; GET requests with bodies are not size-capped in our code (handlers never read them).
- Docs ISS-010/011/013; ISS-024 (mypy on tests), ISS-027/028 (test hygiene).
- Untracked orphan processes: two `regex_change serve` processes from an earlier session (started 02:29) were still running on this machine; they were not started by this release-check and were left alone.

## Fixed in this release-check
- `scripts/benchmark.py` crashed when no valid samples existed; it now exits with a clear message.
- Stale headers and status lines in the SRS, language spec, architecture, testing strategy, known-issues header, plan and traceability matrix.
- The five root reports (this file included) and `docs/FINAL_ENGINEERING_REPORT.md`.

## Remaining work, in order
1. User decisions B1-B3. 2. Run CI on Linux/Windows/macOS and fix whatever it finds. 3. Confirm ISS-012 on a Windows CI job. 4. Add the omitted-stage table fallback if approved. 5. Add the two missing UI tests. 6. Pin Action SHAs and consider a dependency lock/constraints file. 7. Screen-reader and axe pass.

## Release verification update (2026-11-15, resumed session)
- Closed: ISS-006 (hostile graph labels now browser-tested). ISS-031 resolved for fastapi 0.163.0 on Windows only.
- New: ISS-032 scripts/ lint (low), ISS-033 independent-review lows (low), **ISS-034 near-budget timing
  test fails under background load (medium, test robustness; product correct; user decision: weaker test
  or different budget)**, ISS-035 leftover processes from an earlier session.
- Blockers B1-B4 above are unchanged and still need the user. ISS-034 is added to the conditions:
  the fresh-dependency full run is not green (1 failed).

## Local-use finalization (2026-11-15)
The user chose to finalize for local use only. B1-B5 remain open as public-release conditions and do not
block local use on this Windows computer. Launcher limits: a real double-click, the browser tab actually
opening and closing the window with its X button were not tested automatically; `regex-change.exe` may be
blocked by Application Control (ISS-012), which run.bat avoids by using `python -m regex_change`.
