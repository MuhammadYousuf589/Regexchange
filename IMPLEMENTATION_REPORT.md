# Implementation Report

Refreshed 2026-11-15 (release-check at commit `c8b85b2` plus documentation/benchmark edits).
The earlier 565-line version (2026-11-14) predates T07 commit, T08 and T09 and has been replaced.
Full history: `docs/CHANGELOG.md`, `docs/evidence/T01.md`-`T09.md`, `git log`.

## What the product is
`regex-change` compares two regular expressions (ASCII full-match dialect, no PCRE claim) and says
whether the new one accepts the same, more, fewer or different strings, with shortest
witnesses. It runs locally as a CLI and as a loopback web app (`regex-change serve`, 127.0.0.1 only).

## Architecture (as built)
- **Core, own implementation, no regex/automata libraries:** lexer and recursive-descent parser to an
  immutable AST with spans (`language/`), validation with unsupported-syntax diagnostics, Thompson NFA,
  subset-construction DFA with sink and symbol classes, Hopcroft minimization with canonical numbering,
  bounded tracing (`automata/`), exhaustive product BFS giving shortest-lexicographic witnesses,
  canonical JSON report and bounded graph JSON (`analysis/`). Immutable budgets are enforced during
  expansion; any tripped limit gives INCONCLUSIVE, never a false equivalence.
- **CLI** (`cli.py`): compare, trace, export, check-cases, serve. Safe file output, device-path refusal.
- **HTTP adapter** (`web.py`, `worker.py`): FastAPI on 127.0.0.1, Host/Origin/Sec-Fetch-Site checks, 32 KiB
  body cap, strict JSON, fixed security headers with CSP + Trusted Types, static-file allowlist. Each
  analysis runs in a spawned child process with a 5 s hard limit and a single slot (429 when busy).
- **Web UI** (`static/`, vanilla JS, `textContent`-only rendering): compare, verdict, Differences,
  Trace, Automata (SVG graphs plus transition tables), Metrics, report and case-bundle export,
  dialect and shortcut sheets, light/dark theme, responsive down to 320 px.

## Delivery status
| Task | State |
|---|---|
| T01-T07 | Completed and committed, each with independent review and QA |
| T08a-T08e | Completed with limits (Chrome/Windows only) |
| T09 | Local parts done: robust timing tests, clean wheel install, wheel smoke, benchmark. **CI never run**; release-check performed (see TESTING_AND_VERIFICATION_REPORT.md) |

## Limitations the user should know
CI/Linux/macOS/other Python versions/other browsers/screen readers are unverified. FR-009 has no
table fallback for omitted stages. No LICENSE. No memory cap on the worker. See
KNOWN_ISSUES_AND_REMAINING_WORK.md and RELEASE_READINESS in `docs/FINAL_ENGINEERING_REPORT.md`.

## Release verification update (2026-11-15)
No production code changed. Added `tests/browser/test_release_hostile_labels.py` (closes ISS-006).
Full results and the decision are in TESTING_AND_VERIFICATION_REPORT.md section 6 and
`docs/FINAL_ENGINEERING_REPORT.md`.
