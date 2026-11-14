"""Bounded analysis worker for the HTTP adapter (FR-013 LIMIT-01, NFR-002, NFR-005, ISS-007).

Every compare, trace and export request of the web adapter runs in a separate child
process so that automata construction never blocks the server's event loop and a request
that outlives its budget can be stopped from outside (the in-process 2 second deadline of
:mod:`regex_change.analysis.budget` is cooperative; this is the hard outer bound).

Design
------
- Process model: :mod:`multiprocessing` with the ``"spawn"`` start method on every
  platform (Windows compatible; no fork-only assumptions). The child entry point
  :func:`_child_main` and the job function :func:`execute_job` are module level so they
  can be pickled by reference. The child imports only the analysis core, never the web
  stack. Programs that start workers need the usual ``if __name__ == "__main__":`` guard
  (``python -m regex_change`` has one).
- Single active worker: one process-wide :data:`SLOT` lock is taken without waiting.
  If another job holds it, :func:`run_job` raises :class:`WorkerBusy` immediately (the
  HTTP layer answers 429); nothing is queued.
- Hard timeout: :data:`WORKER_TIMEOUT_SECONDS` (5 seconds of wall-clock time from process
  start, LANGUAGE_SPEC budgets). When it passes without a result the child is stopped
  with ``terminate()``, joined for at most :data:`JOIN_GRACE_SECONDS`, then ``kill()``-ed
  and joined again; a child that is still alive after that raises :class:`WorkerFailure`
  (never a verdict). The slot is released by ``run_job``'s ``finally`` after the stop
  attempt; if a child survives ``kill()`` the failure is reported as WorkerFailure and the
  slot is released anyway (D-065). Only after this cleanup does :func:`run_job` return a
  :data:`TIMEOUT_REASON` ("worker timeout") INCONCLUSIVE payload, so a timeout is never
  reported as a verdict.
- Results cross the process boundary as plain JSON-compatible dicts built by the shared
  builders of :mod:`regex_change.analysis.report` / :mod:`regex_change.analysis.cases`
  (canonical report dict, ``invalid_payload``, ``trace_payload``, bundle dict).
- Failures: an exception inside the child is replaced by a bare ``("error", None)``
  marker (no exception text or traceback crosses the boundary); a child that exits
  without a result (crash, non-zero exit) is likewise an internal failure. Both raise
  :class:`WorkerFailure`, whose message is the fixed text ``"internal error"``.
- No leftovers: the child is a daemon process, the result pipe is closed on every path
  and the process is always joined (and killed if needed) before :func:`run_job` returns
  or raises.

The ``timeout`` and ``target`` parameters of :func:`run_job` exist for tests only: the
timeout can only be lowered, never raised above :data:`WORKER_TIMEOUT_SECONDS`, and the
web adapter never passes either, so neither is reachable from HTTP.
"""

from __future__ import annotations

import multiprocessing
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from multiprocessing.connection import wait
from typing import Any, Final, Literal, cast

from .analysis.budget import Budget, BudgetExceeded
from .analysis.cases import build_bundle
from .analysis.compare import InvalidPatternsError, analyze_patterns
from .analysis.graphs import DIAGRAM_EDGE_LIMIT, DIAGRAM_STATE_LIMIT
from .analysis.report import (
    ComparisonReport,
    Direction,
    Metrics,
    SideMetrics,
    diagnostic_dict,
    invalid_payload,
    trace_payload,
)
from .automata import (
    MAX_TRACE_LENGTH,
    TraceInputError,
    check_trace_input,
    compile_pattern,
    minimize,
    trace,
)
from .language import (
    MAX_GROUP_DEPTH,
    MAX_PATTERN_LENGTH,
    MAX_REPEAT_BOUND,
    Diagnostic,
    PatternError,
    parse,
)

__all__ = [
    "JOB_FIELDS",
    "JOIN_GRACE_SECONDS",
    "MAX_ACTIVE_WORKERS",
    "SLOT",
    "TIMEOUT_REASON",
    "WORKER_TIMEOUT_SECONDS",
    "Job",
    "Outcome",
    "OutcomeKind",
    "WorkerBusy",
    "WorkerFailure",
    "execute_job",
    "log_fault",
    "report_limits",
    "run_job",
    "timeout_payload",
]

WORKER_TIMEOUT_SECONDS: Final = 5.0
JOIN_GRACE_SECONDS: Final = 1.0
MAX_ACTIVE_WORKERS: Final = 1
TIMEOUT_REASON: Final = "worker timeout"

Job = Literal["compare", "trace", "export"]
OutcomeKind = Literal["report", "invalid", "trace", "bundle"]

#: Exact string fields of each job (the HTTP request models use the same names).
JOB_FIELDS: Final[Mapping[str, tuple[str, ...]]] = {
    "compare": ("old", "new"),
    "export": ("old", "new"),
    "trace": ("pattern", "input"),
}

_OUTCOME_KINDS: Final = frozenset(("report", "invalid", "trace", "bundle"))
_INTERNAL: Final = "internal error"

#: Process-wide single-worker slot (NFR-002: at most one active worker).
SLOT: Final = threading.Lock()

_CONTEXT: Final = multiprocessing.get_context("spawn")

#: A pipe end: ``Connection`` on POSIX, ``PipeConnection`` on Windows (typeshed splits them).
_Conn = Any

Target = Callable[[str, dict[str, str]], tuple[str, dict[str, object]]]


class WorkerBusy(Exception):
    """Another analysis is running; the caller must not queue (HTTP 429)."""

    def __init__(self) -> None:
        super().__init__("worker busy")


def log_fault(exc: BaseException) -> None:
    """Write one fixed-text stderr line naming only the exception class (D-064).

    Never the message, arguments, traceback or request data; never raises.
    """
    try:
        sys.stderr.write(f"request failed: {type(exc).__name__}\n")
    except Exception:  # noqa: BLE001, S110 - logging must never raise
        pass


class WorkerFailure(Exception):
    """The worker failed or crashed; the message is always the fixed ``internal error``.

    Creating one writes the one-line ``request failed: WorkerFailure`` fault note (D-064).
    """

    def __init__(self) -> None:
        super().__init__(_INTERNAL)
        log_fault(self)


@dataclass(frozen=True, slots=True)
class Outcome:
    """A finished job: ``kind`` names the payload shape, ``timed_out`` marks a hard stop.

    - ``report``: canonical ComparisonReport dict (COMPLETE or INCONCLUSIVE).
    - ``invalid``: the INVALID error object (pattern/input diagnostics).
    - ``trace``: the trace result object.
    - ``bundle``: the case bundle dict (export of a COMPLETE comparison only).
    """

    kind: OutcomeKind
    payload: dict[str, object]
    timed_out: bool = False


# --------------------------------------------------------------------------- job bodies


def report_limits() -> dict[str, object]:
    """The ``limits`` object of a ComparisonReport, built from the public constants."""
    budget = Budget()
    return {
        "pattern_length": MAX_PATTERN_LENGTH,
        "group_depth": MAX_GROUP_DEPTH,
        "repeat_bound": MAX_REPEAT_BOUND,
        "nfa_states": budget.limits["nfa_states"],
        "dfa_states": budget.limits["dfa_states"],
        "product_pairs": budget.limits["product_pairs"],
        "deadline_seconds": budget.deadline_seconds,
        "diagram_states": DIAGRAM_STATE_LIMIT,
        "diagram_edges": DIAGRAM_EDGE_LIMIT,
        "trace_length": MAX_TRACE_LENGTH,
    }


def timeout_payload(job: Job, fields: Mapping[str, str]) -> Outcome:
    """The INCONCLUSIVE result for a job stopped by the hard timeout (no claim at all)."""
    if job == "trace":
        payload = trace_payload(
            status="INCONCLUSIVE",
            accepted=None,
            states=None,
            input_length=len(fields["input"]),
            reason=TIMEOUT_REASON,
        )
        return Outcome("trace", payload, timed_out=True)
    unknown = Direction(complete=False, witness=None)
    report = ComparisonReport.inconclusive(
        unknown,
        unknown,
        Metrics(SideMetrics(), SideMetrics(), visited_pairs=0, partial=True),
        TIMEOUT_REASON,
        limits=report_limits(),
    )
    return Outcome("report", report.to_dict(), timed_out=True)


def _compare_or_export(job: str, old: str, new: str) -> tuple[str, dict[str, object]]:
    try:
        analysis = analyze_patterns(old, new)
    except InvalidPatternsError as exc:
        return "invalid", invalid_payload(exc.diagnostics)
    report = analysis.report
    if job == "export" and report.status == "COMPLETE":
        return "bundle", build_bundle(analysis, old=old, new=new)
    return "report", report.to_dict()


def _trace(pattern: str, text: str) -> tuple[str, dict[str, object]]:
    """Same checks, order and payloads as ``regex-change trace --json`` (D-048)."""
    diagnostics: list[Diagnostic | Mapping[str, object]] = []
    try:
        parse(pattern)
    except PatternError as exc:
        diagnostics.extend(d.with_side("pattern") for d in exc.diagnostics)
    try:
        check_trace_input(text)
    except TraceInputError as exc:
        diagnostics.append(diagnostic_dict(exc.code, exc.message, "input", exc.start, exc.end))
    if diagnostics:
        return "invalid", invalid_payload(diagnostics)
    budget = Budget()
    try:
        compiled = compile_pattern(pattern, budget)
        minimized = minimize(compiled.dfa, budget).minimized
    except BudgetExceeded as exc:
        payload = trace_payload(
            status="INCONCLUSIVE",
            accepted=None,
            states=None,
            input_length=len(text),
            reason=f"{exc.message}; no trace result is claimed",
        )
        return "trace", payload
    result = trace(minimized, text)
    payload = trace_payload(
        status="COMPLETE",
        accepted=result.accepted,
        states=result.states,
        input_length=len(text),
        reason=None,
    )
    return "trace", payload


def execute_job(job: str, fields: dict[str, str]) -> tuple[str, dict[str, object]]:
    """Run one job in the current process and return ``(kind, payload)``.

    This is the default worker target; it is public so tests can compare the worker
    result with an in-process run.
    """
    if job == "compare" or job == "export":
        return _compare_or_export(job, fields["old"], fields["new"])
    if job == "trace":
        return _trace(fields["pattern"], fields["input"])
    raise ValueError("unknown job")


# --------------------------------------------------------------------------- process control


def _child_main(conn: _Conn, target: Target, job: str, fields: dict[str, str]) -> None:
    """Child entry point: send ``(kind, payload)`` or a bare error marker, then exit."""
    try:
        try:
            kind, payload = target(job, fields)
            message: tuple[str, dict[str, object] | None] = (kind, payload)
        except BaseException:  # noqa: BLE001 - nothing but a marker may cross the boundary
            message = ("error", None)
        conn.send(message)
    finally:
        conn.close()


def _stop(process: multiprocessing.process.BaseProcess) -> None:
    """terminate -> bounded join -> kill -> bounded join (no zombie or orphan is left).

    For a child that already exited this only reaps it (``join`` returns at once).
    """
    if process.is_alive():
        process.terminate()
    process.join(JOIN_GRACE_SECONDS)
    if process.is_alive():
        process.kill()
        process.join(JOIN_GRACE_SECONDS)
        if process.is_alive():  # never report success while a child may still run
            raise WorkerFailure


def _check_request(job: object, fields: object) -> tuple[Job, dict[str, str]]:
    if not isinstance(job, str) or job not in JOB_FIELDS:
        raise ValueError("unknown job")
    expected = JOB_FIELDS[job]
    if not isinstance(fields, Mapping) or tuple(sorted(fields)) != tuple(sorted(expected)):
        raise ValueError("job fields do not match")
    values = {name: fields[name] for name in expected}
    if any(type(value) is not str for value in values.values()):
        raise TypeError("job fields must be str")
    checked = cast(Job, job)
    return checked, values


def _checked_timeout(timeout: object) -> float:
    if isinstance(timeout, bool) or not isinstance(timeout, int | float):
        raise TypeError("timeout must be a number")
    if not 0 < timeout <= WORKER_TIMEOUT_SECONDS:
        raise ValueError(f"timeout must be in (0, {WORKER_TIMEOUT_SECONDS}]")
    return float(timeout)


def _receive(
    conn: _Conn, process: multiprocessing.process.BaseProcess, timeout: float
) -> tuple[str, object] | None:
    """Wait for the child's message until ``timeout``; ``None`` means the time ran out.

    Raises :class:`WorkerFailure` when the child ends without a usable message.
    """
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        ready = wait([conn, process.sentinel], remaining)
        if not ready:
            return None
        if conn in ready or conn.poll(0):
            try:
                message = conn.recv()
            except (EOFError, OSError) as exc:
                raise WorkerFailure from exc
            if not isinstance(message, tuple) or len(message) != 2:
                raise WorkerFailure
            kind, payload = message
            if not isinstance(kind, str):
                raise WorkerFailure
            return kind, payload
        # Only the sentinel fired: the child exited without sending anything.
        raise WorkerFailure


def run_job(
    job: str,
    fields: Mapping[str, str],
    *,
    timeout: float = WORKER_TIMEOUT_SECONDS,
    target: Target | None = None,
) -> Outcome:
    """Run ``job`` in a fresh spawn child under the hard timeout (blocking call).

    Raises :class:`WorkerBusy` if a worker is already active, :class:`WorkerFailure`
    for any failure or crash of the child, ``ValueError``/``TypeError`` for a malformed
    call. ``timeout`` (lower only) and ``target`` are test hooks (module docstring).
    """
    checked_job, values = _check_request(job, fields)
    limit = _checked_timeout(timeout)
    if not SLOT.acquire(blocking=False):
        raise WorkerBusy
    try:
        receiver, sender = _CONTEXT.Pipe(duplex=False)
        try:
            try:
                process = _CONTEXT.Process(
                    target=_child_main,
                    args=(
                        sender,
                        target if target is not None else execute_job,
                        checked_job,
                        values,
                    ),
                    name="regex-change-worker",
                    daemon=True,
                )
                process.start()
            finally:
                # The parent must not hold the write end, or a dead child is never noticed.
                sender.close()
            message: tuple[str, object] | None = None
            try:
                message = _receive(receiver, process, limit)
            finally:
                if message is not None:
                    process.join(JOIN_GRACE_SECONDS)  # normal exit right after sending
                _stop(process)
        finally:
            receiver.close()
        if message is None:
            return timeout_payload(checked_job, values)
        kind, payload = message
        if kind not in _OUTCOME_KINDS or not isinstance(payload, dict):
            raise WorkerFailure
        return Outcome(cast(OutcomeKind, kind), payload)
    finally:
        SLOT.release()
