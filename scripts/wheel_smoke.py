"""Installed-wheel smoke test (stdlib only; run with the python of a FRESH venv or any python).

Usage: python scripts/wheel_smoke.py WHEEL SDIST VENV_PYTHON

* WHEEL / SDIST: built artifacts. Contents are checked (static assets present, no tests/docs).
* VENV_PYTHON: python of a fresh venv in which ONLY the wheel (and its declared dependencies)
  is installed. The script runs the installed console script (`regex-change`), compares two
  patterns, starts `serve` on a free loopback port and fetches /, every /static asset linked
  from the page, and /api/dialect over HTTP. Exit 0 only if every check passes.
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path


def check(condition: bool, message: str) -> None:
    print(("PASS: " if condition else "FAIL: ") + message, flush=True)
    if not condition:
        raise SystemExit(1)


def script_path(venv_python: Path) -> Path:
    bindir = venv_python.parent
    for name in ("regex-change.exe", "regex-change"):
        if (bindir / name).is_file():
            return bindir / name
    raise SystemExit("FAIL: console script regex-change not found next to " + str(venv_python))


def check_artifacts(wheel: Path, sdist: Path) -> None:
    names = zipfile.ZipFile(wheel).namelist()
    check(any(n.endswith("/static/index.html") for n in names), "wheel contains static/index.html")
    for rel in ("css/app.css", "css/tokens.css", "js/app.js"):
        check(any(n.endswith("/static/" + rel) for n in names), "wheel contains static/" + rel)
    check("regex_change/py.typed" in names, "wheel contains py.typed")
    stray = [n for n in names if n.split("/")[0] not in ("regex_change",) and ".dist-info" not in n]
    check(not stray, "wheel has only the package and dist-info (stray: " + repr(stray) + ")")
    check(not any("test" in n.lower() for n in names), "wheel contains no tests")
    with tarfile.open(sdist) as tar:
        snames = tar.getnames()
    check(
        any(n.endswith("/static/index.html") for n in snames), "sdist contains static/index.html"
    )
    check(any(n.endswith("/pyproject.toml") for n in snames), "sdist contains pyproject.toml")


def check_cli(exe: Path) -> None:
    helped = subprocess.run([str(exe), "--help"], capture_output=True, text=True, check=False)
    check(helped.returncode == 0 and "compare" in helped.stdout, "regex-change --help exits 0")
    narrowed = subprocess.run(
        [str(exe), "compare", "--old", "ab*", "--new", "ab+", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    report = json.loads(narrowed.stdout)
    check(
        narrowed.returncode == 1 and report["relation"] == "narrowed" and report["removed"]["witness"] == "a",
        "compare ab* -> ab+ is narrowed with witness 'a' (exit 1)",
    )
    same = subprocess.run(
        [str(exe), "compare", "--old", "a", "--new", "a"], capture_output=True, check=False
    )
    check(same.returncode == 0, "compare a -> a is equivalent (exit 0)")


def check_serve(exe: Path) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        [str(exe), "serve", "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

    def get(path: str) -> tuple[int, bytes]:
        with urllib.request.urlopen(base + path, timeout=10) as resp:  # noqa: S310
            return resp.status, resp.read()

    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                get("/api/dialect")
                break
            except OSError:
                if proc.poll() is not None or time.monotonic() > deadline:
                    check(False, "serve started")
                time.sleep(0.2)
        status, body = get("/api/dialect")
        check(status == 200 and "dialect" in json.loads(body), "GET /api/dialect")
        status, body = get("/")
        html = body.decode("utf-8")
        check(status == 200 and "<html" in html.lower(), "GET /")
        assets = sorted(set(re.findall(r'(?:src|href)="(/static/[^"]+)"', html)))
        check(len(assets) >= 3, f"page links {len(assets)} /static assets")
        for asset in assets:
            status, body = get(asset)
            check(status == 200 and len(body) > 0, "GET " + asset)
        try:
            get("/static/../pyproject.toml")
            check(False, "static path traversal refused")
        except urllib.error.HTTPError as exc:
            check(exc.code in (400, 404), f"static path traversal refused ({exc.code})")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def check_installed_package(venv_python: Path) -> None:
    code = (
        "import importlib.metadata as m, pathlib, regex_change;"
        "root = pathlib.Path(regex_change.__file__).resolve().parent;"
        "print(sorted(p.name for p in root.parent.iterdir() if p.name.lower().startswith(('test', 'docs'))));"
        "print((root / 'static' / 'index.html').is_file());"
        "print(m.version('regex-change'))"
    )
    out = subprocess.run(
        [str(venv_python), "-I", "-c", code], capture_output=True, text=True, check=False
    )
    lines = out.stdout.split("\n")
    check(out.returncode == 0 and lines[0] == "[]", "installed env has no top-level tests/docs")
    check(lines[1] == "True", "installed package ships static/index.html")


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    wheel, sdist, venv_python = (Path(a) for a in sys.argv[1:])
    check_artifacts(wheel, sdist)
    check_installed_package(venv_python)
    exe = script_path(venv_python)
    check_cli(exe)
    check_serve(exe)
    print("ALL WHEEL SMOKE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
