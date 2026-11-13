# Windows installation
1. Extract the ZIP into a NEW folder. Keep CLAUDE.md, docs, scripts and .claude together.
2. Install Python 3.12+ from https://www.python.org/downloads/ and Git for Windows from
   https://git-scm.com/downloads/win if missing.
3. If Claude Code is missing, follow https://code.claude.com/docs/en/setup.
   Official PowerShell install command: irm https://claude.ai/install.ps1 | iex
   This downloads and executes Anthropic's installer; inspect official instructions first.
   Authenticate using your own account; normal Claude usage costs and limits apply.
4. Open CMD or PowerShell in the extracted folder.

CMD example:
    cd /d "C:\path\to\regex-change-environment"
    py -3 scripts\check_environment.py
    py -3 scripts\verify.py
    claude

PowerShell:
    Set-Location "C:\path\to\regex-change-environment"
    py -3 scripts/check_environment.py
    py -3 scripts/verify.py
    claude

Inside Claude type: Start implementing.
Alternative: /start-project
Use /agents to confirm all nine agents are available. Native permissions remain enabled.

First Claude session reads the proposed SRS and architecture, asks one consolidated
approval, records it, then starts T01. After reviewing documents you can instead say:
I approve SRS v0.1, the language specification and architecture. Start implementing.

## Existing repository
Extract elsewhere first. Compare/merge CLAUDE.md, README.md, .claude, docs and scripts.
Never overwrite uncommitted work. No script in this archive merges or deletes your files.

## Application dependencies
Claude creates pyproject.toml in T01, then creates a virtual environment and installs
editable development dependencies. Installation command AFTER that task:
    py -3 -m venv .venv
    .venv\Scripts\python.exe -m pip install -e ".[dev]"
No dependency install pretending an application exists is included. Node is unnecessary.
Check current official Claude prerequisites if native Windows startup fails.
