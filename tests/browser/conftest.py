"""Shared fixtures for the T08a browser QA suite (black box, real Chrome, real server).

One ``python -m regex_change serve`` subprocess and one browser per test session; one fresh
browser context (and page) per test. If no browser can be launched the whole suite SKIPs with
the reason. Sample patterns are data only: argv lists and JSON, never a shell.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
WINDOWS = os.name == "nt"
PY = sys.executable


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Server:
    def __init__(self, port: int) -> None:
        self.port = port
        self.base = f"http://127.0.0.1:{port}"

    def get_json(self, path: str) -> Any:
        with urllib.request.urlopen(self.base + path, timeout=10) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))

    def post(self, path: str, payload: dict[str, str]) -> tuple[int, str]:
        req = urllib.request.Request(  # noqa: S310
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")


@pytest.fixture(scope="session")
def server() -> Iterator[Server]:
    port = _free_port()
    log = tempfile.TemporaryFile()  # noqa: SIM115
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0  # type: ignore[attr-defined]
    proc = subprocess.Popen(
        [PY, "-m", "regex_change", "serve", "--port", str(port)],
        cwd=ROOT,
        stdout=log,
        stderr=log,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
    )
    srv = Server(port)
    try:
        deadline = time.time() + 30
        while True:
            if proc.poll() is not None:
                log.seek(0)
                pytest.fail("serve exited early: " + log.read().decode("utf-8", "replace"))
            try:
                srv.get_json("/api/dialect")
                break
            except OSError:
                if time.time() > deadline:
                    pytest.fail("serve did not become ready within 30 s")
                time.sleep(0.2)
        yield srv
    finally:
        if proc.poll() is None:
            try:
                if WINDOWS:
                    proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
                else:
                    proc.send_signal(signal.SIGINT)
                proc.wait(timeout=10)
            except (subprocess.TimeoutExpired, OSError):
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
        log.close()


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:  # pragma: no cover
        pytest.skip("playwright is not installed")
    pw = sync_playwright().start()
    br = None
    errors: list[str] = []
    for kwargs in ({"channel": "chrome"}, {}):
        try:
            br = pw.chromium.launch(headless=True, **kwargs)
            break
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{kwargs or 'bundled chromium'}: {str(exc).splitlines()[0]}")
    if br is None:
        pw.stop()
        pytest.skip("no browser could be launched: " + "; ".join(errors))
    try:
        yield br
    finally:
        br.close()
        pw.stop()
        # sync Playwright runs an asyncio loop in this thread; it must be gone before any
        # non-browser test runs (asyncio.run() fails inside a running loop).
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:  # pragma: no cover
            raise AssertionError("an asyncio loop is still running after Playwright stopped")


class Probe:
    """Collects everything the page reports about itself."""

    def __init__(self) -> None:
        self.console: list[tuple[str, str]] = []
        self.page_errors: list[str] = []
        self.failed: list[str] = []
        self.bad_responses: list[tuple[int, str]] = []
        self.dialogs: list[str] = []
        self.requests: list[str] = []


def cli_compare(old: str, new: str) -> tuple[int, dict[str, Any], str]:
    """Run the REAL CLI. Returns (exit code, parsed JSON, raw stdout)."""
    p = subprocess.run(
        [PY, "-m", "regex_change", "compare", "--old", old, "--new", new, "--json"],
        cwd=ROOT,
        capture_output=True,
        timeout=60,
        check=False,
    )
    raw = p.stdout.decode("utf-8")
    return p.returncode, json.loads(raw), raw


class Ui:
    """Black-box helpers using roles and labels."""

    def __init__(self, page: Any, srv: Server, probe: Probe) -> None:
        self.page = page
        self.srv = srv
        self.probe = probe

    def open(self, path: str = "/") -> None:
        self.page.goto(self.srv.base + path)
        self.page.get_by_label("Old pattern").wait_for()
        # dialect badge is filled from /api/dialect once loaded
        self.wait_js(
            "() => (document.getElementById('btn-dialect').getAttribute('aria-label') || '')"
            ".includes(':')"
        )

    def wait_js(self, fn: str, arg: Any = None, timeout: float = 20.0) -> None:
        """Poll a JS predicate with evaluate (wait_for_function needs eval; CSP blocks it)."""
        deadline = time.time() + timeout
        while True:
            if self.page.evaluate(fn, arg):
                return
            if time.time() > deadline:
                raise AssertionError("timed out waiting for: " + fn)
            self.page.wait_for_timeout(50)

    @property
    def old(self) -> Any:
        return self.page.get_by_label("Old pattern")

    @property
    def new(self) -> Any:
        return self.page.get_by_label("New pattern")

    @property
    def compare_btn(self) -> Any:
        return self.page.get_by_role("button", name="Compare", exact=False).filter(
            has_text="Compare"
        )

    @property
    def band(self) -> Any:
        return self.page.get_by_role("region", name="Verdict")

    def fill(self, old: str, new: str) -> None:
        self.old.fill(old)
        self.new.fill(new)

    def settle(self) -> None:
        self.wait_js(
            "() => { const b = document.getElementById('band');"
            " return b.getAttribute('aria-busy') === 'false' && !b.classList.contains('idle')"
            " && !b.classList.contains('loading'); }"
        )

    def compare(self, old: str, new: str) -> None:
        self.fill(old, new)
        self.compare_btn.click()
        self.settle()

    def tab(self, name: str) -> None:
        self.page.get_by_role("tab", name=name).click()

    def band_text(self) -> str:
        return str(self.band.inner_text())

    def panel_text(self) -> str:
        return str(self.page.get_by_role("tabpanel").locator("visible=true").first.inner_text())


@pytest.fixture
def make_page(browser: Any, server: Server) -> Iterator[Any]:
    """Factory: returns a Ui with its own context. Contexts are closed afterwards."""
    contexts: list[Any] = []

    def factory(**ctx: Any) -> Ui:
        opts: dict[str, Any] = {
            "accept_downloads": True,
            "viewport": {"width": 1280, "height": 900},
            "permissions": ["clipboard-read", "clipboard-write"],
        }
        opts.update(ctx)
        context = browser.new_context(**opts)
        contexts.append(context)
        page = context.new_page()
        probe = Probe()
        page.on("console", lambda m: probe.console.append((m.type, m.text)))
        page.on("pageerror", lambda e: probe.page_errors.append(str(e)))
        page.on("requestfailed", lambda r: probe.failed.append(f"{r.url} {r.failure}"))
        page.on(
            "response",
            lambda r: probe.bad_responses.append((r.status, r.url)) if r.status >= 400 else None,
        )
        page.on("request", lambda r: probe.requests.append(f"{r.method} {r.url}"))

        def on_dialog(d: Any) -> None:
            probe.dialogs.append(d.message)
            d.dismiss()

        page.on("dialog", on_dialog)
        return Ui(page, server, probe)

    try:
        yield factory
    finally:
        for c in contexts:
            c.close()


@pytest.fixture
def ui(make_page: Any) -> Ui:
    u: Ui = make_page()
    u.open()
    return u
