"""API-01 / LIMIT-01 / NFR-005: the loopback HTTP adapter (T07).

Most tests use the FastAPI TestClient against ``create_app(PORT)`` with base URL
``http://127.0.0.1:PORT`` (requests run the real spawn worker). ``test_real_server_*``
starts ``python -m regex_change serve`` on a free port in a subprocess and talks to it
over real sockets (chunked bodies, lying Content-Length). Non-ASCII characters are built
with ``chr`` so this file stays pure ASCII.
"""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import signal
import socket
import subprocess
import sys
import threading
import time
import warnings
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from regex_change import web, worker
from regex_change.analysis.cases import build_bundle, dump_bundle, load_bundle
from regex_change.analysis.compare import analyze_patterns, compare_patterns
from regex_change.analysis.report import canonical_json
from regex_change.cli import main
from regex_change.web import (
    CONTENT_SECURITY_POLICY,
    EXPORT_FILENAME,
    MAX_BODY_BYTES,
    bind_socket,
    configure_logging,
    create_app,
    get_runner,
    server_config,
)

with warnings.catch_warnings():
    # Starlette >= 1.x prefers the httpx2 package for its test client; httpx still works.
    warnings.filterwarnings("ignore", message=r"Using `httpx` with `starlette\.testclient`")
    from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
EXPLOSIVE = "[ab]*a[ab]{11}"  # 2^12 DFA states exceed the 2000-state budget
JSON_HEADERS = {"Content-Type": "application/json"}
SECURITY_HEADERS = {
    "content-security-policy": CONTENT_SECURITY_POLICY,
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
    "cache-control": "no-store",
    "cross-origin-resource-policy": "same-origin",
    "cross-origin-opener-policy": "same-origin",
}
ERROR_KEYS = {"status", "message"}


@pytest.fixture
def app() -> Any:
    return create_app(PORT)


@pytest.fixture
def client(app: Any) -> Iterator[TestClient]:
    with TestClient(app, base_url=BASE) as test_client:
        yield test_client
    app.app.dependency_overrides.clear()


def assert_secure(response: Any) -> None:
    for name, value in SECURITY_HEADERS.items():
        assert response.headers.get(name) == value, name
    assert "access-control-allow-origin" not in response.headers
    assert "server" not in response.headers


def assert_error(response: Any, status: int, message: str | None = None) -> None:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    assert set(body) == ERROR_KEYS
    assert body["status"] == "ERROR"
    if message is not None:
        assert body["message"] == message
    assert "Traceback" not in response.text
    assert_secure(response)


def assert_invalid(response: Any) -> list[dict[str, Any]]:
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    assert set(body) == {"schema_version", "dialect", "status", "diagnostics"}
    assert body["status"] == "INVALID"
    assert body["schema_version"] == "1.0"
    assert body["dialect"] == "ascii-fullmatch-v1"
    assert body["diagnostics"]
    for item in body["diagnostics"]:
        assert set(item) == {"code", "message", "side", "start", "end"}
    assert_secure(response)
    diagnostics: list[dict[str, Any]] = body["diagnostics"]
    return diagnostics


class Recorder:
    """A runner that records calls and returns a fixed outcome (or raises)."""

    def __init__(self, outcome: worker.Outcome | BaseException | None = None) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.outcome = outcome

    def __call__(self, job: str, fields: Mapping[str, str]) -> worker.Outcome:
        self.calls.append((job, dict(fields)))
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        if self.outcome is None:
            return worker.run_job(job, fields)
        return self.outcome


def use_runner(app: Any, runner: Recorder) -> Recorder:
    app.app.dependency_overrides[get_runner] = lambda: runner
    return runner


# --------------------------------------------------------------------------- happy paths


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: f"{c['old']}->{c['new']}")
def test_compare_fixture_parity_with_core_and_cli(
    case: dict[str, Any], client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    response = client.post("/api/compare", json={"old": case["old"], "new": case["new"]})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert_secure(response)
    report = compare_patterns(case["old"], case["new"])
    assert response.json() == report.to_dict()
    assert response.text == canonical_json(report)
    assert main(["compare", f"--old={case['old']}", f"--new={case['new']}", "--json"]) in (0, 1)
    assert capsys.readouterr().out == response.text + "\n"
    body = response.json()
    assert body["relation"] == case["relation"]
    assert body["added"]["witness"] == case["added"]
    assert body["removed"]["witness"] == case["removed"]
    assert "elapsed_ms" not in body


def test_empty_string_witness_is_not_null(client: TestClient) -> None:
    response = client.post("/api/compare", json={"old": "a*", "new": "a+"})
    assert '"removed":{"complete":true,"witness":""}' in response.text
    assert response.json()["added"] == {"complete": True, "witness": None}


@pytest.mark.parametrize(
    ("host", "origin"),
    [
        (f"127.0.0.1:{PORT}", f"http://127.0.0.1:{PORT}"),
        (f"localhost:{PORT}", f"http://localhost:{PORT}"),
        (f"LOCALHOST:{PORT}", f"http://LocalHost:{PORT}"),
        (f"127.0.0.1:{PORT}", None),
    ],
)
def test_allowed_host_and_origin(client: TestClient, host: str, origin: str | None) -> None:
    headers = {"Host": host}
    if origin is not None:
        headers["Origin"] = origin
    response = client.post("/api/compare", json={"old": "a", "new": "a"}, headers=headers)
    assert response.status_code == 200
    assert response.json()["relation"] == "equivalent"
    assert client.get("/api/dialect", headers={"Host": host}).status_code == 200


def test_trace_happy_path_matches_cli(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    response = client.post("/api/trace", json={"pattern": "a+b", "input": "aab"})
    assert response.status_code == 200
    assert_secure(response)
    body = response.json()
    assert body["status"] == "COMPLETE"
    assert body["accepted"] is True
    assert len(body["states"]) == 4
    assert main(["trace", "--pattern", "a+b", "--input", "aab", "--json"]) == 0
    assert capsys.readouterr().out == response.text + "\n"


def test_trace_empty_input_and_rejection(client: TestClient) -> None:
    body = client.post("/api/trace", json={"pattern": "a+", "input": ""}).json()
    assert body["accepted"] is False
    assert body["input_length"] == 0
    assert len(body["states"]) == 1


def test_trace_exactly_4096_allowed(client: TestClient) -> None:
    response = client.post("/api/trace", json={"pattern": "a*", "input": "a" * 4096})
    assert response.status_code == 200
    assert response.json()["accepted"] is True


def test_trace_budget_inconclusive(client: TestClient) -> None:
    response = client.post("/api/trace", json={"pattern": EXPLOSIVE, "input": "ab"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "INCONCLUSIVE"
    assert body["accepted"] is None
    assert body["states"] is None


def test_export_complete_is_attachment(client: TestClient) -> None:
    response = client.post("/api/export", json={"old": "a", "new": "b"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.headers["content-disposition"] == f'attachment; filename="{EXPORT_FILENAME}"'
    assert_secure(response)
    expected = dump_bundle(build_bundle(analyze_patterns("a", "b"), old="a", new="b"))
    assert response.text == expected
    bundle = load_bundle(response.content)
    assert bundle.old == "a"
    assert bundle.new == "b"


def test_export_inconclusive_returns_report_not_attachment(client: TestClient) -> None:
    response = client.post("/api/export", json={"old": EXPLOSIVE, "new": "a"})
    assert response.status_code == 200
    assert "content-disposition" not in response.headers
    body = response.json()
    assert body["status"] == "INCONCLUSIVE"
    assert body["relation"] is None
    assert "cases" not in body


def test_compare_inconclusive_has_null_relationships(client: TestClient) -> None:
    response = client.post("/api/compare", json={"old": EXPLOSIVE, "new": "a"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "INCONCLUSIVE"
    for key in ("relation", "equivalent", "old_subset_new", "new_subset_old"):
        assert body[key] is None
    assert body["metrics"]["partial"] is True
    assert body["reason"]
    assert body == compare_patterns(EXPLOSIVE, "a").to_dict()


def test_dialect_lists_limits(client: TestClient) -> None:
    response = client.get("/api/dialect")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert_secure(response)
    body = response.json()
    assert body["schema_version"] == "1.0"
    assert body["dialect"] == "ascii-fullmatch-v1"
    limits = body["limits"]
    report_limits = compare_patterns("a", "a").to_dict()["limits"]
    assert isinstance(report_limits, dict)
    for key, value in report_limits.items():
        assert limits[key] == value
    assert limits["http_body_bytes"] == 32768
    assert limits["worker_timeout_seconds"] == 5.0
    assert limits["concurrent_workers"] == 1
    assert limits["trace_length"] == 4096
    assert limits["case_count"] == 100
    assert limits["case_input_length"] == 4096


def test_index_page_is_the_workspace(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert_secure(response)
    assert "regex-change workspace" in response.text
    assert "<script>" not in response.text  # only external scripts (CSP script-src 'self')


def test_html_looking_input_is_json_data_only(client: TestClient) -> None:
    old = "<script>alert1</script>"
    response = client.post("/api/compare", json={"old": old, "new": "<b>x</b>"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.json()["removed"]["witness"] == old
    trace = client.post("/api/trace", json={"pattern": "<img>", "input": "<img>"})
    assert trace.headers["content-type"] == "application/json"
    assert trace.json()["accepted"] is True


# --------------------------------------------------------------------------- 422


@pytest.mark.parametrize("path", ["/api/compare", "/api/export"])
@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"old": "a", "new": "b", "extra<script>": "x"}, "request body has an unexpected field"),
        ({"old": 1, "new": "b"}, "field old must be a JSON string"),
        ({"old": "a", "new": True}, "field new must be a JSON string"),
        ({"old": None, "new": "b"}, "field old must be a JSON string"),
        ({"old": ["a"], "new": "b"}, "field old must be a JSON string"),
        ({"old": {"a": 1}, "new": "b"}, "field old must be a JSON string"),
        ({"old": 1.5, "new": "b"}, "field old must be a JSON string"),
        ({"old": "a"}, "request body is missing the field new"),
        ({}, "request body is missing the field old"),
        (["a", "b"], "request body must be a JSON object"),
        ("ab", "request body must be a JSON object"),
        (7, "request body must be a JSON object"),
        (None, "request body must be a JSON object"),
    ],
)
def test_request_shape_errors(
    app: Any, client: TestClient, path: str, body: Any, message: str
) -> None:
    runner = use_runner(app, Recorder())
    response = client.post(path, content=json.dumps(body), headers=JSON_HEADERS)
    diagnostics = assert_invalid(response)
    assert {"code": "invalid_request", "message": message, "side": None, "start": 0, "end": 0} in (
        diagnostics
    )
    assert all(d["code"] == "invalid_request" and d["side"] is None for d in diagnostics)
    assert "<script>" not in response.text
    assert runner.calls == []


@pytest.mark.parametrize(
    "raw",
    [b"{bad json", b"", b'{"old": "a", "new": "b"', b"\xff\xfe{}", b'{"old": NaN, "new": "a"}'],
)
def test_invalid_json_is_422(client: TestClient, raw: bytes) -> None:
    response = client.post("/api/compare", content=raw, headers=JSON_HEADERS)
    diagnostics = assert_invalid(response)
    assert diagnostics[0]["code"] == "invalid_request"


def test_trace_request_shape_errors(client: TestClient) -> None:
    missing = client.post("/api/trace", json={"pattern": "a"})
    assert assert_invalid(missing)[0]["message"] == "request body is missing the field input"
    wrong = client.post("/api/trace", json={"pattern": "a", "input": 5})
    assert assert_invalid(wrong)[0]["message"] == "field input must be a JSON string"
    extra = client.post("/api/trace", json={"pattern": "a", "input": "a", "old": "x"})
    assert assert_invalid(extra)[0]["message"] == "request body has an unexpected field"


def test_many_extra_fields_are_capped(client: TestClient) -> None:
    body = {"old": 1, "new": 2} | {f"k{i}": i for i in range(50)}
    diagnostics = assert_invalid(client.post("/api/compare", json=body))
    assert len(diagnostics) <= 10


@pytest.mark.parametrize("pattern", FIXTURE["invalid"])
def test_invalid_pattern_sided(client: TestClient, pattern: str) -> None:
    old_side = assert_invalid(client.post("/api/compare", json={"old": pattern, "new": "a"}))
    assert {d["side"] for d in old_side} == {"old"}
    new_side = assert_invalid(client.post("/api/export", json={"old": "a", "new": pattern}))
    assert {d["side"] for d in new_side} == {"new"}


def test_both_sides_invalid(client: TestClient) -> None:
    diagnostics = assert_invalid(client.post("/api/compare", json={"old": "(", "new": "[z-a]"}))
    assert [d["side"] for d in diagnostics] == ["old", "new"]
    assert diagnostics[0]["start"] == 0
    assert diagnostics[0]["end"] == 1


def test_trace_input_too_long(client: TestClient) -> None:
    response = client.post("/api/trace", json={"pattern": "a*", "input": "a" * 4097})
    diagnostics = assert_invalid(response)
    assert diagnostics == [
        {
            "code": "trace_input_too_long",
            "message": diagnostics[0]["message"],
            "side": "input",
            "start": 4096,
            "end": 4097,
        }
    ]


def test_non_ascii_inputs(client: TestClient) -> None:
    e_acute = chr(233)
    trace = client.post("/api/trace", json={"pattern": "a", "input": "ab" + e_acute})
    diagnostics = assert_invalid(trace)
    assert diagnostics[0]["code"] == "non_ascii_input"
    assert diagnostics[0]["side"] == "input"
    assert (diagnostics[0]["start"], diagnostics[0]["end"]) == (2, 3)
    raw_utf8 = ('{"old": "' + e_acute + '", "new": "a"}').encode("utf-8")
    compare = client.post("/api/compare", content=raw_utf8, headers=JSON_HEADERS)
    assert assert_invalid(compare)[0]["side"] == "old"
    escaped = client.post(
        "/api/compare", content=b'{"old": "a", "new": "\\u00e9"}', headers=JSON_HEADERS
    )
    assert assert_invalid(escaped)[0]["side"] == "new"
    assert compare.text.isascii()


def test_invalid_pattern_and_input_together(client: TestClient) -> None:
    response = client.post("/api/trace", json={"pattern": "(", "input": chr(200)})
    assert [d["side"] for d in assert_invalid(response)] == ["pattern", "input"]


# --------------------------------------------------------------------------- 413


def test_body_over_cap_with_content_length_is_413(app: Any, client: TestClient) -> None:
    runner = use_runner(app, Recorder())
    body = b" " * (MAX_BODY_BYTES + 1)
    response = client.post("/api/compare", content=body, headers=JSON_HEADERS)
    assert_error(response, 413, "request body too large")
    assert runner.calls == []


def test_body_over_cap_chunked_is_413(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(9):
            yield b" " * 4096

    response = client.post("/api/compare", content=chunks(), headers=JSON_HEADERS)
    assert response.request.headers.get("transfer-encoding") == "chunked"
    assert "content-length" not in response.request.headers
    assert_error(response, 413)


def test_exactly_cap_is_allowed(client: TestClient) -> None:
    core = b'{"old":"a","new":"a"}'
    body = core + b" " * (MAX_BODY_BYTES - len(core))
    assert len(body) == MAX_BODY_BYTES
    response = client.post("/api/compare", content=body, headers=JSON_HEADERS)
    assert response.status_code == 200
    assert response.json()["relation"] == "equivalent"


def test_exactly_cap_with_semantic_error_is_422(client: TestClient) -> None:
    prefix = b'{"old":"'
    suffix = b'","new":"a"}'
    body = prefix + b"a" * (MAX_BODY_BYTES - len(prefix) - len(suffix)) + suffix
    assert len(body) == MAX_BODY_BYTES
    response = client.post("/api/compare", content=body, headers=JSON_HEADERS)
    diagnostics = assert_invalid(response)
    assert diagnostics[0]["side"] == "old"


def test_chunked_exactly_cap_is_allowed(client: TestClient) -> None:
    core = b'{"pattern":"a","input":"a"}'
    body = core + b" " * (MAX_BODY_BYTES - len(core))

    def chunks() -> Iterator[bytes]:
        for start in range(0, len(body), 1000):
            yield body[start : start + 1000]

    response = client.post("/api/trace", content=chunks(), headers=JSON_HEADERS)
    assert response.status_code == 200
    assert response.json()["accepted"] is True


# --------------------------------------------------------------------------- 429 / 500


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/compare", {"old": "a", "new": "b"}),
        ("/api/trace", {"pattern": "a", "input": "a"}),
        ("/api/export", {"old": "a", "new": "b"}),
    ],
)
def test_busy_is_429(client: TestClient, path: str, body: dict[str, str]) -> None:
    with worker.SLOT:
        started = time.monotonic()
        response = client.post(path, json=body)
        assert time.monotonic() - started < 10.0  # AUDIT-9: busy answers at once; load-tolerant
    assert_error(response, 429)
    assert response.headers["retry-after"] == "1"
    assert client.post(path, json=body).status_code == 200


@pytest.mark.parametrize(
    "failure",
    [RuntimeError("SECRET <script> traceback"), worker.WorkerFailure(), ValueError("x")],
)
def test_runner_failure_is_sanitized_500(app: Any, client: TestClient, failure: Exception) -> None:
    use_runner(app, Recorder(failure))
    response = client.post("/api/compare", json={"old": "a", "new": "b"})
    assert_error(response, 500, "internal error")
    assert response.json() == {"status": "ERROR", "message": "internal error"}
    assert "SECRET" not in response.text


@pytest.mark.parametrize(
    ("path", "outcome"),
    [
        ("/api/compare", worker.Outcome("bundle", {"cases": []})),
        ("/api/compare", worker.Outcome("trace", {})),
        ("/api/trace", worker.Outcome("report", {})),
        ("/api/export", worker.Outcome("report", {"status": "COMPLETE"})),
        ("/api/compare", worker.Outcome("report", {"x": object()})),
        ("/api/compare", worker.Outcome("report", {"x": float("nan")})),
    ],
)
def test_unexpected_outcome_is_500(
    app: Any, client: TestClient, path: str, outcome: worker.Outcome
) -> None:
    use_runner(app, Recorder(outcome))
    body = {"pattern": "a", "input": "a"} if path == "/api/trace" else {"old": "a", "new": "b"}
    assert_error(client.post(path, json=body), 500, "internal error")


def test_worker_timeout_through_http(app: Any, client: TestClient) -> None:
    timed_out = worker.timeout_payload("compare", {"old": "a", "new": "b"})
    use_runner(app, Recorder(timed_out))
    response = client.post("/api/compare", json={"old": "a", "new": "b"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "INCONCLUSIVE"
    assert body["reason"] == "worker timeout"
    assert body["relation"] is None
    export = client.post("/api/export", json={"old": "a", "new": "b"})
    assert export.status_code == 200
    assert "content-disposition" not in export.headers


# --------------------------------------------------------------------------- Host / Origin


@pytest.mark.parametrize(
    "host",
    [
        "evil.com",
        f"evil.com:{PORT}",
        f"127.0.0.1:{PORT + 1}",
        f"localhost:{PORT + 1}",
        f"localhost.evil.com:{PORT}",
        f"127.0.0.1.evil.com:{PORT}",
        "127.0.0.1",
        "localhost",
        f"[::1]:{PORT}",
        f"0.0.0.0:{PORT}",
        f"127.0.0.1:{PORT} ",
        "",
    ],
)
def test_bad_host_is_400(app: Any, client: TestClient, host: str) -> None:
    runner = use_runner(app, Recorder())
    assert_error(client.get("/api/dialect", headers={"Host": host}), 400)
    assert_error(client.get("/", headers={"Host": host}), 400)
    response = client.post("/api/compare", json={"old": "a", "new": "b"}, headers={"Host": host})
    assert_error(response, 400)
    assert runner.calls == []


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.com",
        "null",
        f"https://127.0.0.1:{PORT}",
        f"http://127.0.0.1:{PORT + 1}",
        f"http://localhost.evil.com:{PORT}",
        "http://127.0.0.1",
        f"http://127.0.0.1:{PORT}/",
        "",
    ],
)
def test_bad_origin_is_403(app: Any, client: TestClient, origin: str) -> None:
    runner = use_runner(app, Recorder())
    for path in ("/api/compare", "/api/export"):
        response = client.post(path, json={"old": "a", "new": "b"}, headers={"Origin": origin})
        assert_error(response, 403, "forbidden")
    trace = client.post(
        "/api/trace", json={"pattern": "a", "input": "a"}, headers={"Origin": origin}
    )
    assert_error(trace, 403)
    assert runner.calls == []


@pytest.mark.parametrize(
    "content_type",
    [
        "text/plain",
        "application/x-www-form-urlencoded",
        "multipart/form-data; boundary=x",
        "application/json; charset=latin-1",
        "application/json; foo=bar",
        "application/jsonx",
        None,
    ],
)
def test_non_json_content_type_is_415(
    app: Any, client: TestClient, content_type: str | None
) -> None:
    runner = use_runner(app, Recorder())
    headers = {} if content_type is None else {"Content-Type": content_type}
    response = client.post("/api/compare", content=b'{"old":"a","new":"b"}', headers=headers)
    assert_error(response, 415)
    assert runner.calls == []


@pytest.mark.parametrize(
    "content_type",
    ["application/json; charset=utf-8", "Application/JSON", 'application/json; charset="UTF-8"'],
)
def test_json_content_type_variants_accepted(client: TestClient, content_type: str) -> None:
    response = client.post(
        "/api/compare", content=b'{"old":"a","new":"b"}', headers={"Content-Type": content_type}
    )
    assert response.status_code == 200


# --------------------------------------------------------------------------- misc HTTP


def test_unknown_path_and_method_sanitized(client: TestClient) -> None:
    for path in ("/nope", "/docs", "/openapi.json", "/redoc", "/static/index.html"):
        assert_error(client.get(path), 404, "not found")
    response = client.get("/api/compare")
    assert_error(response, 405, "method not allowed")
    assert "POST" in response.headers["allow"]
    assert_error(client.post("/api/dialect", json={}), 405)
    preflight = client.options(
        "/api/compare",
        headers={"Origin": "http://evil.com", "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code == 405
    assert_secure(preflight)


def test_create_app_validates_port() -> None:
    with pytest.raises(ValueError, match="port"):
        create_app(0)
    with pytest.raises(ValueError, match="port"):
        create_app(65536)
    with pytest.raises(TypeError, match="port"):
        create_app(True)
    with pytest.raises(ValueError, match="port"):
        bind_socket(0)


def test_port_80_accepts_bare_host() -> None:
    with TestClient(create_app(80), base_url="http://localhost") as test_client:
        assert test_client.get("/api/dialect").status_code == 200
        response = test_client.post(
            "/api/compare", json={"old": "a", "new": "a"}, headers={"Origin": "http://localhost"}
        )
        assert response.status_code == 200


# --------------------------------------------------------------------------- raw ASGI guard


def asgi_call(app: Any, headers: list[tuple[bytes, bytes]], bodies: list[Any]) -> list[Any]:
    """Drive the ASGI app directly with crafted headers and receive messages."""
    sent: list[Any] = []
    queue = list(bodies)

    async def receive() -> Any:
        if queue:
            return queue.pop(0)
        await asyncio.sleep(3600)  # pragma: no cover - never reached in these tests

    async def send(message: Any) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/compare",
        "raw_path": b"/api/compare",
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", PORT),
    }
    asyncio.run(app(scope, receive, send))
    return sent


HOST = (b"host", f"127.0.0.1:{PORT}".encode())
CTYPE = (b"content-type", b"application/json")


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ([HOST, HOST, CTYPE], 400),
        ([CTYPE], 400),
        ([HOST, CTYPE, (b"content-length", b"abc")], 400),
        ([HOST, CTYPE, (b"content-length", b"5"), (b"content-length", b"5")], 400),
        ([HOST, CTYPE, (b"content-length", b"-1")], 400),
        ([HOST, CTYPE, (b"content-length", b"99999999999")], 413),
        (
            [HOST, CTYPE, (b"origin", f"http://127.0.0.1:{PORT}".encode())] * 1
            + [(b"origin", f"http://127.0.0.1:{PORT}".encode())],
            403,
        ),
        ([HOST, CTYPE, CTYPE], 415),
    ],
)
def test_guard_header_edge_cases(app: Any, headers: list[tuple[bytes, bytes]], status: int) -> None:
    sent = asgi_call(app, headers, [{"type": "http.request", "body": b"{}", "more_body": False}])
    assert sent[0]["type"] == "http.response.start"
    assert sent[0]["status"] == status


def test_guard_client_disconnect_mid_body(app: Any) -> None:
    sent = asgi_call(
        app,
        [HOST, CTYPE],
        [
            {"type": "http.request", "body": b'{"old"', "more_body": True},
            {"type": "http.disconnect"},
        ],
    )
    assert sent == []


def test_guard_lifespan_passthrough(app: Any) -> None:
    sent: list[Any] = []
    messages = [{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}]

    async def receive() -> Any:
        return messages.pop(0)

    async def send(message: Any) -> None:
        sent.append(message)

    asyncio.run(app({"type": "lifespan", "asgi": {"version": "3.0"}}, receive, send))
    assert [m["type"] for m in sent] == ["lifespan.startup.complete", "lifespan.shutdown.complete"]


# --------------------------------------------------------------------------- real server


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


def raw_request(port: int, data: bytes) -> tuple[int, bytes]:
    with socket.create_connection(("127.0.0.1", port), timeout=15) as conn:
        try:
            conn.sendall(data)
        except OSError:  # pragma: no cover - server answered and closed early
            pass
        response = b""
        try:
            while chunk := conn.recv(65536):
                response += chunk
        except OSError:  # pragma: no cover - reset after the response
            pass
    status = int(response.split(b" ", 2)[1])
    return status, response


@pytest.fixture
def server() -> Iterator[int]:
    port = free_port()
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        [sys.executable, "-m", "regex_change", "serve", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=flags,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            assert proc.poll() is None, "server exited early"
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/dialect")
                if conn.getresponse().status == 200:
                    conn.close()
                    break
            except OSError:
                assert time.monotonic() < deadline, "server did not start"
                time.sleep(0.1)
        yield port
    finally:
        if proc.poll() is None:
            stop = signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT
            proc.send_signal(stop)
        try:
            out, err = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:  # pragma: no cover - cleanup of a stuck server
            proc.kill()
            out, err = proc.communicate()
    assert proc.returncode == 0
    assert out == b""
    text = err.decode("ascii")
    assert f"serving http://127.0.0.1:{port}/" in text
    assert "server stopped" in text
    assert "Traceback" not in text
    assert "SECRET" not in text


def test_real_server_end_to_end(server: int) -> None:
    port = server
    origin = f"http://127.0.0.1:{port}"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    conn.request(
        "POST",
        "/api/compare",
        body=json.dumps({"old": "a*", "new": "SECRET|a+"}),
        headers={"Content-Type": "application/json", "Origin": origin},
    )
    response = conn.getresponse()
    body = response.read()
    assert response.status == 200
    assert body.decode("ascii") == canonical_json(compare_patterns("a*", "SECRET|a+"))
    assert response.getheader("Content-Security-Policy") == CONTENT_SECURITY_POLICY
    assert response.getheader("Access-Control-Allow-Origin") is None
    assert response.getheader("Server") is None
    conn.close()

    head = (
        f"POST /api/compare HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
        "Content-Type: application/json\r\nConnection: close\r\n"
    ).encode("ascii")
    # Chunked body without Content-Length, over the cap: 413 before any JSON parsing.
    chunk = b" " * 4096
    chunked = b"".join(b"1000\r\n" + chunk + b"\r\n" for _ in range(8)) + b"1\r\n \r\n0\r\n\r\n"
    status, _ = raw_request(port, head + b"Transfer-Encoding: chunked\r\n\r\n" + chunked)
    assert status == 413
    # Declared length over the cap: rejected without reading the body.
    status, _ = raw_request(port, head + b"Content-Length: 40000\r\n\r\n{}")
    assert status == 413
    # Lying (short) Content-Length: only the declared bytes are read and parsed.
    status, response_bytes = raw_request(
        port, head + b"Content-Length: 10\r\n\r\n" + b'{"old":"a","new":"b"}' + b" " * 40000
    )
    assert status == 422
    assert b"invalid_request" in response_bytes
    # Host and Origin checks on the real server.
    status, _ = raw_request(
        port,
        head.replace(f"127.0.0.1:{port}".encode(), b"evil.com") + b"Content-Length: 2\r\n\r\n{}",
    )
    assert status == 400
    status, _ = raw_request(port, head + b"Origin: http://evil.com\r\nContent-Length: 2\r\n\r\n{}")
    assert status == 403


def test_request_diagnostics_are_fixed_text() -> None:
    from regex_change import web

    unknown = web._request_diagnostic({"type": "weird", "loc": ("body", "old", "x")})
    assert unknown["message"] == "request body is invalid"
    other_field = web._request_diagnostic({"type": "missing", "loc": ("body", "<b>")})
    assert "<b>" not in str(other_field["message"])
    empty = web._validation_response([])
    assert empty.status_code == 422
    assert json.loads(bytes(empty.body))["diagnostics"][0]["code"] == "invalid_request"


# --------------------------------------------------------------------------- Sec-Fetch-Site


@pytest.mark.parametrize("site", ["cross-site", "same-site", "Cross-Site", "bogus", ""])
def test_sec_fetch_site_unsafe_value_is_403(app: Any, client: TestClient, site: str) -> None:
    runner = use_runner(app, Recorder())
    response = client.post(
        "/api/compare", json={"old": "a", "new": "b"}, headers={"Sec-Fetch-Site": site}
    )
    assert_error(response, 403, "forbidden")
    assert response.headers["connection"] == "close"
    assert runner.calls == []


@pytest.mark.parametrize("site", ["same-origin", "none", "Same-Origin", " none "])
def test_sec_fetch_site_safe_value_is_allowed(client: TestClient, site: str) -> None:
    response = client.post(
        "/api/compare", json={"old": "a", "new": "a"}, headers={"Sec-Fetch-Site": site}
    )
    assert response.status_code == 200


def test_sec_fetch_site_duplicated_is_403(app: Any) -> None:
    site = (b"sec-fetch-site", b"same-origin")
    sent = asgi_call(
        app,
        [HOST, CTYPE, site, site],
        [{"type": "http.request", "body": b"{}", "more_body": False}],
    )
    assert sent[0]["status"] == 403


def test_sec_fetch_site_not_checked_on_get(client: TestClient) -> None:
    response = client.get("/api/dialect", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 200


# --------------------------------------------------------------------------- 408 / guard fallback


def test_body_read_timeout_is_408(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web, "BODY_READ_TIMEOUT_SECONDS", 0.2)
    started = time.monotonic()
    sent = asgi_call(
        app,
        [HOST, CTYPE],
        [{"type": "http.request", "body": b'{"old"', "more_body": True}],
    )
    assert time.monotonic() - started < 5
    assert sent[0]["status"] == 408
    headers = dict(sent[0]["headers"])
    assert headers[b"connection"] == b"close"
    for name, value in SECURITY_HEADERS.items():
        assert headers[name.encode()] == value.encode()
    assert json.loads(sent[1]["body"]) == {"status": "ERROR", "message": "request body timeout"}


def test_outer_guard_fallback_is_sanitized_500(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async def explode(self: Any, scope: Any, receive: Any, send: Any) -> None:
        raise RuntimeError("SENTINEL-TEXT <script>")

    monkeypatch.setattr(web._Guard, "_handle", explode)
    sent = asgi_call(app, [HOST, CTYPE], [])
    assert sent[0]["status"] == 500
    headers = dict(sent[0]["headers"])
    assert headers[b"connection"] == b"close"
    for name, value in SECURITY_HEADERS.items():
        assert headers[name.encode()] == value.encode()
    body = b"".join(m.get("body", b"") for m in sent[1:])
    assert json.loads(body) == {"status": "ERROR", "message": "internal error"}
    assert b"SENTINEL" not in body


def test_outer_guard_after_response_started_sends_nothing_more(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def partial(self: Any, scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("SENTINEL")

    monkeypatch.setattr(web._Guard, "_handle", partial)
    sent = asgi_call(app, [HOST, CTYPE], [])
    assert [m["type"] for m in sent] == ["http.response.start"]


# --------------------------------------------------------------------------- lone surrogates


@pytest.mark.parametrize(
    ("path", "raw"),
    [
        ("/api/compare", b'{"old":"\\ud800","new":"a"}'),
        ("/api/compare", b'{"old":"a","new":"\\udfff"}'),
        ("/api/export", b'{"old":"\\udc00","new":"a"}'),
        ("/api/trace", b'{"pattern":"\\ud800","input":"a"}'),
        ("/api/trace", b'{"pattern":"a","input":"\\ud800"}'),
        ("/api/trace", b'{"pattern":"a","input":"x\\ud83d\\ude00"}'),
    ],
)
def test_lone_surrogate_strings_are_422_not_500(client: TestClient, path: str, raw: bytes) -> None:
    response = client.post(path, content=raw, headers=JSON_HEADERS)
    assert response.status_code == 422
    assert_invalid(response)
    assert response.text.isascii()


# --------------------------------------------------------------------------- logging


@pytest.fixture
def safe_logging() -> Iterator[None]:
    root = logging.getLogger()
    before = list(root.handlers)
    configure_logging()
    yield
    root.handlers[:] = before


def test_configure_logging_is_idempotent(safe_logging: None) -> None:
    configure_logging()
    configure_logging()
    handlers = [h for h in logging.getLogger().handlers if type(h).__name__ == "_SafeStderrHandler"]
    assert len(handlers) == 1


def test_asyncio_and_h11_log_records_cannot_echo_text(
    safe_logging: None, capfd: pytest.CaptureFixture[str]
) -> None:
    try:
        raise RuntimeError("SENTINEL-EXC")
    except RuntimeError:
        logging.getLogger("asyncio").error("callback SENTINEL-ARG %s", "SENTINEL-X", exc_info=True)
        logging.getLogger("h11").warning("SENTINEL-H11", stack_info=True)
    logging.getLogger("uvicorn.error").error("fixed message", exc_info=True)
    err = capfd.readouterr().err
    assert "SENTINEL" not in err
    assert "Traceback" not in err
    assert "fixed message" in err


class SentinelAbort(BaseException):
    """Escapes every ``except Exception`` so that uvicorn's own error logging runs."""


# --------------------------------------------------------------------------- in-process server


class LocalServer:
    """uvicorn with the production config on a pre-bound socket, in a thread."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.sock = bind_socket(port)
        self.server = uvicorn.Server(server_config(port))
        self.thread = threading.Thread(
            target=lambda: self.server.run(sockets=[self.sock]), daemon=True
        )

    def start(self) -> None:
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.02)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(20)
        self.sock.close()
        assert not self.thread.is_alive()

    def connect(self) -> socket.socket:
        return socket.create_connection(("127.0.0.1", self.port), timeout=10)

    def get_dialect_status(self) -> int:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", "/api/dialect")
            status: int = conn.getresponse().status
            return status
        finally:
            conn.close()


@pytest.fixture
def local_server() -> Iterator[LocalServer]:
    instance = LocalServer(free_port())
    instance.start()
    try:
        yield instance
    finally:
        instance.stop()


def read_until_closed(conn: socket.socket, limit: float = 8.0) -> bytes:
    """Everything the server sends until it closes (times out, failing, if it never does)."""
    conn.settimeout(limit)
    data = b""
    while True:
        try:
            chunk = conn.recv(65536)
        except ConnectionResetError:
            return data
        if not chunk:
            return data
        data += chunk


def post_head(server: LocalServer, extra: bytes = b"") -> bytes:
    return f"POST /api/compare HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\n".encode() + extra


def test_stalled_header_connections_are_dropped(
    local_server: LocalServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web, "HEADER_TIMEOUT_SECONDS", 0.5)
    partial = f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{local_server.port}\r\n".encode()
    stalled: list[socket.socket] = []
    try:
        for index in range(web.MAX_CONNECTIONS + 1):
            conn = local_server.connect()
            if index % 2:  # the others never send a byte
                conn.sendall(partial)
            stalled.append(conn)
        for conn in stalled:
            assert read_until_closed(conn) == b""  # closed by the server, nothing answered
        # Every connection slot is free again, so normal requests work.
        for _ in range(3):
            assert local_server.get_dialect_status() == 200
    finally:
        for conn in stalled:
            conn.close()


def test_slow_drip_header_does_not_reset_the_timer(
    local_server: LocalServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web, "HEADER_TIMEOUT_SECONDS", 0.6)
    request = f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{local_server.port}\r\n".encode()
    with local_server.connect() as conn:
        closed = False
        for byte in request:
            try:
                conn.sendall(bytes([byte]))
            except OSError:
                closed = True
                break
            time.sleep(0.1)
        if not closed:
            assert read_until_closed(conn) == b""
    assert local_server.get_dialect_status() == 200


def test_header_timer_spares_healthy_keep_alive_connections(
    local_server: LocalServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web, "HEADER_TIMEOUT_SECONDS", 0.5)
    conn = http.client.HTTPConnection("127.0.0.1", local_server.port, timeout=10)
    try:
        conn.request("GET", "/api/dialect")
        first = conn.getresponse()
        first.read()
        assert first.status == 200
        time.sleep(1.0)  # longer than the header timeout, shorter than keep-alive
        conn.request("GET", "/api/dialect")
        second = conn.getresponse()
        second.read()
        assert second.status == 200
    finally:
        conn.close()


def test_partial_second_request_on_keep_alive_is_dropped(
    local_server: LocalServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web, "HEADER_TIMEOUT_SECONDS", 0.5)
    request = f"GET /api/dialect HTTP/1.1\r\nHost: 127.0.0.1:{local_server.port}\r\n\r\n"
    with local_server.connect() as conn:
        conn.sendall(request.encode())
        conn.settimeout(8)
        data = b""
        while not data.endswith(b"}"):  # the first response (a JSON body) is complete
            data += conn.recv(65536)
        conn.sendall(b"GET /api/dialect HTTP/1.1\r\nHost: ")  # then a stalled second head
        data += read_until_closed(conn)
    assert data.startswith(b"HTTP/1.1 200")
    assert data.count(b"HTTP/1.1 ") == 1


def test_slow_body_gets_408_on_real_socket(
    local_server: LocalServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web, "BODY_READ_TIMEOUT_SECONDS", 0.5)
    request = post_head(
        local_server, b"Content-Type: application/json\r\nContent-Length: 20\r\n\r\n"
    )
    with local_server.connect() as conn:
        conn.sendall(request + b'{"old"')
        data = read_until_closed(conn)
    assert data.startswith(b"HTTP/1.1 408")
    assert b"connection: close" in data.lower()
    assert b"request body timeout" in data
    assert local_server.get_dialect_status() == 200


@pytest.mark.parametrize(
    ("extra", "status"),
    [
        (b"Content-Type: text/plain\r\n", 415),
        (b"Content-Type: application/json\r\nOrigin: http://evil.com\r\n", 403),
        (b"Content-Type: application/json\r\nSec-Fetch-Site: cross-site\r\n", 403),
        (b"Content-Type: application/json\r\nContent-Length: 40000\r\n", 413),
    ],
)
def test_rejection_without_reading_body_closes_connection(
    local_server: LocalServer, extra: bytes, status: int
) -> None:
    length = b"" if b"Content-Length" in extra else b"Content-Length: 2\r\n"
    second = f"GET /api/dialect HTTP/1.1\r\nHost: 127.0.0.1:{local_server.port}\r\n\r\n"
    with local_server.connect() as conn:
        conn.sendall(post_head(local_server, extra + length + b"\r\n") + b"{}" + second.encode())
        data = read_until_closed(conn)
    assert data.startswith(f"HTTP/1.1 {status}".encode())
    assert b"connection: close" in data.lower()
    # No later response may ride on the connection whose body was never consumed.
    assert data.count(b"HTTP/1.1 ") == 1
    assert local_server.get_dialect_status() == 200


def test_bad_host_with_body_closes_connection(local_server: LocalServer) -> None:
    request = (
        b"POST /api/compare HTTP/1.1\r\nHost: evil.com\r\nContent-Type: application/json\r\n"
        b"Content-Length: 2\r\n\r\n{}"
    )
    with local_server.connect() as conn:
        conn.sendall(request)
        data = read_until_closed(conn)
    assert data.startswith(b"HTTP/1.1 400")
    assert b"connection: close" in data.lower()


def test_failing_runner_leaves_no_request_text_on_stderr(
    local_server: LocalServer,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    safe_logging: None,
) -> None:
    def failing(job: str, fields: Mapping[str, str]) -> worker.Outcome:
        raise SentinelAbort("SENTINEL-INPUT " + fields["old"])

    def failing_ordinary(job: str, fields: Mapping[str, str]) -> worker.Outcome:
        raise RuntimeError("SENTINEL-INPUT " + fields["old"])

    body = json.dumps({"old": "SENTINEL-INPUT", "new": "a"}).encode()
    for runner in (failing, failing_ordinary):
        monkeypatch.setattr(web, "run_job", runner)
        conn = http.client.HTTPConnection("127.0.0.1", local_server.port, timeout=10)
        try:
            conn.request("POST", "/api/compare", body=body, headers=JSON_HEADERS)
            response = conn.getresponse()
            text = response.read().decode("ascii")
            assert response.status == 500
            assert "SENTINEL" not in text
        finally:
            conn.close()
    time.sleep(0.2)
    err = capfd.readouterr().err
    assert "SENTINEL" not in err
    assert "Traceback" not in err


# --------------------------------------------------------------------------- uvicorn drift


def test_header_timeout_protocol_private_attributes_exist() -> None:
    """_HeaderTimeoutProtocol leans on uvicorn internals; fail loudly if they move."""
    import inspect

    from uvicorn.protocols.http.h11_impl import H11Protocol, RequestResponseCycle
    from uvicorn.server import ServerState

    hint = f"uvicorn {uvicorn.__version__} changed internals used by web._HeaderTimeoutProtocol"
    for method in ("connection_made", "data_received", "handle_events", "connection_lost"):
        assert callable(getattr(H11Protocol, method, None)), f"{hint}: H11Protocol.{method}"
    assert "response_complete" in inspect.getsource(RequestResponseCycle.__init__), (
        f"{hint}: RequestResponseCycle.response_complete"
    )
    loop = asyncio.new_event_loop()
    try:
        protocol = H11Protocol(server_config(PORT), ServerState(), {}, loop)
        for name in ("loop", "transport", "cycle"):
            assert hasattr(protocol, name), f"{hint}: H11Protocol instance attribute {name}"
        assert protocol.cycle is None, f"{hint}: idle H11Protocol.cycle must start as None"
    finally:
        loop.close()


# --------------------------------------------------------------------------- fault visibility


def test_swallowed_faults_log_class_name_only(
    app: Any, client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    use_runner(app, Recorder(RuntimeError("SECRET <script> traceback")))
    assert client.post("/api/compare", json={"old": "a", "new": "b"}).status_code == 500
    use_runner(app, Recorder(worker.Outcome("report", {"x": object()})))
    assert client.post("/api/compare", json={"old": "a", "new": "b"}).status_code == 500
    err = capsys.readouterr().err
    assert err.splitlines() == ["request failed: RuntimeError", "request failed: TypeError"]
    assert "SECRET" not in err


def test_outer_guard_fault_logs_class_name_only(
    app: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def explode(self: Any, scope: Any, receive: Any, send: Any) -> None:
        raise RuntimeError("SECRET-TEXT")

    monkeypatch.setattr(web._Guard, "_handle", explode)
    assert asgi_call(app, [HOST, CTYPE], [])[0]["status"] == 500
    err = capsys.readouterr().err
    assert err == "request failed: RuntimeError\n"


def test_app_exception_handler_logs_class_name_only(
    app: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    handler = app.app.exception_handlers[Exception]
    response = asyncio.run(handler(None, RuntimeError("SECRET-TEXT")))
    assert response.status_code == 500
    assert capsys.readouterr().err == "request failed: RuntimeError\n"
