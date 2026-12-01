"""Local loopback HTTP adapter (FR-013 HTTP part, FR-014 HTTP parity, NFR-005, API-01).

Endpoints (docs/architecture/API.md)::

    POST /api/compare {old: str, new: str}      -> ComparisonReport (200 COMPLETE|INCONCLUSIVE)
    POST /api/trace   {pattern: str, input: str} -> trace result object (200)
    POST /api/export  {old: str, new: str}      -> case bundle attachment if COMPLETE,
                                                    else 200 with the INCONCLUSIVE report
    GET  /api/dialect                            -> {schema_version, dialect, limits}
    GET  /                                       -> local UI page (static/index.html)
    GET  /static/<allowlisted file>              -> CSS/JS/icon of the UI (see STATIC_ASSETS)
    GET  /favicon.ico                            -> the same SVG icon as img/favicon.svg

Response bodies are the same canonical JSON text the CLI prints (``canonical_dumps``:
sorted keys, compact, ASCII), so ``POST /api/compare`` returns exactly
``regex-change compare --json`` without the final newline. The export attachment is the
``dump_bundle`` text the CLI writes, served with
``Content-Disposition: attachment; filename="regex-change-cases.json"``. A client must
check whether the export answer is an attachment (or read ``status``) before saving it.

Status codes
------------
- 200: COMPLETE or INCONCLUSIVE result (a worker timeout is INCONCLUSIVE, reason
  ``"worker timeout"``, never a verdict).
- 400: Host header missing, repeated or not exactly ``127.0.0.1:PORT`` /
  ``localhost:PORT`` (host part case-insensitive; the bare host is also accepted when
  PORT is 80; a trailing dot, ``[::1]`` or any other name is refused); malformed or
  repeated Content-Length.
- 403: POST with an Origin other than ``http://127.0.0.1:PORT`` / ``http://localhost:PORT``
  (scheme and host compared case-insensitively, as RFC 6454 serializes them in lower
  case; ``null``, https, other hosts or ports, a trailing dot or slash, ``[::1]`` and a
  repeated Origin are refused). A POST without Origin is allowed (non-browser clients);
  GET requests are not Origin-checked. Also 403: a POST whose ``Sec-Fetch-Site`` header
  is present and is not ``same-origin`` or ``none`` (defense in depth against
  cross-site and same-site browser requests).
- 404 / 405: unknown path / wrong method.
- 408: the request body did not arrive completely within
  :data:`BODY_READ_TIMEOUT_SECONDS` (10 s, fixed) after the headers; the connection is
  closed (``Connection: close``).
- 413: request body larger than :data:`MAX_BODY_BYTES` (32 KiB). Measured before any JSON
  parsing: a declared Content-Length above the cap (more than 10 digits is refused
  without converting it) is rejected without reading the body, and the body stream (also
  chunked, without Content-Length) is counted and rejected as soon as the cap is passed.
  Exactly 32 KiB is allowed. The connection is closed after a 413.
- 415: POST whose Content-Type is not ``application/json`` (a ``charset`` parameter must be
  ``utf-8``). This also blocks cross-site "simple" form/text posts.
- 422: invalid or unsupported pattern syntax, invalid trace input, or an invalid request
  body. The body is parsed by this module, not by FastAPI: it must be strict UTF-8
  without a byte order mark (so UTF-16/UTF-32 bodies are refused), one JSON object with
  no duplicate keys, no ``NaN``/``Infinity`` constants and no non-finite numbers;
  numbers that Python refuses to convert (over 4300 digits) and nesting deeper than the
  interpreter's recursion limit are also 422. Then the object must have exactly the
  endpoint's keys, each a JSON string (pydantic strict models). Body: the
  INVALID object ``{schema_version, dialect, status: "INVALID", diagnostics: [...]}``.
  Pattern diagnostics carry side ``old``/``new`` (``pattern``/``input`` for trace);
  request-shape problems use code ``invalid_request``, side null, span 0-0, and fixed
  messages that never echo request content (unknown field names are not repeated).
- 429: another analysis is running (one worker at a time, nothing is queued);
  ``Retry-After: 1``.
- 500: unexpected failure, worker crash or exception; body
  ``{"status": "ERROR", "message": "internal error"}`` with no stack trace. The outer
  guard catches any exception that escapes the application, so the server never logs a
  traceback for a request.
- 503 (plain text, from uvicorn): more than :data:`MAX_CONNECTIONS` concurrent
  connections. A connection that has not completed a request head within
  :data:`HEADER_TIMEOUT_SECONDS` is closed (:class:`_HeaderTimeoutProtocol`), so stalled
  clients cannot keep the cap exhausted.

400, 403, 408, 413 and 415 rejections carry ``Connection: close`` (the body is not read).

Errors other than 422 use ``{"status": "ERROR", "message": <fixed text>}``.

Security (NFR-005, architecture "Security")
-------------------------------------------
- :func:`serve` binds 127.0.0.1 only; there is no host option.
- No CORS middleware and never an ``Access-Control-Allow-Origin`` header.
- Every response carries a restrictive Content-Security-Policy, ``X-Content-Type-Options:
  nosniff``, ``Referrer-Policy: no-referrer``, ``X-Frame-Options: DENY`` and
  ``Cache-Control: no-store``, ``Cross-Origin-Resource-Policy: same-origin`` and
  ``Cross-Origin-Opener-Policy: same-origin``. The CSP allows only same-origin scripts,
  styles, images and connections; fonts, workers, manifests, objects, forms and framing are
  denied, ``data:`` images are not allowed and Trusted Types are required for script
  sinks (the UI uses no such sink).
- OpenAPI/docs pages are disabled (they would load third-party scripts).
- CPU work runs in the bounded worker process (:mod:`regex_change.worker`); handlers wait
  for it in a thread so the event loop stays responsive.
- No request content is logged: the uvicorn access log is off, logging is not configured
  (only warnings reach stderr), records of the uvicorn/starlette/fastapi loggers are
  stripped of exception and stack information, the root handler prints only fixed uvicorn
  messages (asyncio/h11 records print only their name), and all input travels in POST bodies,
  not URLs. Nothing is stored and no outbound connection is made.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import signal
import socket
import sys
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, MutableMapping, Sequence
from importlib import resources
from types import FrameType
from typing import Annotated, Any, Final

import uvicorn
from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import HTMLResponse, Response
from uvicorn.protocols.http.h11_impl import H11Protocol

from .analysis.cases import MAX_CASE_INPUT_LENGTH, MAX_CASES, dump_bundle
from .analysis.report import DIALECT, SCHEMA_VERSION, canonical_dumps, invalid_payload
from .worker import (
    MAX_ACTIVE_WORKERS,
    WORKER_TIMEOUT_SECONDS,
    Outcome,
    WorkerBusy,
    WorkerFailure,
    log_fault,
    report_limits,
    run_job,
)

__all__ = [
    "BODY_READ_TIMEOUT_SECONDS",
    "CONTENT_SECURITY_POLICY",
    "EXPORT_FILENAME",
    "HEADER_TIMEOUT_SECONDS",
    "HOST",
    "KEEP_ALIVE_SECONDS",
    "MAX_BODY_BYTES",
    "MAX_CONNECTIONS",
    "STATIC_ASSETS",
    "CompareRequest",
    "Runner",
    "TraceRequest",
    "bind_socket",
    "configure_logging",
    "create_app",
    "get_runner",
    "run_server",
    "server_config",
]

HOST: Final = "127.0.0.1"
PUBLIC_BIND_HOST: Final = "0.0.0.0"  # noqa: S104 - only with ``serve --public`` (D-091)
MAX_BODY_BYTES: Final = 32 * 1024
BODY_READ_TIMEOUT_SECONDS: Final = 10.0
HEADER_TIMEOUT_SECONDS: Final = 10.0
MAX_CONNECTIONS: Final = 16
KEEP_ALIVE_SECONDS: Final = 5
_MAX_LENGTH_DIGITS: Final = 10
_SAFE_FETCH_SITES: Final = frozenset(("same-origin", "none"))
EXPORT_FILENAME: Final = "regex-change-cases.json"
CONTENT_SECURITY_POLICY: Final = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "connect-src 'self'; font-src 'none'; worker-src 'none'; manifest-src 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
    "require-trusted-types-for 'script'"
)
_SECURITY_HEADERS: Final = (
    (b"content-security-policy", CONTENT_SECURITY_POLICY.encode("ascii")),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cache-control", b"no-store"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"cross-origin-opener-policy", b"same-origin"),
)
_REPLACED_HEADERS: Final = frozenset(name for name, _ in _SECURITY_HEADERS) | {
    b"access-control-allow-origin"
}
_JSON: Final = "application/json"
_INTERNAL: Final = "internal error"
_STATUS_TEXT: Final[Mapping[int, str]] = {
    400: "bad request",
    403: "forbidden",
    404: "not found",
    405: "method not allowed",
    408: "request body timeout",
    413: "request body too large",
    415: "content type must be application/json",
    429: "busy: another analysis is running; retry when it finishes",
    500: _INTERNAL,
}
_REQUEST_FIELDS: Final = frozenset(("old", "new", "pattern", "input"))
_CLOSE: Final = {"Connection": "close"}
_MAX_REQUEST_DIAGNOSTICS: Final = 10

#: Outcome kinds each job may legitimately produce.
_ALLOWED: Final[Mapping[str, frozenset[str]]] = {
    "compare": frozenset(("report", "invalid")),
    "trace": frozenset(("trace", "invalid")),
    "export": frozenset(("bundle", "report", "invalid")),
}

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: Blocking job runner (``worker.run_job`` signature); a FastAPI dependency for tests.
Runner = Callable[[str, Mapping[str, str]], Outcome]


class CompareRequest(BaseModel):
    """Body of ``/api/compare`` and ``/api/export``: exactly two JSON strings."""

    model_config = ConfigDict(extra="forbid", strict=True)
    old: StrictStr
    new: StrictStr


class TraceRequest(BaseModel):
    """Body of ``/api/trace``: exactly two JSON strings."""

    model_config = ConfigDict(extra="forbid", strict=True)
    pattern: StrictStr
    input: StrictStr


def get_runner() -> Runner:
    """Dependency returning the bounded worker runner (overridden only by tests)."""
    return run_job


# --------------------------------------------------------------------------- responses


def _json_response(
    status_code: int, payload: object, headers: Mapping[str, str] | None = None
) -> Response:
    return Response(
        content=canonical_dumps(payload),
        status_code=status_code,
        media_type=_JSON,
        headers=dict(headers) if headers else None,
    )


def _error(status_code: int, headers: Mapping[str, str] | None = None) -> Response:
    message = _STATUS_TEXT.get(status_code, "request error")
    return _json_response(status_code, {"status": "ERROR", "message": message}, headers)


def _request_item(message: str) -> dict[str, object]:
    return {"code": "invalid_request", "message": message, "side": None, "start": 0, "end": 0}


def _request_diagnostic(error: Mapping[str, Any]) -> dict[str, object]:
    """Fixed-text diagnostic for one pydantic validation error (no input echo)."""
    kind = str(error.get("type", ""))
    loc = tuple(error.get("loc", ()))
    field = loc[0] if len(loc) == 1 else None
    name = field if isinstance(field, str) and field in _REQUEST_FIELDS else None
    if kind == "extra_forbidden":
        message = "request body has an unexpected field"
    elif kind == "missing" and name is not None:
        message = f"request body is missing the field {name}"
    elif kind == "string_type" and name is not None:
        message = f"field {name} must be a JSON string"
    elif not loc:
        message = "request body must be a JSON object"
    else:
        message = "request body is invalid"
    return _request_item(message)


def _validation_response(errors: Sequence[Any]) -> Response:
    diagnostics: list[dict[str, object]] = []
    for error in errors:
        item = _request_diagnostic(error if isinstance(error, Mapping) else {})
        if item not in diagnostics:
            diagnostics.append(item)
        if len(diagnostics) == _MAX_REQUEST_DIAGNOSTICS:
            break
    if not diagnostics:
        diagnostics.append(_request_diagnostic({}))
    return _json_response(422, invalid_payload(diagnostics))


class _BadBody(Exception):
    """The request body is not acceptable JSON; ``message`` is fixed text."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _BadBody("request body has a duplicate key")
        result[key] = value
    return result


def _no_constant(name: str) -> object:
    raise _BadBody("request body has a non-finite number")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise _BadBody("request body has a non-finite number")
    return value


def _decode_body(raw: bytes) -> object:
    """Strict UTF-8 (no BOM) JSON text -> Python value; raises :class:`_BadBody`."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _BadBody("request body is not valid UTF-8") from None
    if text.startswith(chr(0xFEFF)):
        raise _BadBody("request body must not start with a byte order mark")
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicates,
            parse_constant=_no_constant,
            parse_float=_finite_float,
        )
    except _BadBody:
        raise
    except (ValueError, RecursionError):
        raise _BadBody("request body is not valid JSON") from None


def _parse_request(raw: bytes, model: type[BaseModel]) -> dict[str, str] | Response:
    """Fields of a valid body, or the 422 INVALID response (fixed messages only)."""
    try:
        value = _decode_body(raw)
    except _BadBody as exc:
        return _json_response(422, invalid_payload([_request_item(exc.message)]))
    if not isinstance(value, dict):
        item = _request_item("request body must be a JSON object")
        return _json_response(422, invalid_payload([item]))
    try:
        parsed = model.model_validate(value, strict=True)
    except ValidationError as exc:
        return _validation_response(exc.errors(include_url=False, include_input=False))
    fields = parsed.model_dump()
    return {name: fields[name] for name in type(parsed).model_fields}


def _outcome_response(job: str, outcome: Outcome) -> Response:
    if outcome.kind not in _ALLOWED[job]:
        return _error(500)
    if outcome.kind == "invalid":
        return _json_response(422, outcome.payload)
    if outcome.kind == "bundle":
        return Response(
            content=dump_bundle(outcome.payload),
            media_type=_JSON,
            headers={"Content-Disposition": f'attachment; filename="{EXPORT_FILENAME}"'},
        )
    if job == "export" and outcome.payload.get("status") != "INCONCLUSIVE":
        return _error(500)  # a COMPLETE export always yields a bundle
    return _json_response(200, outcome.payload)


async def _dispatch(runner: Runner, job: str, fields: Mapping[str, str]) -> Response:
    """Run the job off the event loop and map the outcome; never leaks exception text."""
    try:
        outcome = await run_in_threadpool(runner, job, fields)
    except WorkerBusy:
        return _error(429, {"Retry-After": "1"})
    except Exception as exc:  # noqa: BLE001 - sanitized 500 (worker failure or any bug)
        if not isinstance(exc, WorkerFailure):  # the worker already logged its own failure
            log_fault(exc)
        return _error(500)
    try:
        return _outcome_response(job, outcome)
    except Exception as exc:  # noqa: BLE001 - e.g. a payload that cannot be serialized
        log_fault(exc)
        return _error(500)


# --------------------------------------------------------------------------- ASGI guard


def _header_values(scope: Scope, name: bytes) -> list[str]:
    return [value.decode("latin-1") for key, value in scope["headers"] if key == name]


def _allowed_hosts(port: int) -> frozenset[str]:
    names = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        names |= {"127.0.0.1", "localhost"}
    return frozenset(names)


def _allowed_origins(port: int) -> frozenset[str]:
    return frozenset(f"http://{host}" for host in _allowed_hosts(port))


def check_public_hosts(hosts: Iterable[str]) -> tuple[str, ...]:
    """Validate public host names for ``serve --public`` (D-091).

    Each name must be a plain lower-case DNS name such as ``app.onrender.com``: ASCII
    letters, digits, ``-`` and ``.`` only, no port, no scheme, no wildcard.
    """
    result: list[str] = []
    for raw in hosts:
        name = raw.strip().lower()
        labels = name.split(".")
        if (
            not name
            or len(name) > 253
            or len(labels) < 2
            or any(
                not label
                or len(label) > 63
                or label[0] == "-"
                or label[-1] == "-"
                or not all(c.isascii() and (c.isalnum() or c == "-") for c in label)
                for label in labels
            )
        ):
            raise ValueError(f"invalid public host name: {raw!r}")
        if name not in result:
            result.append(name)
    return tuple(result)


def _is_json_content_type(values: list[str]) -> bool:
    if len(values) != 1:
        return False
    media, _, params = values[0].partition(";")
    if media.strip().lower() != _JSON:
        return False
    for param in params.split(";"):
        if not param.strip():
            continue
        key, _, value = param.partition("=")
        if key.strip().lower() != "charset" or value.strip().strip('"').lower() != "utf-8":
            return False
    return True


class _Guard:
    """Host/Origin/Content-Type checks, pre-parse body cap and security headers."""

    def __init__(self, app: ASGIApp, port: int, public_hosts: tuple[str, ...] = ()) -> None:
        self._app = app
        self._hosts = _allowed_hosts(port) | frozenset(public_hosts)
        self._origins = _allowed_origins(port) | frozenset(f"https://{h}" for h in public_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = False

        async def secured_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() not in _REPLACED_HEADERS
                ]
                message["headers"] = headers + list(_SECURITY_HEADERS)
            await send(message)

        try:
            await self._handle(scope, receive, secured_send)
        except Exception as exc:  # noqa: BLE001 - nothing may reach the server log as a traceback
            log_fault(exc)
            if not started:
                await _error(500, _CLOSE)(scope, receive, secured_send)

    async def _handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        rejection = self._check_headers(scope)
        if rejection is not None:
            await rejection(scope, receive, send)
            return
        if scope["method"] != "POST":
            await self._app(scope, receive, send)
            return
        chunks: list[bytes] = []
        total = 0
        deadline = time.monotonic() + BODY_READ_TIMEOUT_SECONDS
        while True:
            try:
                message = await asyncio.wait_for(
                    receive(), timeout=max(deadline - time.monotonic(), 0.0)
                )
            except TimeoutError:
                await _error(408, _CLOSE)(scope, receive, send)
                return
            if message["type"] != "http.request":  # client went away
                return
            body = message.get("body", b"")
            total += len(body)
            if total > MAX_BODY_BYTES:
                await _error(413, _CLOSE)(scope, receive, send)
                return
            chunks.append(body)
            if not message.get("more_body", False):
                break
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()

        await self._app(scope, replay, send)

    def _check_headers(self, scope: Scope) -> Response | None:
        hosts = _header_values(scope, b"host")
        if len(hosts) != 1 or hosts[0].lower() not in self._hosts:
            return _error(400, _CLOSE)
        lengths = _header_values(scope, b"content-length")
        if len(lengths) > 1 or (lengths and not (lengths[0].isascii() and lengths[0].isdigit())):
            return _error(400, _CLOSE)
        if scope["method"] != "POST":
            return None
        origins = _header_values(scope, b"origin")
        if len(origins) > 1 or (origins and origins[0].lower() not in self._origins):
            return _error(403, _CLOSE)
        sites = _header_values(scope, b"sec-fetch-site")
        if len(sites) > 1 or (sites and sites[0].strip().lower() not in _SAFE_FETCH_SITES):
            return _error(403, _CLOSE)
        if lengths and (len(lengths[0]) > _MAX_LENGTH_DIGITS or int(lengths[0]) > MAX_BODY_BYTES):
            return _error(413, _CLOSE)
        if not _is_json_content_type(_header_values(scope, b"content-type")):
            return _error(415, _CLOSE)
        return None


# --------------------------------------------------------------------------- application


def _index_html() -> str:
    return resources.files("regex_change").joinpath("static/index.html").read_text("utf-8")


#: The only files served under ``/static/`` (relative path -> Content-Type). This is an
#: allowlist, not a directory mapping: any other path, including traversal attempts, is 404.
STATIC_ASSETS: Final[Mapping[str, str]] = {
    "img/favicon.svg": "image/svg+xml",
    "css/tokens.css": "text/css",
    "css/app.css": "text/css",
    "js/theme-init.js": "text/javascript",
    "js/app.js": "text/javascript",
    "js/api.js": "text/javascript",
    "js/dom.js": "text/javascript",
    "js/examples.js": "text/javascript",
    "js/format.js": "text/javascript",
    "js/graph-logic.js": "text/javascript",
    "js/logic.js": "text/javascript",
    "js/shared.js": "text/javascript",
    "js/store.js": "text/javascript",
    "js/theme.js": "text/javascript",
    "js/trace-logic.js": "text/javascript",
    "js/view/automata.js": "text/javascript",
    "js/view/band.js": "text/javascript",
    "js/view/dialogs.js": "text/javascript",
    "js/view/diff.js": "text/javascript",
    "js/view/fields.js": "text/javascript",
    "js/view/menu.js": "text/javascript",
    "js/view/metrics.js": "text/javascript",
    "js/view/tabs.js": "text/javascript",
    "js/view/toast.js": "text/javascript",
    "js/view/trace.js": "text/javascript",
}


def _read_static(relative: str) -> bytes:
    node = resources.files("regex_change").joinpath("static")
    for part in relative.split("/"):
        node = node.joinpath(part)
    return node.read_bytes()


def _dialect_payload() -> dict[str, object]:
    limits = report_limits()
    limits.update(
        {
            "http_body_bytes": MAX_BODY_BYTES,
            "worker_timeout_seconds": WORKER_TIMEOUT_SECONDS,
            "concurrent_workers": MAX_ACTIVE_WORKERS,
            "case_count": MAX_CASES,
            "case_input_length": MAX_CASE_INPUT_LENGTH,
        }
    )
    return {"schema_version": SCHEMA_VERSION, "dialect": DIALECT, "limits": limits}


def _checked_port(port: object) -> int:
    if type(port) is not int:
        raise TypeError("port must be an int")
    if not 1 <= port <= 65535:
        raise ValueError("port must be in 1..65535")
    return port


def create_app(port: int, public_hosts: Iterable[str] = ()) -> ASGIApp:
    """Build the ASGI application for a server listening on ``127.0.0.1:port``.

    ``port`` is needed for the exact Host/Origin checks. The returned callable is the
    FastAPI app wrapped in the guard; the FastAPI instance is available as
    ``create_app(port).app`` (for ``dependency_overrides`` in tests).

    ``public_hosts`` (``serve --public`` only, D-091) additionally accepts requests whose
    Host is exactly one of those names and browser POSTs whose Origin is ``https://<name>``.
    """
    port = _checked_port(port)
    public = check_public_hosts(public_hosts)
    index = _index_html()
    dialect = canonical_dumps(_dialect_payload())
    api = FastAPI(
        title="regex-change",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @api.exception_handler(StarletteHTTPException)
    async def _on_http(request: Request, exc: StarletteHTTPException) -> Response:
        allow = (exc.headers or {}).get("Allow")
        return _error(exc.status_code, {"Allow": allow} if allow else None)

    @api.exception_handler(Exception)
    async def _on_exception(request: Request, exc: Exception) -> Response:
        log_fault(exc)
        return _error(500)

    @api.get("/")
    async def index_page() -> Response:
        return HTMLResponse(index)

    def add_static(relative: str, media_type: str) -> None:
        body = _read_static(relative)  # read once at startup; nothing is read per request

        async def static_asset() -> Response:
            return Response(content=body, media_type=media_type)

        api.get(f"/static/{relative}")(static_asset)

    for relative, media_type in STATIC_ASSETS.items():
        add_static(relative, media_type)

    # Browsers ask for /favicon.ico regardless of the <link rel="icon">; answer with the
    # same SVG (200, no redirect) so the console shows no 404.
    favicon = _read_static("img/favicon.svg")

    @api.get("/favicon.ico")
    async def favicon_ico() -> Response:
        return Response(content=favicon, media_type="image/svg+xml")

    @api.get("/api/dialect")
    async def dialect_info() -> Response:
        return Response(content=dialect, media_type=_JSON)

    async def handle(
        request: Request, runner: Runner, job: str, model: type[BaseModel]
    ) -> Response:
        parsed = _parse_request(await request.body(), model)
        if isinstance(parsed, Response):
            return parsed
        return await _dispatch(runner, job, parsed)

    @api.post("/api/compare")
    async def compare(request: Request, runner: Annotated[Runner, Depends(get_runner)]) -> Response:
        return await handle(request, runner, "compare", CompareRequest)

    @api.post("/api/trace")
    async def trace(request: Request, runner: Annotated[Runner, Depends(get_runner)]) -> Response:
        return await handle(request, runner, "trace", TraceRequest)

    @api.post("/api/export")
    async def export(request: Request, runner: Annotated[Runner, Depends(get_runner)]) -> Response:
        return await handle(request, runner, "export", CompareRequest)

    return _GuardedApp(api, port, public)


class _GuardedApp(_Guard):
    """The guard plus a handle on the wrapped FastAPI app."""

    def __init__(self, app: FastAPI, port: int, public_hosts: tuple[str, ...] = ()) -> None:
        super().__init__(app, port, public_hosts)
        self.app = app


# --------------------------------------------------------------------------- server


def bind_socket(port: int, host: str = HOST) -> socket.socket:
    """Open the listening socket on 127.0.0.1 (``OSError`` if the port is unavailable).

    ``host`` may only be :data:`HOST` or :data:`PUBLIC_BIND_HOST` (``serve --public``).

    On Windows ``SO_EXCLUSIVEADDRUSE`` stops another program from binding the same port;
    elsewhere ``SO_REUSEADDR`` only allows rebinding past TIME_WAIT.
    """
    port = _checked_port(port)
    if host not in (HOST, PUBLIC_BIND_HOST):
        raise ValueError("host must be 127.0.0.1 or 0.0.0.0")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
    except BaseException:
        sock.close()
        raise
    return sock


def _interrupt(signum: int, frame: FrameType | None) -> None:
    raise KeyboardInterrupt


class _NoTraceback(logging.Filter):
    """Strip exception and stack information from log records (message text only)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


class _SafeStderrHandler(logging.Handler):
    """Root handler: never prints tracebacks; only uvicorn's own fixed messages are shown.

    Records of any other logger (asyncio, h11, ...) can embed request data in their
    message or arguments, so only the logger name and level are written for them.
    """

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.WARNING:
            return
        try:
            if record.name.split(".")[0] in ("uvicorn", "starlette", "fastapi"):
                text = record.getMessage().strip()
            else:
                text = "details suppressed"
            sys.stderr.write(f"{record.name} {record.levelname}: {text}\n")
        except Exception:  # noqa: BLE001, S110 - logging must never raise
            pass


_QUIET_LOGGERS: Final = ("uvicorn", "uvicorn.error", "uvicorn.asgi", "starlette", "fastapi")


class _HeaderTimeoutProtocol(H11Protocol):
    """uvicorn's h11 protocol that drops connections stalling before request headers.

    uvicorn only times out idle connections after a completed response (keep-alive), so
    a client that connects and sends nothing, or a partial request head, would hold a
    connection slot forever; MAX_CONNECTIONS of them lock everyone else out with 503. A
    timer armed at connect time (and again when data arrives on an idle keep-alive
    connection) closes the connection unless a complete request head has been parsed
    within :data:`HEADER_TIMEOUT_SECONDS` (read when armed). Slow-drip sends do not reset it.
    """

    _head_timer: asyncio.TimerHandle | None = None

    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self._arm_head_timer()

    def data_received(self, data: bytes) -> None:
        if self._head_timer is None and (self.cycle is None or self.cycle.response_complete):
            self._arm_head_timer()
        super().data_received(data)

    def handle_events(self) -> None:
        before = self.cycle
        super().handle_events()
        if self.cycle is not before:  # a request head was parsed
            self._cancel_head_timer()

    def connection_lost(self, exc: Exception | None) -> None:
        self._cancel_head_timer()
        super().connection_lost(exc)

    def _arm_head_timer(self) -> None:
        self._head_timer = self.loop.call_later(HEADER_TIMEOUT_SECONDS, self._head_timeout)

    def _cancel_head_timer(self) -> None:
        if self._head_timer is not None:
            self._head_timer.cancel()
            self._head_timer = None

    def _head_timeout(self) -> None:
        self._head_timer = None
        if not self.transport.is_closing():
            self.transport.close()


def configure_logging() -> None:
    """Disable the access log and keep request text and tracebacks out of log output.

    Idempotent. uvicorn/starlette/fastapi records lose exception and stack information;
    the root logger gets a handler that prints only fixed uvicorn messages (so asyncio or
    h11 records cannot echo request data through logging's last-resort handler).
    """
    logging.getLogger("uvicorn.access").disabled = True
    for name in _QUIET_LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, _NoTraceback) for f in logger.filters):
            logger.addFilter(_NoTraceback())
    root = logging.getLogger()
    if not any(isinstance(h, _SafeStderrHandler) for h in root.handlers):
        root.addHandler(_SafeStderrHandler(logging.WARNING))


def server_config(port: int, public_hosts: Iterable[str] = ()) -> uvicorn.Config:
    """The uvicorn configuration used by :func:`run_server` (also used by tests)."""
    return uvicorn.Config(
        create_app(port, public_hosts),
        host=HOST,
        port=port,
        loop="asyncio",
        http=_HeaderTimeoutProtocol,
        ws="none",
        lifespan="off",
        interface="asgi3",
        log_config=None,
        log_level="warning",
        access_log=False,
        server_header=False,
        proxy_headers=False,
        limit_concurrency=MAX_CONNECTIONS,
        timeout_keep_alive=KEEP_ALIVE_SECONDS,
        timeout_graceful_shutdown=10,
    )


def run_server(sock: socket.socket, port: int, public_hosts: Iterable[str] = ()) -> None:
    """Serve on ``sock`` until stopped; a stop signal ends with ``KeyboardInterrupt``.

    uvicorn handles Ctrl-C (and SIGTERM / Ctrl-Break) by shutting down gracefully and then
    re-raising the signal; SIGTERM and SIGBREAK are mapped to ``KeyboardInterrupt`` so the
    caller sees one clean way to stop.
    """
    configure_logging()
    server = uvicorn.Server(server_config(port, public_hosts))
    extra = [signal.SIGTERM]
    if sys.platform == "win32":
        extra.append(signal.SIGBREAK)
    previous = {sig: signal.signal(sig, _interrupt) for sig in extra}
    try:
        server.run(sockets=[sock])
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        sock.close()
