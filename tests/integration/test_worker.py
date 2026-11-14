"""LIMIT-01 (worker part): spawn worker parity, hard timeout, cleanup, busy, crash (T07).

The slow, crashing and failing targets below are module-level functions so the spawn
child can import them by reference. They are injected only through the test-only
``target`` parameter of ``run_job`` (and the timeout is only ever lowered through the
test-only ``timeout`` parameter); the HTTP adapter passes neither.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from regex_change import worker
from regex_change.analysis.cases import build_bundle
from regex_change.analysis.compare import analyze_patterns, compare_patterns
from regex_change.cli import main

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
EXPLOSIVE = "[ab]*a[ab]{11}"  # 2^12 DFA states exceed the 2000-state budget
MARKER = "MARKER-INPUT-<script>"


# --------------------------------------------------------------------------- child targets


def hang(job: str, fields: dict[str, str]) -> tuple[str, dict[str, object]]:
    time.sleep(120)
    return "report", {}  # pragma: no cover - always stopped first


def slow_ok(job: str, fields: dict[str, str]) -> tuple[str, dict[str, object]]:
    time.sleep(2.0)
    return worker.execute_job(job, fields)


def boom(job: str, fields: dict[str, str]) -> tuple[str, dict[str, object]]:
    raise RuntimeError(MARKER + fields.get("old", ""))


def crash(job: str, fields: dict[str, str]) -> tuple[str, dict[str, object]]:
    os._exit(3)


def bad_kind(job: str, fields: dict[str, str]) -> tuple[str, dict[str, object]]:
    return "weird", {}


def bad_payload(job: str, fields: dict[str, str]) -> tuple[str, Any]:
    return "report", ["not", "a", "dict"]


# --------------------------------------------------------------------------- helpers


class RecordingContext:
    """Wraps the spawn context and remembers every started worker process."""

    def __init__(self) -> None:
        self.inner = multiprocessing.get_context("spawn")
        self.processes: list[multiprocessing.process.BaseProcess] = []

    def Pipe(self, duplex: bool = True) -> Any:  # noqa: N802 - mirrors the context API
        return self.inner.Pipe(duplex=duplex)

    def Process(self, **kwargs: Any) -> Any:  # noqa: N802 - mirrors the context API
        process = self.inner.Process(**kwargs)
        self.processes.append(process)
        return process


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> RecordingContext:
    context = RecordingContext()
    monkeypatch.setattr(worker, "_CONTEXT", context)
    return context


@pytest.fixture(autouse=True)
def no_leftovers() -> Iterator[None]:
    yield
    assert not worker.SLOT.locked()
    assert multiprocessing.active_children() == []


def assert_dead(context: RecordingContext) -> None:
    assert len(context.processes) == 1
    process = context.processes[0]
    assert not process.is_alive()
    assert process.exitcode is not None


# --------------------------------------------------------------------------- parity


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: f"{c['old']}->{c['new']}")
def test_compare_matches_in_process(case: dict[str, Any], recorder: RecordingContext) -> None:
    outcome = worker.run_job("compare", {"old": case["old"], "new": case["new"]})
    assert outcome.kind == "report"
    assert not outcome.timed_out
    assert outcome.payload == compare_patterns(case["old"], case["new"]).to_dict()
    assert outcome.payload["relation"] == case["relation"]
    assert_dead(recorder)
    assert recorder.processes[0].exitcode == 0


def test_inconclusive_compare_matches_in_process() -> None:
    outcome = worker.run_job("compare", {"old": EXPLOSIVE, "new": "a"})
    expected = compare_patterns(EXPLOSIVE, "a").to_dict()
    assert outcome.kind == "report"
    assert outcome.payload == expected
    assert outcome.payload["status"] == "INCONCLUSIVE"
    assert outcome.payload["relation"] is None


def test_invalid_patterns_give_sided_invalid_payload() -> None:
    outcome = worker.run_job("compare", {"old": "(", "new": "[z-a]"})
    assert outcome.kind == "invalid"
    assert outcome.payload["status"] == "INVALID"
    sides = [d["side"] for d in outcome.payload["diagnostics"]]  # type: ignore[attr-defined]
    assert sides == ["old", "new"]


def test_export_bundle_matches_build_bundle() -> None:
    outcome = worker.run_job("export", {"old": "a", "new": "b"})
    assert outcome.kind == "bundle"
    assert outcome.payload == build_bundle(analyze_patterns("a", "b"), old="a", new="b")


def test_export_inconclusive_returns_report_not_bundle() -> None:
    outcome = worker.run_job("export", {"old": EXPLOSIVE, "new": "a"})
    assert outcome.kind == "report"
    assert outcome.payload["status"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    ("pattern", "text"),
    [("a+", "aa"), ("a+", ""), ("(", "a"), ("a", "x" * 4097), ("a", chr(233)), ("a", "b")],
)
def test_trace_matches_cli_json(
    pattern: str, text: str, capsys: pytest.CaptureFixture[str]
) -> None:
    outcome = worker.run_job("trace", {"pattern": pattern, "input": text})
    code = main(["trace", "--pattern", pattern, "--input", text, "--json"])
    cli_payload = json.loads(capsys.readouterr().out)
    assert outcome.payload == cli_payload
    assert outcome.kind == ("invalid" if code == 2 else "trace")


def test_trace_budget_is_inconclusive(capsys: pytest.CaptureFixture[str]) -> None:
    outcome = worker.run_job("trace", {"pattern": EXPLOSIVE, "input": "ab"})
    assert outcome.kind == "trace"
    assert outcome.payload["status"] == "INCONCLUSIVE"
    assert outcome.payload["accepted"] is None
    main(["trace", "--pattern", EXPLOSIVE, "--input", "ab", "--json"])
    assert outcome.payload == json.loads(capsys.readouterr().out)


def test_execute_job_rejects_unknown_job() -> None:
    with pytest.raises(ValueError, match="unknown job"):
        worker.execute_job("nope", {})


def test_report_limits_match_comparison_report() -> None:
    assert worker.report_limits() == compare_patterns("a", "a").to_dict()["limits"]


# --------------------------------------------------------------------------- timeout


def test_timeout_stops_child_and_is_inconclusive(recorder: RecordingContext) -> None:
    started = time.monotonic()
    outcome = worker.run_job("compare", {"old": "a", "new": "b"}, timeout=1.0, target=hang)
    elapsed = time.monotonic() - started
    assert 1.0 <= elapsed < 1.0 + 2 * worker.JOIN_GRACE_SECONDS + 2.0
    assert outcome.timed_out
    assert outcome.kind == "report"
    payload = outcome.payload
    assert payload["status"] == "INCONCLUSIVE"
    assert payload["reason"] == worker.TIMEOUT_REASON == "worker timeout"
    for key in ("relation", "equivalent", "old_subset_new", "new_subset_old"):
        assert payload[key] is None
    assert payload["added"] == {"complete": False, "witness": None}
    assert payload["removed"] == {"complete": False, "witness": None}
    assert payload["metrics"]["partial"] is True  # type: ignore[index]
    assert payload["limits"] == worker.report_limits()
    assert_dead(recorder)
    assert recorder.processes[0].exitcode != 0


def test_default_hard_timeout_is_five_seconds(recorder: RecordingContext) -> None:
    assert worker.WORKER_TIMEOUT_SECONDS == 5.0
    started = time.monotonic()
    outcome = worker.run_job("export", {"old": "a", "new": "b"}, target=hang)
    elapsed = time.monotonic() - started
    assert 5.0 <= elapsed < 5.0 + 2 * worker.JOIN_GRACE_SECONDS + 2.0
    assert outcome.timed_out
    assert outcome.kind == "report"
    assert outcome.payload["reason"] == "worker timeout"
    assert_dead(recorder)


def test_trace_timeout_is_inconclusive_trace(recorder: RecordingContext) -> None:
    outcome = worker.run_job("trace", {"pattern": "a", "input": "abc"}, timeout=0.5, target=hang)
    assert outcome.timed_out
    assert outcome.kind == "trace"
    assert outcome.payload["status"] == "INCONCLUSIVE"
    assert outcome.payload["reason"] == "worker timeout"
    assert outcome.payload["accepted"] is None
    assert outcome.payload["states"] is None
    assert outcome.payload["input_length"] == 3
    assert_dead(recorder)


@pytest.mark.parametrize("timeout", [5.01, 6, 1e9, float("inf"), 0, -1, float("nan")])
def test_timeout_cannot_be_raised_or_invalid(timeout: float) -> None:
    with pytest.raises(ValueError, match="timeout"):
        worker.run_job("compare", {"old": "a", "new": "a"}, timeout=timeout)


@pytest.mark.parametrize("timeout", [True, "1", None])
def test_timeout_type_checked(timeout: Any) -> None:
    with pytest.raises(TypeError, match="timeout"):
        worker.run_job("compare", {"old": "a", "new": "a"}, timeout=timeout)


# --------------------------------------------------------------------------- busy


def test_busy_rejected_immediately_without_queueing() -> None:
    results: list[worker.Outcome] = []
    thread = threading.Thread(
        target=lambda: results.append(
            worker.run_job("compare", {"old": "a", "new": "a"}, target=slow_ok)
        )
    )
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not worker.SLOT.locked():
            assert time.monotonic() < deadline
            time.sleep(0.01)
        started = time.monotonic()
        with pytest.raises(worker.WorkerBusy):
            worker.run_job("compare", {"old": "a", "new": "b"})
        assert time.monotonic() - started < 5.0  # AUDIT-9: busy refusal is immediate; tolerant
        assert len(multiprocessing.active_children()) <= worker.MAX_ACTIVE_WORKERS
    finally:
        thread.join(30)
    assert results[0].payload["relation"] == "equivalent"
    assert worker.run_job("compare", {"old": "a", "new": "b"}).payload["relation"] == "changed"


def test_busy_when_slot_is_held() -> None:
    with worker.SLOT:
        with pytest.raises(worker.WorkerBusy, match="busy"):
            worker.run_job("trace", {"pattern": "a", "input": "a"})


# --------------------------------------------------------------------------- failures


def test_exception_in_child_is_sanitized(recorder: RecordingContext) -> None:
    with pytest.raises(worker.WorkerFailure) as info:
        worker.run_job("compare", {"old": "a", "new": "a"}, target=boom)
    assert str(info.value) == "internal error"
    chain = repr(info.value) + repr(info.value.__cause__) + repr(info.value.__context__)
    assert MARKER not in chain
    assert_dead(recorder)


def test_crash_is_internal_error(recorder: RecordingContext) -> None:
    with pytest.raises(worker.WorkerFailure, match="internal error"):
        worker.run_job("compare", {"old": "a", "new": "a"}, target=crash)
    assert_dead(recorder)
    assert recorder.processes[0].exitcode == 3


@pytest.mark.parametrize("target", [bad_kind, bad_payload])
def test_malformed_child_result_is_internal_error(target: Any) -> None:
    with pytest.raises(worker.WorkerFailure):
        worker.run_job("compare", {"old": "a", "new": "a"}, target=target)


def test_failure_before_start_releases_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken(RecordingContext):
        def Process(self, **kwargs: Any) -> Any:  # noqa: N802
            raise OSError("cannot start")

    monkeypatch.setattr(worker, "_CONTEXT", Broken())
    with pytest.raises(OSError, match="cannot start"):
        worker.run_job("compare", {"old": "a", "new": "a"})


@pytest.mark.parametrize(
    ("job", "fields", "error"),
    [
        ("nope", {"old": "a", "new": "b"}, ValueError),
        (1, {"old": "a", "new": "b"}, ValueError),
        ("compare", {"old": "a"}, ValueError),
        ("compare", {"old": "a", "new": "b", "x": "c"}, ValueError),
        ("trace", {"old": "a", "new": "b"}, ValueError),
        ("compare", ["old", "new"], ValueError),
        ("compare", {"old": "a", "new": 1}, TypeError),
    ],
)
def test_malformed_call_rejected(job: Any, fields: Any, error: type[Exception]) -> None:
    with pytest.raises(error):
        worker.run_job(job, fields)


def test_timeout_payload_for_compare_and_export() -> None:
    for job in ("compare", "export"):
        outcome = worker.timeout_payload(job, {"old": "a", "new": "b"})
        assert outcome.kind == "report"
        assert outcome.timed_out
        assert outcome.payload["status"] == "INCONCLUSIVE"
        assert outcome.payload["graphs"] == {"old": None, "new": None}


@pytest.mark.parametrize(
    ("job", "fields"),
    [
        ("compare", {"old": "a", "new": "b"}),
        ("compare", {"old": "(", "new": "a"}),
        ("export", {"old": "a*", "new": "a+"}),
        ("export", {"old": EXPLOSIVE, "new": "a"}),
        ("trace", {"pattern": "a+", "input": "aa"}),
        ("trace", {"pattern": "a", "input": chr(255)}),
        ("trace", {"pattern": EXPLOSIVE, "input": ""}),
    ],
)
def test_execute_job_in_process_matches_worker(job: str, fields: dict[str, str]) -> None:
    kind, payload = worker.execute_job(job, dict(fields))
    outcome = worker.run_job(job, fields)
    assert (outcome.kind, outcome.payload) == (kind, payload)


# --------------------------------------------------------------------------- cleanup honesty


def test_sender_pipe_end_is_closed_when_process_construction_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ends: list[Any] = []

    class Broken(RecordingContext):
        def Pipe(self, duplex: bool = True) -> Any:  # noqa: N802
            receiver, sender = super().Pipe(duplex=duplex)
            ends.extend([receiver, sender])
            return receiver, sender

        def Process(self, **kwargs: Any) -> Any:  # noqa: N802
            raise OSError("cannot construct")

    monkeypatch.setattr(worker, "_CONTEXT", Broken())
    with pytest.raises(OSError, match="cannot construct"):
        worker.run_job("compare", {"old": "a", "new": "a"})
    assert len(ends) == 2
    assert all(end.closed for end in ends)


class FakeProcess:
    """A child that cannot be stopped; records the calls made on it."""

    def __init__(self, dies_on: str | None) -> None:
        self.calls: list[str] = []
        self.dies_on = dies_on
        self.alive = True

    def is_alive(self) -> bool:
        return self.alive

    def terminate(self) -> None:
        self.calls.append("terminate")
        if self.dies_on == "terminate":
            self.alive = False

    def kill(self) -> None:
        self.calls.append("kill")
        if self.dies_on == "kill":
            self.alive = False

    def join(self, timeout: float | None = None) -> None:
        self.calls.append("join")


def test_stop_escalates_to_kill_and_succeeds_when_it_works() -> None:
    fake = FakeProcess(dies_on="kill")
    worker._stop(fake)  # type: ignore[arg-type]
    assert fake.calls == ["terminate", "join", "kill", "join"]


def test_stop_does_not_kill_a_child_that_obeys_terminate() -> None:
    fake = FakeProcess(dies_on="terminate")
    worker._stop(fake)  # type: ignore[arg-type]
    assert fake.calls == ["terminate", "join"]


def test_stop_raises_when_child_survives_kill() -> None:
    fake = FakeProcess(dies_on=None)
    with pytest.raises(worker.WorkerFailure, match="internal error"):
        worker._stop(fake)  # type: ignore[arg-type]
    assert fake.calls == ["terminate", "join", "kill", "join"]


def test_unstoppable_child_is_a_failure_not_a_verdict_and_releases_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Stubborn(RecordingContext):
        def Process(self, **kwargs: Any) -> Any:  # noqa: N802
            real = super().Process(**kwargs)

            class Liar:
                sentinel = property(lambda self: real.sentinel)

                def start(self) -> None:
                    real.start()

                def terminate(self) -> None:
                    real.terminate()

                def kill(self) -> None:
                    real.kill()

                def join(self, timeout: float | None = None) -> None:
                    real.join(timeout)

                def is_alive(self) -> bool:
                    return True  # claims to survive even kill()

            return Liar()

    monkeypatch.setattr(worker, "_CONTEXT", Stubborn())
    monkeypatch.setattr(worker, "JOIN_GRACE_SECONDS", 0.2)
    with pytest.raises(worker.WorkerFailure, match="internal error"):
        worker.run_job("compare", {"old": "a", "new": "b"}, timeout=0.5, target=hang)
    assert not worker.SLOT.locked()


def test_worker_failure_logs_class_name_only(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(worker.WorkerFailure):
        worker.run_job("compare", {"old": "a", "new": "b"}, target=boom)
    err = capsys.readouterr().err
    assert err == "request failed: WorkerFailure\n"
    assert "MARKER" not in err
