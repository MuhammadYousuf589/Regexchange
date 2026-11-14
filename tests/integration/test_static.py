"""T08a: static asset route, allowlist, traversal, packaging and static-safety scan.

The UI (``src/regex_change/static``) is plain HTML/CSS/ES modules served under a strict CSP
(``default-src 'self'``), so these tests pin: only allowlisted files are served, with the
right Content-Type and the unchanged security headers; every asset the page references is
served; and the shipped sources contain none of the constructs the security design forbids.
Browser behaviour is NOT verified here (that is a separate real-browser run).

The CSP (no unsafe-inline, no unsafe-eval, same-origin only) is the real security boundary.
The forbidden-construct scan below is a lint that keeps the sources inside that boundary and
catches regressions early; a clever string-building bypass of a regex would still be stopped
by the browser, not by this test.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import sys
import warnings
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from regex_change.web import CONTENT_SECURITY_POLICY, STATIC_ASSETS, create_app

with warnings.catch_warnings():
    warnings.filterwarnings("ignore", message=r"Using `httpx` with `starlette\.testclient`")
    from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src" / "regex_change" / "static"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
SECURITY_HEADERS = {
    "content-security-policy": CONTENT_SECURITY_POLICY,
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
    "cache-control": "no-store",
    "cross-origin-resource-policy": "same-origin",
    "cross-origin-opener-policy": "same-origin",
}
THEME_KEY = "regex-change-theme"


@pytest.fixture
def app() -> Any:
    return create_app(PORT)


@pytest.fixture
def client(app: Any) -> Iterator[TestClient]:
    with TestClient(app, base_url=BASE) as test_client:
        yield test_client


def assert_secure(headers: Any) -> None:
    for name, value in SECURITY_HEADERS.items():
        assert headers.get(name) == value, name
    assert "access-control-allow-origin" not in headers


def asgi_get(app: Any, path: str, method: str = "GET") -> tuple[int, dict[str, str], bytes]:
    """Drive the ASGI app with an exact (already decoded) path, bypassing client normalisation."""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("latin-1", "replace"),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", f"127.0.0.1:{PORT}".encode())],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", PORT),
    }
    status = 0
    headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            headers.update({k.decode().lower(): v.decode() for k, v in message["headers"]})
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    # A fresh thread gets its own event loop, so this also works when another test (for
    # example a sync Playwright session) left a loop running in the main thread.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(lambda: asyncio.run(app(scope, receive, send))).result()
    return status, headers, b"".join(chunks)


# --------------------------------------------------------------------------- allowlist


def disk_assets() -> set[str]:
    return {
        path.relative_to(STATIC).as_posix()
        for path in STATIC.rglob("*")
        if path.is_file() and path != STATIC / "index.html"
    }


def test_allowlist_matches_files_on_disk() -> None:
    assert disk_assets() == set(STATIC_ASSETS)
    for name, media_type in STATIC_ASSETS.items():
        suffix = name.rsplit(".", 1)[1]
        assert (
            media_type
            == {"css": "text/css", "js": "text/javascript", "svg": "image/svg+xml"}[suffix]
        )


@pytest.mark.parametrize("name", sorted(STATIC_ASSETS))
def test_asset_is_served_with_type_and_headers(client: TestClient, name: str) -> None:
    response = client.get(f"/static/{name}")
    assert response.status_code == 200
    expected = STATIC_ASSETS[name]
    charset = "" if expected.startswith("image/") else "; charset=utf-8"
    assert response.headers["content-type"] == f"{expected}{charset}"
    assert response.content == (STATIC / name).read_bytes()
    assert_secure(response.headers)
    assert "unsafe-inline" not in response.headers["content-security-policy"]


def test_favicon_ico_is_the_same_svg_without_redirect_or_404(client: TestClient) -> None:
    """Browsers request /favicon.ico on their own; it answers 200 with the SVG (no console 404)."""
    response = client.get("/favicon.ico", follow_redirects=False)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert response.content == (STATIC / "img" / "favicon.svg").read_bytes()
    assert_secure(response.headers)
    assert client.get("/favicon.ico", headers={"Host": "evil.example"}).status_code == 400
    assert client.post("/favicon.ico", json={}).status_code == 405
    assert 'rel="icon"' in (STATIC / "index.html").read_text(encoding="utf-8")


def test_svg_has_no_active_content() -> None:
    text = (STATIC / "img" / "favicon.svg").read_text(encoding="utf-8")
    assert text.count("http://www.w3.org/2000/svg") == 1  # the required xmlns, nothing else
    rest = text.replace('xmlns="http://www.w3.org/2000/svg"', "")
    assert not re.search(r"(?i)<script|<foreignObject|<style|<image|<use\b|<a\b|\son\w+\s*=", rest)
    assert not re.search(r"(?i)(?:https?:)?//|href|javascript:|data:", rest)


def test_user_facing_text_has_no_status_code_jargon() -> None:
    """No status-code jargon in any string a user can read.

    The only allowed mention is the collapsed-style "Technical detail" line in the error band.
    """
    literal = re.compile(r"""'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)\"""")
    codes = re.compile(r"\b(?:400|403|404|405|408|413|415|422|429|500|503)\b")
    for path in static_files():
        if path.suffix != ".js":
            continue
        for match in literal.finditer(path.read_text(encoding="utf-8")):
            text = match.group(1) if match.group(1) is not None else match.group(2)
            if text.startswith("Technical detail:"):
                continue
            where = f"{path.name}: {text!r}"
            assert not codes.search(text), where
            assert "HTTP" not in text, where


def test_csp_is_unchanged_and_has_no_unsafe_inline() -> None:
    assert "unsafe-inline" not in CONTENT_SECURITY_POLICY
    assert "unsafe-eval" not in CONTENT_SECURITY_POLICY
    assert CONTENT_SECURITY_POLICY.startswith(
        "default-src 'self'; script-src 'self'; style-src 'self';"
    )
    directives = dict(part.strip().split(" ", 1) for part in CONTENT_SECURITY_POLICY.split(";"))
    assert directives == {
        "default-src": "'self'",
        "script-src": "'self'",
        "style-src": "'self'",
        "img-src": "'self'",
        "connect-src": "'self'",
        "font-src": "'none'",
        "worker-src": "'none'",
        "manifest-src": "'none'",
        "object-src": "'none'",
        "base-uri": "'none'",
        "form-action": "'none'",
        "frame-ancestors": "'none'",
        "require-trusted-types-for": "'script'",
    }
    assert "data:" not in CONTENT_SECURITY_POLICY


# --------------------------------------------------------------------------- traversal


TRAVERSAL = [
    "/static/",
    "/static",
    "/static/css",
    "/static/css/",
    "/static/js/",
    "/static/js/view/",
    "/static/index.html",
    "/static/../index.html",
    "/static/../web.py",
    "/static/css/../../web.py",
    "/static/css/../js/app.js",
    "/static/js/view/../app.js",
    "/static/./css/app.css",
    "/static/css//app.css",
    "//static/css/app.css",
    "/static/..\\web.py",
    "/static/css\\app.css",
    "/static/js\\view\\band.js",
    "/static/..%2fweb.py",
    "/static/%2e%2e/web.py",
    "/static/css/app.css/",
    "/static/css/app.css/.",
    "/static/css/app.css%00",
    "/static/css/app.css\x00.png",
    "/static/css/APP.CSS",
    "/static/CSS/app.css",
    "/static/css/app.css ",
    "/static/css/app.css.map",
    "/static/js/app.js.map",
    "/static/js/missing.js",
    "/static/C:/Windows/win.ini",
    "/static//etc/passwd",
    "/static/etc/passwd",
    "/static/__init__.py",
    "/static/py.typed",
]


@pytest.mark.parametrize("path", TRAVERSAL)
def test_unlisted_or_hostile_paths_are_404_json(app: Any, path: str) -> None:
    status, headers, body = asgi_get(app, path)
    # A trailing-slash or double-slash path may be redirected by the router to its own
    # canonical form, which is itself checked below; it must never serve other content.
    assert status in {404, 307}, (path, status)
    if status == 404:
        assert headers["content-type"] == "application/json"
        assert body == b'{"message":"not found","status":"ERROR"}'
    else:
        assert body == b""
        target = headers["location"]
        assert target.startswith(("/static/", BASE)) or target.startswith("/static")
    for name, value in SECURITY_HEADERS.items():
        assert headers.get(name) == value, name


@pytest.mark.parametrize(
    "url",
    [
        "/static/..%2fweb.py",
        "/static/%2e%2e%2fweb.py",
        "/static/%2e%2e/%2e%2e/web.py",
        "/static/css%2f..%2f..%2fweb.py",
        "/static/js/%2e%2e/app.py",
        "/static/%5c..%5cweb.py",
        "/static/css%5capp.css",
        "/static/%252e%252e/web.py",
        "/static/%00",
        "/static/css/app.css%2f",
        f"{BASE}/static/../../../etc/passwd",
    ],
)
def test_encoded_traversal_over_the_client_is_404(client: TestClient, url: str) -> None:
    response = client.get(url, follow_redirects=False)
    assert response.status_code in {404, 307}, (url, response.status_code)
    if response.status_code == 404:
        assert response.json() == {"status": "ERROR", "message": "not found"}
    assert b"regex_change" not in response.content
    assert_secure(response.headers)


def test_no_directory_listing(client: TestClient) -> None:
    for path in ("/static/", "/static/css/", "/static/js/", "/static/js/view/"):
        response = client.get(path, follow_redirects=True)
        assert response.status_code == 404
        assert "app.css" not in response.text


def test_query_string_does_not_change_the_file(client: TestClient) -> None:
    plain = client.get("/static/css/app.css")
    with_query = client.get("/static/css/app.css?../../web.py")
    assert with_query.status_code == 200
    assert with_query.content == plain.content


# --------------------------------------------------------------------------- methods + guard


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
def test_other_methods_are_405_with_allow_get(client: TestClient, method: str) -> None:
    headers = {"Content-Type": "application/json"} if method in {"POST", "PUT", "PATCH"} else {}
    response = client.request(method, "/static/css/app.css", headers=headers)
    assert response.status_code == 405
    assert response.headers["allow"] == "GET"
    assert_secure(response.headers)
    if method != "HEAD":
        assert response.json() == {"status": "ERROR", "message": "method not allowed"}


@pytest.mark.parametrize(
    "host", ["evil.example", "127.0.0.1", "127.0.0.1:9999", "[::1]:8765", "localhost."]
)
def test_static_still_rejects_bad_host(client: TestClient, host: str) -> None:
    response = client.get("/static/js/app.js", headers={"Host": host})
    assert response.status_code == 400
    assert response.json() == {"status": "ERROR", "message": "bad request"}
    assert_secure(response.headers)


def test_static_accepts_localhost_host(client: TestClient) -> None:
    response = client.get("/static/js/app.js", headers={"Host": f"localhost:{PORT}"})
    assert response.status_code == 200


def test_static_get_is_not_origin_checked_but_never_sends_cors(client: TestClient) -> None:
    response = client.get("/static/css/app.css", headers={"Origin": "http://evil.example"})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


# --------------------------------------------------------------------------- referenced assets


class _Refs(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []
        self.inline_script = False
        self.inline_style = False
        self.style_attrs = 0
        self.event_attrs: list[str] = []
        self.script_types: list[str | None] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "script":
            self.script_types.append(attributes.get("type"))
            if "src" in attributes and attributes["src"]:
                self.refs.append(attributes["src"])
            else:
                self.inline_script = True
        elif tag == "link" and attributes.get("href"):
            self.refs.append(attributes["href"] or "")
        elif tag == "style":
            self.inline_style = True
        for name, _ in attrs:
            if name == "style":
                self.style_attrs += 1
            if name.startswith("on"):
                self.event_attrs.append(name)


def parse_index() -> _Refs:
    parser = _Refs()
    parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    return parser


IMPORT = re.compile(r"""^\s*(?:import|export)\b[^;]*?\bfrom\s+['"]([^'"]+)['"]""", re.MULTILINE)
BARE_IMPORT = re.compile(r"""^\s*import\s+['"]([^'"]+)['"]""", re.MULTILINE)


def module_graph(entry: str) -> set[str]:
    """Relative path (under static/) of every module reachable from ``entry`` by import."""
    seen: set[str] = set()
    todo = [entry]
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        text = (STATIC / current).read_text(encoding="utf-8")
        for target in IMPORT.findall(text) + BARE_IMPORT.findall(text):
            assert target.startswith("./") or target.startswith("../"), (current, target)
            resolved = PurePosixPath(current).parent / target
            parts: list[str] = []
            for part in resolved.parts:
                if part == "..":
                    parts.pop()
                elif part != ".":
                    parts.append(part)
            todo.append("/".join(parts))
    return seen


def test_index_references_only_served_assets(client: TestClient) -> None:
    refs = parse_index().refs
    assert refs, "index.html references no assets"
    for ref in refs:
        assert ref.startswith("/static/"), ref
        assert ref[len("/static/") :] in STATIC_ASSETS, ref
        response = client.get(ref)
        assert response.status_code == 200, ref
        assert response.headers["content-type"].split(";")[0] in {
            "text/css",
            "text/javascript",
            "image/svg+xml",
        }


def test_every_imported_module_is_allowlisted_and_served(client: TestClient) -> None:
    entry = "js/app.js"
    reached = module_graph(entry)
    for name in reached:
        assert name in STATIC_ASSETS, name
        assert client.get(f"/static/{name}").status_code == 200, name


def test_no_allowlisted_asset_is_unreachable() -> None:
    reachable = {ref[len("/static/") :] for ref in parse_index().refs}
    reachable |= module_graph("js/app.js")
    assert reachable == set(STATIC_ASSETS)


def test_index_uses_external_files_only(client: TestClient) -> None:
    parsed = parse_index()
    assert not parsed.inline_script
    assert not parsed.inline_style
    assert parsed.style_attrs == 0
    assert parsed.event_attrs == []
    assert "module" in parsed.script_types
    served = client.get("/")
    assert served.status_code == 200
    assert served.content == (STATIC / "index.html").read_bytes()
    assert served.headers["content-type"].startswith("text/html")
    assert_secure(served.headers)


# --------------------------------------------------------------------------- safety scan


def static_files() -> list[Path]:
    return sorted(p for p in STATIC.rglob("*") if p.is_file())


FORBIDDEN_EVERYWHERE = {
    "innerHTML": r"innerHTML",
    "outerHTML": r"outerHTML",
    "insertAdjacentHTML": r"insertAdjacentHTML",
    "document.write": r"document\s*\.\s*write",
    "eval(": r"\beval\s*\(",
    "new Function": r"new\s+Function\b",
    "Function(": r"\bFunction\s*\(",
    "javascript: URL": r"javascript\s*:",
    "network URL": r"(?i)\b(?:https?|wss?|ftp)://",
    "protocol-relative URL": r"""["'(]//[a-z0-9]""",
    "srcdoc": r"srcdoc",
    "string timer": r"""set(?:Timeout|Interval)\s*\(\s*["'`]""",
    "dynamic import": r"\bimport\s*\(",
    "importScripts": r"importScripts",
    "document.cookie": r"document\s*\.\s*cookie",
    "sessionStorage": r"sessionStorage",
    "indexedDB": r"indexedDB",
    "WebSocket/EventSource": r"\b(?:WebSocket|EventSource|sendBeacon)\b",
}

FORBIDDEN_HTML = {
    "inline event handler": r"(?is)<[^>]*\son\w+\s*=",
    "inline script": r"(?is)<script\b(?![^>]*\bsrc\s*=)",
    "style element": r"(?i)<style\b",
    "style attribute": r"(?is)<[^>]*\sstyle\s*=",
    "embedded content": r"(?i)<(?:iframe|object|embed|base|meta\s+http-equiv)\b",
    "form": r"(?i)<form\b",
}

FORBIDDEN_JS = {
    "bracket access to html/write/eval": (
        r"""\[\s*["'`](?:innerHTML|outerHTML|insertAdjacentHTML|write|writeln|eval)["'`]\s*\]"""
    ),
    ".href assignment": r"\.\s*href\s*=[^=]",
    ".src assignment": r"\.\s*src\s*=[^=]",
    "location write": r"\blocation\s*(?:=[^=]|\.\s*(?:href|assign|replace|hash|search)\b)",
    "window.open": r"\bwindow\s*\.\s*open\b",
    "new Worker": r"new\s+(?:Shared)?Worker\b",
    "Reflect.set": r"\bReflect\s*\.\s*set\b",
    ".constructor(": r"\.\s*constructor\s*\(",
    ".style write": r"\.\s*style\s*(?:\.|\[)",
    "setAttribute href/src": (r"""setAttribute\s*\(\s*["'](?:href|src|srcdoc|formaction)["']"""),
    "handler property": r"\.\s*on[a-z]+\s*=[^=]",
    "on* attribute": r"""setAttribute\s*\(\s*["']\s*on""",
    "style attribute via script": r"""setAttribute\s*\(\s*["']style["']""",
    "style cssText": r"\.cssText\b",
    "createContextualFragment": r"createContextualFragment",
    "DOMParser": r"\bDOMParser\b",
}

FORBIDDEN_CSS = {
    "@import": r"(?i)@import",
    "expression()": r"(?i)expression\s*\(",
    "javascript url": r"(?i)url\(\s*['\"]?\s*javascript",
}


@pytest.mark.parametrize("path", static_files(), ids=lambda p: p.relative_to(STATIC).as_posix())
def test_static_sources_have_no_forbidden_constructs(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    rules = dict(FORBIDDEN_EVERYWHERE)
    if path.suffix == ".html":
        rules.update(FORBIDDEN_HTML)
    elif path.suffix == ".js":
        rules.update(FORBIDDEN_JS)
    elif path.suffix == ".css":
        rules.update(FORBIDDEN_CSS)
    if path == STATIC / "js" / "dom.js":
        # downloadLink() is the single, dedicated place that sets an href (a blob URL).
        assert text.count("setAttribute('href'") == 1
        rules.pop("setAttribute href/src")
        text = text.replace("setAttribute('href'", "")
    if path.suffix == ".svg":
        text = text.replace('xmlns="http://www.w3.org/2000/svg"', "")
    for label, pattern in rules.items():
        match = re.search(pattern, text)
        assert match is None, f"{path.name}: forbidden {label}: {match and match.group(0)!r}"


def test_static_sources_are_ascii_clean_of_control_characters() -> None:
    for path in static_files():
        text = path.read_text(encoding="utf-8")
        assert "\x00" not in text, path
        assert "\r" not in text.replace("\r\n", ""), path


def test_only_theme_is_persisted() -> None:
    storage_users = {
        p.relative_to(STATIC).as_posix()
        for p in static_files()
        if "localStorage" in p.read_text(encoding="utf-8")
    }
    assert storage_users == {"js/theme.js", "js/theme-init.js"}
    theme = (STATIC / "js" / "theme.js").read_text(encoding="utf-8")
    assert f"const KEY = '{THEME_KEY}';" in theme
    assert re.findall(r"setItem\(([^)]*)\)", theme) == ["KEY, mode"]
    assert re.findall(r"getItem\(([^)]*)\)", theme) == ["KEY"]
    init = (STATIC / "js" / "theme-init.js").read_text(encoding="utf-8")
    assert "setItem" not in init
    assert re.findall(r"getItem\(([^)]*)\)", init) == [f"'{THEME_KEY}'"]


def test_requests_only_go_to_the_four_api_paths() -> None:
    api = (STATIC / "js" / "api.js").read_text(encoding="utf-8")
    assert sorted(set(re.findall(r"""['"](/[^'"]*)['"]""", api))) == [
        "/api/compare",
        "/api/dialect",
        "/api/export",
        "/api/trace",
    ]
    for path in static_files():
        if path.suffix == ".js" and path.name != "api.js":
            assert not re.search(
                r"\bfetch\s*\(|XMLHttpRequest", path.read_text(encoding="utf-8")
            ), path


# --------------------------------------------------------------------------- node syntax


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("name", sorted(n for n in STATIC_ASSETS if n.endswith(".js")))
def test_javascript_syntax_with_node_check(name: str, tmp_path: Path) -> None:
    node = shutil.which("node")
    assert node is not None
    source = (STATIC / name).read_text(encoding="utf-8")
    # Modules need the .mjs extension for `node --check`; classic scripts keep .js.
    is_module = bool(re.search(r"^\s*(?:import|export)\b", source, re.MULTILINE))
    target = tmp_path / (PurePosixPath(name).stem + (".mjs" if is_module else ".js"))
    target.write_text(source, encoding="utf-8")
    done = subprocess.run(  # noqa: S603 - fixed argv, node found on PATH, file is test-owned
        [node, "--check", str(target)], capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 0, done.stderr


# --------------------------------------------------------------------------- wheel packaging


def test_wheel_contains_every_static_asset(tmp_path: Path) -> None:
    pytest.importorskip("build", reason="the 'build' package is not installed")
    project = tmp_path / "project"
    out = tmp_path / "wheel"
    project.mkdir()
    out.mkdir()
    shutil.copy(ROOT / "pyproject.toml", project / "pyproject.toml")
    shutil.copy(ROOT / "README.md", project / "README.md")
    shutil.copytree(
        ROOT / "src",
        project / "src",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"),
    )
    done = subprocess.run(  # noqa: S603 - fixed argv, builds a copy of the project in tmp_path
        [sys.executable, "-m", "build", "--wheel", "-o", str(out), str(project)],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    output = done.stdout + done.stderr
    if done.returncode != 0 and re.search(
        r"(?i)no matching distribution|could not find a version|connection"
        r"|name resolution|timed out",
        output,
    ):
        pytest.skip("isolated build needs setuptools from an index and none is reachable")
    assert done.returncode == 0, output[-2000:]
    wheels = list(out.glob("*.whl"))
    assert len(wheels) == 1

    with zipfile.ZipFile(wheels[0]) as archive:
        names = set(archive.namelist())
    expected = {f"regex_change/static/{name}" for name in STATIC_ASSETS} | {
        "regex_change/static/index.html"
    }
    assert expected <= names, sorted(expected - names)
