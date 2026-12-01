# Regex Change Analyzer and Test Generator
A local tool that compares an old and a new regular expression written in a bounded ASCII
full-match dialect and reports, with exact witnesses, which strings the change adds or removes.
It is not PCRE compatible (see docs/LANGUAGE_SPEC.md for the supported syntax; unsupported
syntax gets a diagnostic). Implemented through task T08; T09 (release validation) is in progress
and the CI workflow has not been run (docs/PROJECT_STATUS.md, docs/evidence/T09.md).

## Quick start (local use)
Double-click `run.bat` in this folder. It starts the web interface on http://127.0.0.1:8765/
and opens your browser; press Ctrl+C in its window to stop. Step-by-step instructions,
CLI examples and troubleshooting are in HOW_TO_RUN.md.

## Online demo (Render, one click)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/MuhammadYousuf589/Regexchange)

Push to GitHub, click the button, press Apply; Render gives the live link. Details and limits:
DEPLOY.md. Vercel is not supported (needs an always-running Python server).

## Install and run
Requires Python 3.12+ (developed and tested on Windows with Python 3.15.2 only).
From this folder:
    py -3 -m venv .venv
    .venv\Scripts\python.exe -m pip install -e ".[dev]"
A clean install of the built wheel alone (without dev extras) was checked once on Windows
(docs/evidence/T09.md). Linux, macOS and Python 3.12-3.14 are not verified.

Command line (`regex-change` or `python -m regex_change`):
    regex-change compare --old "ab*" --new "ab+" [--json] [--output FILE] [--force]
    regex-change trace --pattern PATTERN --input TEXT [--json]
    regex-change export --old OLD --new NEW --output FILE [--force]
    regex-change check-cases FILE
    regex-change serve [--port PORT] [--public]
Exit codes are 0-4 as documented in docs/architecture/API.md (for example compare exits 1 for
a changed language and 3 for INCONCLUSIVE).

## Web interface
`regex-change serve` serves a local UI on http://127.0.0.1:8765/ (default port; the host is
fixed to 127.0.0.1). Tabs: Differences, Trace, Automata (NFA, DFA and minimized DFA graphs with
a transition table) and Metrics. You can download the report JSON and a regression-case
bundle, which `check-cases` can verify.
Privacy: patterns are analysed on your machine and are not sent anywhere else; the only thing
the page stores in the browser is the theme choice. This was checked in Chrome on Windows
(docs/evidence/T08e.md). HTTP routes: GET /api/dialect, POST /api/compare, /api/trace,
/api/export (docs/architecture/API.md).

## Limits
Results are exact only when the search finishes. Limits turn the result into INCONCLUSIVE and
never into a claim of equivalence: pattern length 256, group nesting 32, repeat bound 100 (these
are validation errors), 5000 NFA states and 2000 DFA states per side, 100000 product pairs, and a
2 second analysis deadline (docs/LANGUAGE_SPEC.md). The web worker is killed after 5 seconds
and only one analysis runs at a time. The UI draws at most 150 states and 1000 edges per graph;
omitted graph stages show a reason but no table. Accessibility was measured only in Chrome on
Windows (no screen reader, no axe).
Speed on one Windows machine for a small demo corpus is in docs/evidence/T09.md; it is not a
general performance claim.

## Development with Claude Code
This folder also holds the agent environment used to build the project. Read INSTALLATION.md,
run claude here and type: Start implementing. The main Claude conversation coordinates nine
agents (docs/ORCHESTRATION.md); files do not execute themselves. Quality commands:
    python -m ruff check .
    python -m ruff format --check .
    python -m mypy src
    python scripts/verify.py
    python -m pytest
Browser tests need Chrome or Playwright Chromium and skip with a reason if neither starts.
