"""CLI-01 / EXPORT-01: subprocess exit codes, output safety and file handling (FR-010/011).

``serve`` (T07): argument validation, port-in-use handling and one subprocess smoke run
that starts the real server, reads ``/api/dialect`` and stops it with Ctrl-C/Ctrl-Break.

Subprocess tests run ``sys.executable -m regex_change`` with list argv (never a shell);
in-process tests call ``main(argv)`` directly for the paths that need monkeypatching.
Control and non-ASCII characters are built with ``chr`` so this file stays pure ASCII.
"""

from __future__ import annotations

import dataclasses
import http.client
import importlib.metadata
import io
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from regex_change import cli
from regex_change.analysis.cases import MAX_BUNDLE_BYTES, MAX_CASE_INPUT_LENGTH
from regex_change.analysis.compare import analyze_patterns
from regex_change.analysis.report import Direction
from regex_change.cli import main

BS = chr(92)
EXPLOSIVE = "[ab]*a[ab]{11}"  # 2^12 DFA states exceed the 2000-state budget


@dataclasses.dataclass
class Run:
    code: int
    out: str
    err: str


def run(*args: str, cwd: Path | None = None) -> Run:
    proc = subprocess.run(
        [sys.executable, "-m", "regex_change", *args],
        capture_output=True,
        check=False,
        timeout=120,
        cwd=cwd,
    )
    out = proc.stdout.decode("ascii")  # all CLI output must be ASCII
    err = proc.stderr.decode("ascii")
    assert "Traceback" not in out + err
    return Run(proc.returncode, out.replace("\r\n", "\n"), err.replace("\r\n", "\n"))


def call(capsys: pytest.CaptureFixture[str], *args: str) -> Run:
    code = main(list(args))
    captured = capsys.readouterr()
    assert captured.out.isascii()
    assert captured.err.isascii()
    assert "Traceback" not in captured.out + captured.err
    return Run(code, captured.out, captured.err)


# --------------------------------------------------------------------------- compare


@pytest.mark.parametrize(
    ("old", "new", "code", "relation"),
    [
        ("a|b", "[ab]", 0, "equivalent"),
        ("a", "a|b", 1, "expanded"),
        ("a*", "a+", 1, "narrowed"),
        ("a", "b", 1, "changed"),
    ],
)
def test_compare_exit_codes(old: str, new: str, code: int, relation: str) -> None:
    result = run("compare", "--old", old, "--new", new)
    assert result.code == code
    assert f"relation: {relation}" in result.out
    as_json = run("compare", "--old", old, "--new", new, "--json")
    assert as_json.code == code
    report = json.loads(as_json.out)
    assert report["status"] == "COMPLETE"
    assert report["relation"] == relation
    assert as_json.out.endswith("\n")
    assert as_json.out.count("\n") == 1


def test_compare_invalid_exit_2() -> None:
    result = run("compare", "--old", "(?=a)", "--new", "a")
    assert result.code == 2
    assert result.out == ""
    assert "unsupported_syntax" in result.err
    assert "columns 1-2" in result.err
    assert 'old (as typed): "(?=a)"' in result.err
    as_json = run("compare", "--old", "(?=a)", "--new", "a{4,2}", "--json")
    assert as_json.code == 2
    payload = json.loads(as_json.out)
    assert payload["status"] == "INVALID"
    assert set(payload) == {"schema_version", "dialect", "status", "diagnostics"}
    assert {d["side"] for d in payload["diagnostics"]} == {"old", "new"}


def test_compare_inconclusive_exit_3() -> None:
    result = run("compare", "--old", EXPLOSIVE, "--new", "a")
    assert result.code == 3
    assert "status: INCONCLUSIVE" in result.out
    assert "unknown (search incomplete)" in result.out
    assert "no relation is claimed" in result.out
    as_json = run("compare", "--old", EXPLOSIVE, "--new", "a", "--json")
    assert as_json.code == 3
    report = json.loads(as_json.out)
    assert report["status"] == "INCONCLUSIVE"
    assert report["relation"] is None


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["bogus"],
        ["compare", "--old", "a"],
        ["compare", "--old", "a", "--new", "b", "--extra"],
        ["compare", "--ol", "a", "--new", "b"],
        ["trace", "--pattern", "a"],
        ["export", "--old", "a", "--new", "b"],
        ["check-cases"],
        ["serve", "--port"],
        ["serve", "--port", "0"],
        ["serve", "--port", "65536"],
        ["serve", "--port", "-1"],
        ["serve", "--port", "abc"],
        ["serve", "--port", "80.5"],
        ["serve", "--port", ""],
        ["serve", "--host", "127.0.0.2"],
        ["serve", "--port", "8080", "extra"],
    ],
)
def test_usage_errors_exit_2(argv: list[str]) -> None:
    result = run(*argv)
    assert result.code == 2
    assert "usage:" in result.err
    assert "error:" in result.err


def test_help_exit_0() -> None:
    result = run("--help")
    assert result.code == 0
    assert "compare" in result.out
    assert "serve" in result.out


def test_serve_help_has_no_host_option() -> None:
    result = run("serve", "--help")
    assert result.code == 0
    assert "--port" in result.out
    assert "--host" not in result.out
    assert "127.0.0.1" in result.out


def test_serve_port_out_of_range_message() -> None:
    result = run("serve", "--port", "70000")
    assert result.code == 2
    assert "PORT must be an integer from 1 to 65535" in result.err


def test_serve_port_in_use_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        result = call(capsys, "serve", "--port", str(port))
    assert result.code == 2
    assert f"cannot listen on 127.0.0.1:{port}" in result.err
    assert "serving" not in result.err


def test_serve_stop_and_failure_in_process(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from regex_change import web

    seen: list[tuple[str, int]] = []

    def interrupted(sock: socket.socket, port: int) -> None:
        seen.append((sock.getsockname()[0], port))
        sock.close()
        raise KeyboardInterrupt

    monkeypatch.setattr(web, "run_server", interrupted)
    port = free_port()
    result = call(capsys, "serve", "--port", str(port))
    assert result.code == 0
    assert seen == [("127.0.0.1", port)]
    assert f"serving http://127.0.0.1:{port}/" in result.err
    assert "server stopped" in result.err

    def failing(sock: socket.socket, port: int) -> None:
        sock.close()
        raise SystemExit(1)

    monkeypatch.setattr(web, "run_server", failing)
    result = call(capsys, "serve", "--port", str(free_port()))
    assert result.code == 4
    assert "internal error" in result.err

    def broken(sock: socket.socket, port: int) -> None:
        sock.close()
        raise RuntimeError("SECRET")

    monkeypatch.setattr(web, "run_server", broken)
    result = call(capsys, "serve", "--port", str(free_port()))
    assert result.code == 4
    assert "SECRET" not in result.err


def test_serve_default_port_is_documented() -> None:
    assert cli.DEFAULT_PORT == 8765
    assert "default 8765" in run("serve", "--help").out


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


def test_serve_subprocess_smoke() -> None:
    port = free_port()
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0
    proc = subprocess.Popen(
        [sys.executable, "-m", "regex_change", "serve", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=flags,
    )
    try:
        deadline = time.monotonic() + 30
        dialect: dict[str, Any] | None = None
        while dialect is None:
            assert proc.poll() is None, "server exited early"
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/dialect")
                response = conn.getresponse()
                dialect = json.loads(response.read())
                conn.close()
            except OSError:
                assert time.monotonic() < deadline, "server did not start"
                time.sleep(0.1)
        assert dialect["dialect"] == "ascii-fullmatch-v1"
        assert dialect["limits"]["http_body_bytes"] == 32768
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)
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


def test_empty_string_witness_displayed() -> None:
    result = run("compare", "--old", "a*", "--new", "a+")
    assert 'removed (accepted by old, rejected by new): "" (empty string)' in result.out
    assert "added (accepted by new, rejected by old): none (proved)" in result.out


def test_control_char_witness_escaped() -> None:
    result = run("compare", "--old", "a", "--new", "a|" + BS + "x01")
    assert result.code == 1
    assert '"' + BS + 'x01" (1 char)' in result.out
    assert chr(1) not in result.out
    newline = run("compare", "--old", "a", "--new", "a|" + BS + "n")
    assert '"' + BS + 'n" (1 char)' in newline.out
    report = json.loads(run("compare", "--old", "a", "--new", "a|" + BS + "x01", "--json").out)
    assert report["added"]["witness"] == chr(1)


def test_html_pattern_printed_as_plain_text() -> None:
    html = "<script>alert(1)</script>"
    result = run("compare", "--old", html, "--new", "<b>")
    assert result.code == 1
    assert f'old pattern: "{html}"' in result.out
    assert "&lt;" not in result.out


def test_shell_metacharacters_are_data(tmp_path: Path) -> None:
    marker = tmp_path / "pwned"
    literal = 'x; touch pwned `id` "q" & | > out'
    result = run("compare", "--old", literal, "--new", literal, cwd=tmp_path)
    assert result.code == 0, result.err
    assert "old pattern: " + '"' + literal.replace('"', BS + '"') + '"' in result.out
    dollar = "$(touch pwned)"
    invalid = run("compare", "--old", dollar, "--new", "a", cwd=tmp_path)
    assert invalid.code == 2
    assert "unsupported_syntax" in invalid.err
    assert '"$(touch pwned)"' in invalid.err
    assert not marker.exists()
    assert not (tmp_path / "out").exists()
    assert sorted(os.listdir(tmp_path)) == []


def test_values_starting_with_dash_and_empty_patterns() -> None:
    result = run("compare", "--old=-a", "--new=")
    assert result.code == 1
    assert 'old pattern: "-a"' in result.out
    assert 'new pattern: "" (empty string)' in result.out


# --------------------------------------------------------------------------- output files


def test_compare_output_matches_stdout_and_refuses_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "report.json"
    stdout = run("compare", "--old", "a", "--new", "b", "--json").out
    first = run("compare", "--old", "a", "--new", "b", "--json", "--output", str(target))
    assert first.code == 1
    assert first.out == ""
    assert "wrote report" in first.err
    assert target.read_bytes() == stdout.encode("ascii")
    again = run("compare", "--old", "a", "--new", "a", "--output", str(target))
    assert again.code == 2
    assert "already exists" in again.err
    assert "--force" in again.err
    assert target.read_bytes() == stdout.encode("ascii")
    forced = run("compare", "--old", "a", "--new", "a", "--output", str(target), "--force")
    assert forced.code == 0
    text = target.read_bytes().decode("ascii")
    assert text == run("compare", "--old", "a", "--new", "a").out
    assert "\r" not in text
    assert sorted(p.name for p in tmp_path.iterdir()) == ["report.json"]


def test_directory_output_rejected(tmp_path: Path) -> None:
    for extra in ([], ["--force"]):
        result = run("compare", "--old", "a", "--new", "b", "--output", str(tmp_path), *extra)
        assert result.code == 2
        assert "is a directory" in result.err
        export = run("export", "--old", "a", "--new", "b", "--output", str(tmp_path), *extra)
        assert export.code == 2
        assert "is a directory" in export.err


def test_output_in_missing_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = str(tmp_path / "missing" / "r.txt")
    plain = call(capsys, "compare", "--old", "a", "--new", "b", "--output", target)
    assert plain.code == 2
    assert "cannot create" in plain.err
    forced = call(capsys, "compare", "--old", "a", "--new", "b", "--output", target, "--force")
    assert forced.code == 2
    assert "cannot write next to" in forced.err
    empty = call(capsys, "compare", "--old", "a", "--new", "b", "--output", "")
    assert empty.code == 2
    assert "empty" in empty.err


def test_invalid_patterns_write_no_file(tmp_path: Path) -> None:
    target = tmp_path / "r.json"
    result = run("compare", "--old", "(", "--new", "a", "--json", "--output", str(target))
    assert result.code == 2
    assert not target.exists()
    assert json.loads(result.out)["status"] == "INVALID"


def test_forced_replace_failure_cleans_up(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "r.txt"
    target.write_text("keep", encoding="ascii")

    def refuse(src: str, dst: str) -> None:
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(os, "replace", refuse)
    result = call(capsys, "compare", "--old", "a", "--new", "b", "--output", str(target), "--force")
    assert result.code == 2
    assert "cannot replace" in result.err
    assert target.read_text(encoding="ascii") == "keep"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r.txt"]


def test_exclusive_create_race_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "r.txt"
    real_check = cli._check_target
    calls = {"n": 0}

    def check_then_create(path: str, force: bool) -> None:
        real_check(path, force)
        calls["n"] += 1
        if calls["n"] == 2:  # second check happens right before the exclusive open
            target.write_text("other", encoding="ascii")

    monkeypatch.setattr(cli, "_check_target", check_then_create)
    result = call(capsys, "compare", "--old", "a", "--new", "b", "--output", str(target))
    assert result.code == 2
    assert "already exists" in result.err
    assert target.read_text(encoding="ascii") == "other"


# --------------------------------------------------------------------------- trace


def test_trace_accept_reject_and_json() -> None:
    accepted = run("trace", "--pattern", "ab*", "--input", "abb")
    assert accepted.code == 0
    assert "result: accepted" in accepted.out
    assert '"abb" (3 chars)' in accepted.out
    rejected = run("trace", "--pattern", "ab*", "--input", "ba")
    assert rejected.code == 0
    assert "result: rejected" in rejected.out
    payload = json.loads(run("trace", "--pattern", "ab*", "--input", "abb", "--json").out)
    assert payload == {
        "schema_version": "1.0",
        "dialect": "ascii-fullmatch-v1",
        "status": "COMPLETE",
        "pattern_valid": True,
        "accepted": True,
        "states": payload["states"],
        "input_length": 3,
        "reason": None,
    }
    assert len(payload["states"]) == 4
    assert all(type(s) is int for s in payload["states"])


def test_trace_empty_and_control_input(capsys: pytest.CaptureFixture[str]) -> None:
    empty = call(capsys, "trace", "--pattern", "a*", "--input=")
    assert empty.code == 0
    assert 'input: "" (empty string)' in empty.out
    assert "result: accepted" in empty.out
    control = call(capsys, "trace", "--pattern", "." + BS + "t", "--input", "a" + chr(9))
    assert control.code == 0
    assert '"a' + BS + 't" (2 chars)' in control.out


def test_trace_invalid_input_exit_2() -> None:
    long_input = run("trace", "--pattern", "a*", "--input", "a" * (MAX_CASE_INPUT_LENGTH + 1))
    assert long_input.code == 2
    assert "trace_input_too_long" in long_input.err
    assert 'input (as typed): "' + "a" * 300 + '..."' in long_input.err
    assert "a" * 301 not in long_input.err
    non_ascii = run("trace", "--pattern", "a", "--input", "a" + chr(233), "--json")
    assert non_ascii.code == 2
    payload = json.loads(non_ascii.out)
    assert payload["status"] == "INVALID"
    assert payload["diagnostics"] == [
        {
            "code": "non_ascii_input",
            "message": "non-ASCII character U+00E9 at position 1 is not supported",
            "side": "input",
            "start": 1,
            "end": 2,
        }
    ]
    both = run("trace", "--pattern", "(?i)a", "--input", chr(233), "--json")
    assert {d["side"] for d in json.loads(both.out)["diagnostics"]} == {"pattern", "input"}
    text = run("trace", "--pattern", "a{2,1}", "--input", "a")
    assert text.code == 2
    assert "pattern (as typed)" in text.err
    assert "invalid_bound" in text.err


def test_trace_at_input_limit_ok(capsys: pytest.CaptureFixture[str]) -> None:
    result = call(capsys, "trace", "--pattern", "a*", "--input", "a" * MAX_CASE_INPUT_LENGTH)
    assert result.code == 0
    assert "result: accepted" in result.out


def test_trace_limit_exit_3() -> None:
    result = run("trace", "--pattern", EXPLOSIVE, "--input", "a")
    assert result.code == 3
    assert "status: INCONCLUSIVE" in result.out
    assert "no trace result is claimed" in result.out
    as_json = run("trace", "--pattern", EXPLOSIVE, "--input", "a", "--json")
    assert as_json.code == 3
    payload = json.loads(as_json.out)
    assert payload["status"] == "INCONCLUSIVE"
    assert payload["accepted"] is None
    assert payload["states"] is None
    assert "DFA state budget" in payload["reason"]


# --------------------------------------------------------------------------- export / check


def test_export_and_check_round_trip(tmp_path: Path) -> None:
    bundle = tmp_path / "b.json"
    exported = run("export", "--old", "a*", "--new", "a+", "--output", str(bundle))
    assert exported.code == 0, exported.err
    assert "not independent proof" in exported.out
    data = json.loads(bundle.read_bytes().decode("ascii"))
    assert data["cases"][0] == {
        "input": "",
        "old_accepts": True,
        "new_accepts": False,
        "origin": "model:removed_witness",
    }
    checked = run("check-cases", str(bundle))
    assert checked.code == 0
    assert "result: all" in checked.out
    again = run("export", "--old", "a", "--new", "b", "--output", str(bundle))
    assert again.code == 2
    assert "already exists" in again.err
    assert json.loads(bundle.read_bytes()) == data
    forced = run("export", "--old", "a", "--new", "b", "--output", str(bundle), "--force")
    assert forced.code == 0
    assert json.loads(bundle.read_bytes())["new"] == "b"


def test_check_tampered_exit_1(tmp_path: Path) -> None:
    bundle = tmp_path / "b.json"
    assert run("export", "--old", "a", "--new", "a|b", "--output", str(bundle)).code == 0
    data = json.loads(bundle.read_bytes())
    data["cases"][0]["old_accepts"] = True
    bundle.write_bytes(json.dumps(data).encode("ascii"))
    result = run("check-cases", str(bundle))
    assert result.code == 1
    assert 'mismatch: case 1 [model:added_witness] input "b"' in result.out
    assert "expected old accepts" in result.out
    assert "actual old rejects" in result.out
    assert "1 of " in result.out


def test_check_malformed_exit_2(tmp_path: Path) -> None:
    bundle = tmp_path / "bad.json"
    bundle.write_bytes(b'{"schema_version": "1.0", "schema_version": "1.0"}')
    result = run("check-cases", str(bundle))
    assert result.code == 2
    assert "[duplicate_key]" in result.err
    missing = run("check-cases", str(tmp_path / "nope.json"))
    assert missing.code == 2
    assert "cannot read" in missing.err
    directory = run("check-cases", str(tmp_path))
    assert directory.code == 2
    assert "is a directory" in directory.err


def test_check_invalid_pattern_and_limit(tmp_path: Path) -> None:
    def bundle(old: str, new: str) -> str:
        path = tmp_path / f"b{len(list(tmp_path.iterdir()))}.json"
        payload = {
            "schema_version": "1.0",
            "dialect": "ascii-fullmatch-v1",
            "old": old,
            "new": new,
            "cases": [],
        }
        path.write_bytes(json.dumps(payload).encode("ascii"))
        return str(path)

    invalid = run("check-cases", bundle("^a$", "a"))
    assert invalid.code == 2
    assert "unsupported_syntax" in invalid.err
    assert 'old (as typed): "^a$"' in invalid.err
    limit = run("check-cases", bundle(EXPLOSIVE, "a"))
    assert limit.code == 3
    assert "no result is claimed" in limit.err
    empty = run("check-cases", bundle("a", "b"))
    assert empty.code == 0
    assert "all 0 case(s) match" in empty.out


def test_check_oversized_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (MAX_BUNDLE_BYTES + 10))
    result = call(capsys, "check-cases", str(big))
    assert result.code == 2
    assert "[too_large]" in result.err


def test_export_inconclusive_writes_nothing(tmp_path: Path) -> None:
    target = tmp_path / "b.json"
    result = run("export", "--old", EXPLOSIVE, "--new", "a", "--output", str(target))
    assert result.code == 3
    assert "INCONCLUSIVE" in result.err
    assert "no bundle was written" in result.err
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def test_export_invalid_exit_2(tmp_path: Path) -> None:
    target = tmp_path / "b.json"
    result = run("export", "--old", "(?i)a", "--new", "a", "--output", str(target))
    assert result.code == 2
    assert "unsupported_syntax" in result.err
    assert not target.exists()


def test_export_oversized_witness_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis = analyze_patterns("a", "a|b")
    long_witness = "b" * (MAX_CASE_INPUT_LENGTH + 5)
    report = dataclasses.replace(analysis.report, added=Direction(True, long_witness))
    patched = dataclasses.replace(analysis, report=report)
    monkeypatch.setattr(cli, "analyze_patterns", lambda old, new: patched)
    target = tmp_path / "b.json"
    result = call(capsys, "export", "--old", "a", "--new", "a|b", "--output", str(target))
    assert result.code == 0
    assert f"the added witness has {len(long_witness)} characters" in result.err
    cases = json.loads(target.read_bytes())["cases"]
    assert all(c["origin"] != "model:added_witness" for c in cases)


# --------------------------------------------------------------------------- internal errors


def test_unexpected_exception_exit_4(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(old: str, new: str) -> None:
        raise RuntimeError("SECRET " + old)

    monkeypatch.setattr(cli, "analyze_patterns", boom)
    result = call(capsys, "compare", "--old", "<input-text>", "--new", "b")
    assert result.code == 4
    assert result.err == "regex-change: internal error (RuntimeError); no result was produced\n"
    assert "SECRET" not in result.err
    assert "<input-text>" not in result.err + result.out


def test_value_error_is_internal_not_invalid(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fault(*args: object, **kwargs: object) -> None:
        raise ValueError("malformed automaton")

    monkeypatch.setattr(cli, "minimize", fault)
    assert call(capsys, "trace", "--pattern", "a", "--input", "a").code == 4
    monkeypatch.setattr(cli, "analyze_patterns", fault)
    assert call(capsys, "compare", "--old", "a", "--new", "b").code == 4


def test_keyboard_interrupt_exit_4(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(old: str, new: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "analyze_patterns", interrupt)
    result = call(capsys, "compare", "--old", "a", "--new", "b")
    assert result.code == 4
    assert "interrupted" in result.err


def test_main_help_in_process(capsys: pytest.CaptureFixture[str]) -> None:
    assert call(capsys, "compare", "--help").code == 0


def test_usage_error_sanitizes_control_chars(capsys: pytest.CaptureFixture[str]) -> None:
    result = call(capsys, "bogus" + chr(27) + "[31m")
    assert result.code == 2
    assert chr(27) not in result.err
    assert BS + "x1b" in result.err


# --------------------------------------------------------------------------- entry points


def test_console_script_metadata() -> None:
    scripts = importlib.metadata.entry_points(group="console_scripts")
    entry = [ep for ep in scripts if ep.name == "regex-change"]
    assert len(entry) == 1
    assert entry[0].value == "regex_change.cli:main"
    assert entry[0].load() is main


def test_installed_console_script_smoke() -> None:
    scripts = Path(sys.executable).parent
    exe = scripts / ("regex-change.exe" if os.name == "nt" else "regex-change")
    if not exe.exists():
        pytest.skip("console script not installed in this interpreter's scripts directory")
    try:
        proc = subprocess.run(
            [str(exe), "compare", "--old", "a*", "--new", "a+"],
            capture_output=True,
            check=False,
            timeout=120,
        )
    except OSError as exc:
        if getattr(exc, "winerror", None) == 4551:
            pytest.skip("Windows Application Control policy blocks the generated launcher")
        raise
    assert proc.returncode == 1
    assert b'"" (empty string)' in proc.stdout
    assert b"Traceback" not in proc.stderr


def test_in_process_exit_code_matrix(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Same outcomes as the subprocess tests, run in-process (covers the code for coverage)."""
    bundle = str(tmp_path / "b.json")
    tampered = tmp_path / "t.json"
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"{}")
    limit = tmp_path / "limit.json"
    limit.write_bytes(
        json.dumps(
            {
                "schema_version": "1.0",
                "dialect": "ascii-fullmatch-v1",
                "old": EXPLOSIVE,
                "new": "a",
                "cases": [],
            }
        ).encode("ascii")
    )
    invalid = tmp_path / "invalid.json"
    invalid.write_bytes(limit.read_bytes().replace(EXPLOSIVE.encode("ascii"), b"a{3,1}"))
    matrix: list[tuple[list[str], int]] = [
        (["compare", "--old", "a|b", "--new", "[ab]"], 0),
        (["compare", "--old", "a", "--new", "b"], 1),
        (["compare", "--old", "(?=a)", "--new", "a"], 2),
        (["compare", "--old", "(?=a)", "--new", "a", "--json"], 2),
        (["compare", "--old", EXPLOSIVE, "--new", "a"], 3),
        (["compare", "--old", EXPLOSIVE, "--new", "a", "--json"], 3),
        (["trace", "--pattern", "ab*", "--input", "abb"], 0),
        (["trace", "--pattern", "ab*", "--input", "x", "--json"], 0),
        (["trace", "--pattern", "(", "--input", "a"], 2),
        (["trace", "--pattern", "a", "--input", chr(233), "--json"], 2),
        (["trace", "--pattern", EXPLOSIVE, "--input", "a"], 3),
        (["trace", "--pattern", EXPLOSIVE, "--input", "a", "--json"], 3),
        (["export", "--old", "a", "--new", "a|b", "--output", bundle], 0),
        (["export", "--old", "a", "--new", "b", "--output", bundle], 2),
        (["export", "--old", "(", "--new", "b", "--output", bundle + "2"], 2),
        (["export", "--old", EXPLOSIVE, "--new", "b", "--output", bundle + "3"], 3),
        (["check-cases", bundle], 0),
        (["check-cases", str(bad)], 2),
        (["check-cases", str(invalid)], 2),
        (["check-cases", str(limit)], 3),
        (["check-cases", str(tmp_path / "missing.json")], 2),
        (["check-cases", str(tmp_path)], 2),
        (["bogus"], 2),
    ]
    for argv, expected in matrix:
        assert call(capsys, *argv).code == expected, argv
    data = json.loads(Path(bundle).read_bytes())
    data["cases"][1]["new_accepts"] = not data["cases"][1]["new_accepts"]
    tampered.write_bytes(json.dumps(data).encode("ascii"))
    result = call(capsys, "check-cases", str(tampered))
    assert result.code == 1
    assert "mismatch: case 2 [model:representative]" in result.out
    assert not Path(bundle + "2").exists()
    assert not Path(bundle + "3").exists()


def test_module_entry_point_in_process(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import runpy

    monkeypatch.setattr(sys, "argv", ["regex_change", "compare", "--old", "a", "--new", "a"])
    with pytest.raises(SystemExit) as info:
        runpy.run_module("regex_change", run_name="__main__", alter_sys=False)
    assert info.value.code == 0
    assert "relation: equivalent" in capsys.readouterr().out


# --------------------------------------------------------------------------- fix round (T06)

WINDOWS = os.name == "nt"


def run_guarded(*args: str, cwd: Path | None = None) -> Run:
    """Like :func:`run`, but with stdin closed and a short timeout (device-name probes)."""
    proc = subprocess.run(
        [sys.executable, "-m", "regex_change", *args],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=30,
        cwd=cwd,
    )
    out, err = proc.stdout.decode("ascii"), proc.stderr.decode("ascii")
    assert "Traceback" not in out + err
    return Run(proc.returncode, out, err)


@pytest.mark.parametrize("name", ["CON", "NUL", "con.json", "Aux", "COM1.txt", "LPT9"])
def test_check_cases_device_names_do_not_hang(name: str, tmp_path: Path) -> None:
    result = run_guarded("check-cases", name, cwd=tmp_path)
    assert result.code == 2
    if WINDOWS:
        assert "names a device, not a regular file" in result.err


def test_check_cases_directory_and_special_files(tmp_path: Path) -> None:
    result = run_guarded("check-cases", str(tmp_path))
    assert result.code == 2
    assert "is a directory" in result.err
    if hasattr(os, "mkfifo"):  # POSIX only
        fifo = tmp_path / "fifo"
        os.mkfifo(fifo)
        piped = run_guarded("check-cases", str(fifo))
        assert piped.code == 2
        assert "not a regular file" in piped.err


@pytest.mark.parametrize(
    "path",
    [
        "CON",
        "nul",
        "NUL.txt",
        "prn.json.bak",
        "aux ",
        "COM9",
        "lpt1:",
        "CONIN$",
        "conout$",
        "COM" + chr(0xB9),
        "C:CON",
        "C:/dir/NUL.txt",
        "dir" + BS + "Com3.log",
        BS + BS + "." + BS + "PhysicalDrive0",
        BS + BS + "?" + BS + "C:" + BS + "x.json",
        "//./pipe/x",
    ],
)
def test_windows_device_path_detection(path: str) -> None:
    assert cli.is_windows_device_path(path, windows=True)
    assert not cli.is_windows_device_path(path, windows=False)


@pytest.mark.parametrize(
    "path",
    ["cases.json", "CONSOLE", "nul1", "COM0", "COM10", "LPT", "dir/connect.json", "x.con", ""],
)
def test_windows_regular_names_allowed(path: str) -> None:
    assert not cli.is_windows_device_path(path, windows=True)


@pytest.mark.skipif(not WINDOWS, reason="Windows reserved device names")
@pytest.mark.parametrize("name", ["NUL", "con", "nul.txt", "COM1"])
@pytest.mark.parametrize("force", [False, True])
def test_output_device_names_refused(name: str, force: bool, tmp_path: Path) -> None:
    extra = ["--force"] if force else []
    compare = run_guarded(
        "compare", "--old", "a", "--new", "b", "--output", name, *extra, cwd=tmp_path
    )
    assert compare.code == 2
    assert "names a device" in compare.err
    export = run_guarded(
        "export", "--old", "a", "--new", "b", "--output", name, *extra, cwd=tmp_path
    )
    assert export.code == 2
    assert "names a device" in export.err


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX FIFOs")
@pytest.mark.parametrize("force", [False, True])
def test_output_fifo_refused(force: bool, tmp_path: Path) -> None:
    fifo = tmp_path / "fifo"
    make_fifo = getattr(os, "mkfifo", None)
    assert make_fifo is not None
    make_fifo(fifo)
    extra = ["--force"] if force else []
    result = run_guarded("compare", "--old", "a", "--new", "b", "--output", str(fifo), *extra)
    assert result.code == 2
    assert "not a regular file" in result.err


def test_check_target_rejects_non_regular(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "special"
    target.write_text("x", encoding="ascii")
    real_stat = os.stat

    class FakeStat:
        st_mode = 0o020666  # character device

    def fake_stat(path: str, *args: Any, **kwargs: Any) -> Any:
        if str(path) == str(target):
            return FakeStat()
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", fake_stat)
    for extra in ([], ["--force"]):
        result = call(
            capsys, "compare", "--old", "a", "--new", "b", "--output", str(target), *extra
        )
        assert result.code == 2
        assert "is not a regular file" in result.err
    bundle = call(capsys, "check-cases", str(target))
    assert bundle.code == 2
    assert "is not a regular file" in bundle.err


def test_interrupt_during_forced_write_leaves_no_temp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "r.txt"
    target.write_text("keep", encoding="ascii")

    def interrupt(src: str, dst: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", interrupt)
    result = call(capsys, "compare", "--old", "a", "--new", "b", "--output", str(target), "--force")
    assert result.code == 4
    assert "interrupted" in result.err
    assert target.read_text(encoding="ascii") == "keep"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r.txt"]


def test_interrupt_during_exclusive_write_removes_partial_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "r.txt"

    class Interrupting(io.StringIO):
        def __init__(self, path: str) -> None:
            super().__init__()
            self.real = open(path, "x", encoding="utf-8")  # noqa: SIM115

        def write(self, text: str) -> int:
            self.real.write(text[:5])
            self.real.flush()
            raise KeyboardInterrupt

        def close(self) -> None:
            self.real.close()
            super().close()

    def fake_open(path: str, mode: str, **kwargs: object) -> Interrupting:
        assert mode == "x"
        return Interrupting(path)

    monkeypatch.setattr(cli, "open", fake_open, raising=False)
    result = call(capsys, "compare", "--old", "a", "--new", "b", "--output", str(target))
    assert result.code == 4
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def test_write_error_in_exclusive_path_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "r.txt"

    class Failing(io.StringIO):
        def write(self, text: str) -> int:
            target.write_text("partial", encoding="ascii")
            raise OSError(28, "No space left on device")

    def fake_open(path: str, mode: str, **kwargs: object) -> Failing:
        return Failing()

    monkeypatch.setattr(cli, "open", fake_open, raising=False)
    result = call(capsys, "compare", "--old", "a", "--new", "b", "--output", str(target))
    assert result.code == 2
    assert "cannot write" in result.err
    assert "No space left" in result.err
    assert not target.exists()


class _ClosedPipe(io.StringIO):
    def __init__(self, exc: OSError) -> None:
        super().__init__()
        self.exc = exc

    def write(self, text: str) -> int:
        raise self.exc

    def fileno(self) -> int:
        raise io.UnsupportedOperation("no fileno")


def test_broken_pipe_keeps_exit_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdout", _ClosedPipe(BrokenPipeError(32, "Broken pipe")))
    assert main(["compare", "--old", "a", "--new", "b"]) == 1
    monkeypatch.setattr(sys, "stdout", _ClosedPipe(OSError(22, "Invalid argument")))
    assert main(["compare", "--old", "a", "--new", "a"]) == 0
    monkeypatch.setattr(sys, "stdout", _ClosedPipe(OSError(28, "No space left on device")))
    assert main(["compare", "--old", "a", "--new", "a"]) == 4
    err = capsys.readouterr().err
    assert "cannot write output: No space left on device" in err
    assert "Traceback" not in err


def test_broken_pipe_subprocess_no_exception_ignored() -> None:
    argv = [sys.executable, "-m", "regex_change", "compare", "--old", "[a-z]{30}"]
    proc = subprocess.Popen(
        [*argv, "--new", "b", "--json"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdout is not None
    assert proc.stderr is not None
    proc.stdout.close()  # reader goes away before the child writes
    err = proc.stderr.read().decode("ascii")
    code = proc.wait(timeout=120)
    assert code == 1
    assert "Exception ignored" not in err
    assert "Traceback" not in err


def test_mismatch_listing_is_capped(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cases = [
        {"input": "b" * 4000, "old_accepts": True, "new_accepts": True, "origin": "user:long"}
    ] + [
        {"input": f"x{i}", "old_accepts": True, "new_accepts": True, "origin": "user:t"}
        for i in range(24)
    ]
    bundle = tmp_path / "b.json"
    payload = {
        "schema_version": "1.0",
        "dialect": "ascii-fullmatch-v1",
        "old": "a",
        "new": "a",
        "cases": cases,
    }
    bundle.write_bytes(json.dumps(payload).encode("ascii"))
    result = call(capsys, "check-cases", str(bundle))
    assert result.code == 1
    assert result.out.count("mismatch: case") == 20
    assert "... and 5 more mismatch(es) not shown" in result.out
    assert "result: 25 of 25 case(s) do not match" in result.out
    assert '"' + "b" * 300 + '..."' in result.out
    assert "b" * 301 not in result.out


def test_export_warns_when_bundle_misses_the_difference(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis = analyze_patterns("a{5}", "a{4,5}")
    assert analysis.report.added.witness == "aaaa"
    long_witness = "a" * (MAX_CASE_INPUT_LENGTH + 1)
    report = dataclasses.replace(analysis.report, added=Direction(True, long_witness))
    patched = dataclasses.replace(analysis, report=report)
    monkeypatch.setattr(cli, "analyze_patterns", lambda old, new: patched)
    target = tmp_path / "b.json"
    result = call(capsys, "export", "--old", "a{5}", "--new", "a{4,5}", "--output", str(target))
    assert result.code == 0
    assert "so the bundle may not exercise this change" in result.err
    assert "the bundle does not capture the difference" in result.err
    cases = json.loads(target.read_bytes())["cases"]
    assert all(c["old_accepts"] == c["new_accepts"] for c in cases)


def test_export_without_exclusions_has_no_warnings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "b.json"
    result = call(capsys, "export", "--old", "a{5}", "--new", "a{4,5}", "--output", str(target))
    assert result.code == 0
    assert "warning" not in result.err


def test_export_inconclusive_with_force_keeps_existing_file(tmp_path: Path) -> None:
    target = tmp_path / "b.json"
    target.write_bytes(b"existing")
    result = run("export", "--old", EXPLOSIVE, "--new", "a", "--output", str(target), "--force")
    assert result.code == 3
    assert target.read_bytes() == b"existing"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["b.json"]


def test_check_cases_dash_file_after_double_dash(tmp_path: Path) -> None:
    bundle = tmp_path / "-cases.json"
    assert run("export", "--old", "a", "--new", "b", "--output", str(bundle)).code == 0
    result = run("check-cases", "--", "-cases.json", cwd=tmp_path)
    assert result.code == 0
    assert "result: all" in result.out
    assert run("check-cases", "-cases.json", cwd=tmp_path).code == 2


def test_output_file_uses_lf_only(tmp_path: Path) -> None:
    target = tmp_path / "r.txt"
    assert run("compare", "--old", "a", "--new", "b", "--output", str(target)).code == 1
    data = target.read_bytes()
    assert bytes([13]) not in data
    assert data.count(bytes([10])) >= 5


@pytest.mark.skipif(WINDOWS, reason="POSIX permission bits")
def test_forced_replacement_permissions(tmp_path: Path) -> None:
    existing = tmp_path / "r.txt"
    existing.write_text("old", encoding="ascii")
    os.chmod(existing, 0o640)
    args = ["compare", "--old", "a", "--new", "a", "--force", "--output"]
    assert run(*args, str(existing)).code == 0
    assert existing.stat().st_mode & 0o777 == 0o640
    fresh = tmp_path / "new.txt"
    assert run(*args, str(fresh)).code == 0
    umask = os.umask(0)
    os.umask(umask)
    assert fresh.stat().st_mode & 0o777 == 0o666 & ~umask
