"""Start the regex-change web interface for local use (helper for run.bat).

Checks the Python environment, refuses to start a second server, starts the supported entry
point ``python -m regex_change serve --port PORT``, opens the default browser once the server
answers, and stops the server cleanly on Ctrl-C (or when the console window is closed).
It never installs anything. Standard library only.

    python scripts/run_local.py [PORT] [--no-browser]

Exit codes: 0 stopped normally or already running, 2 port busy or invalid, 3 environment
problem, otherwise the server's own exit code.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from types import FrameType

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DIALECT = "ascii-fullmatch-v1"
REQUIRED = ("regex_change", "fastapi", "uvicorn", "pydantic")
START_TIMEOUT_SECONDS = 30.0
STOP_TIMEOUT_SECONDS = 15.0
SETUP_HELP = (
    "To set it up, open a terminal in the project folder and run:\n"
    "    py -3 -m venv .venv\n"
    '    .venv\\Scripts\\python.exe -m pip install -e ".[dev]"\n'
    "See HOW_TO_RUN.md for details."
)


def environment_problems() -> list[str]:
    """Return human-readable problems with this Python; empty means ready."""
    problems = []
    if sys.version_info < (3, 12):  # noqa: UP036 (a .venv may hold an older Python)
        problems.append(f"Python 3.12 or newer is required; this is {sys.version.split()[0]}.")
    missing = [name for name in REQUIRED if importlib.util.find_spec(name) is None]
    if missing:
        problems.append("Missing Python packages: " + ", ".join(missing) + ".")
    return problems


def probe(port: int) -> str:
    """Return 'ours' (a regex-change server answers), 'other' (port taken) or 'free'."""
    url = f"http://{HOST}:{port}/api/dialect"
    try:
        with urllib.request.urlopen(url, timeout=2) as response:  # noqa: S310 (fixed http URL)
            body = json.loads(response.read(65536).decode("utf-8"))
        return "ours" if isinstance(body, dict) and body.get("dialect") == DIALECT else "other"
    except (urllib.error.URLError, OSError, ValueError):
        pass
    with socket.socket() as sock:
        sock.settimeout(1)
        return "other" if sock.connect_ex((HOST, port)) == 0 else "free"


def _port(text: str) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError(f"invalid port {text!r} (use a number 1-65535)")
    return int(text)


def _interrupt(signum: int, frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _stop(child: subprocess.Popen[bytes]) -> int:
    """Wait for the server to finish its own clean shutdown; force it only as a last resort."""
    try:
        return child.wait(timeout=STOP_TIMEOUT_SECONDS)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        child.terminate()
        return child.wait(timeout=STOP_TIMEOUT_SECONDS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run.bat", description=__doc__.splitlines()[0])
    parser.add_argument("port", nargs="?", type=_port, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    args = parser.parse_args(argv)
    port: int = args.port
    url = f"http://{HOST}:{port}/"

    problems = environment_problems()
    if problems:
        print("regex-change cannot start:", *problems, sep="\n  ")
        print(SETUP_HELP)
        return 3

    state = probe(port)
    if state == "ours":
        print(f"regex-change is already running at {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return 0
    if state == "other":
        print(f"Port {port} is already used by another program.")
        print("Close that program, or start regex-change on another port, for example:")
        print("    run.bat 8766")
        return 2

    # Ctrl-Break and closing the console window arrive as SIGBREAK on Windows.
    signal.signal(getattr(signal, "SIGBREAK", signal.SIGTERM), _interrupt)
    argv = [sys.executable, "-m", "regex_change", "serve", "--port", str(port)]
    child = subprocess.Popen(argv)  # noqa: S603 (fixed argv; port is a validated int)
    try:
        deadline = time.monotonic() + START_TIMEOUT_SECONDS
        while child.poll() is None and probe(port) != "ours":
            if time.monotonic() > deadline:
                print("The server did not answer in time; stopping it.")
                child.terminate()
                child.wait(timeout=STOP_TIMEOUT_SECONDS)
                return 4
            time.sleep(0.2)
        if child.poll() is not None:
            return child.returncode
        print()
        print("=" * 60)
        print(f"  regex-change is running at  {url}")
        print("  Open that address in Chrome if it did not open by itself.")
        print("  To stop the server: press Ctrl+C in this window.")
        print("=" * 60)
        print(flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        return child.wait()
    except KeyboardInterrupt:
        # The console delivers Ctrl-C to the server too; let it shut down by itself.
        print("Stopping regex-change...", flush=True)
        _stop(child)
        print("regex-change stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
