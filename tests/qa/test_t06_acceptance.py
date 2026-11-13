"""Independent QA acceptance tests for T06: CLI workflows (FR-011, CLI-01 "subprocess codes")
and regression case bundles (FR-010, EXPORT-01 "round trip/schema/overwrite").

Derived from docs/architecture/API.md (CLI synopsis, exit codes, case bundle), docs/SRS.md
(overwrite refusal, errors preserve typed input, case JSON never executable),
docs/LANGUAGE_SPEC.md (budgets), docs/DECISIONS.md (D-012, D-038..D-052) and the module
docstrings of regex_change.cli, regex_change.analysis.cases and the payload builders of
regex_change.analysis.report. Written without reading the developer's T06 tests.

Black box: every CLI run is a subprocess with a list argv (``sys.executable -m
regex_change``), stdin closed, a timeout and no shell (ISS-012: the console-script
launcher is blocked by Windows Application Control on the development machine, so it is
not used). Sample patterns and inputs are data only.

Independent oracles:
- Python ``re.fullmatch(p, s, re.ASCII)`` runs ONLY as a bounded test oracle inside a
  subprocess (``-I``, list argv, JSON data on stdin, never interpolated into a command
  line) for patterns whose meaning is the same in both dialects.
- The expected representative strings are recomputed here from the minimized DFAs by
  grouping codes with identical transition columns (language-level character
  equivalence), then enumerating shortlex strings of length 0..3.

This file intentionally contains no backslash characters: backslashes are built with
``chr(92)`` (pattern helper ``P`` maps ``%`` to a backslash) and controls with ``chr``.
"""

from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest

from regex_change.analysis.budget import Budget
from regex_change.analysis.compare import compare_patterns
from regex_change.analysis.report import canonical_json
from regex_change.automata import MinimizedDFA, compile_pattern, minimize, trace

BS = chr(92)
NL = chr(10)
CR = chr(13)
TAB = chr(9)
DQ = chr(34)
CLI_TIMEOUT = 120
ORACLE_TIMEOUT = 180
MAX_BYTES = 3 * 1024 * 1024
# Default DFA budget is 2000 states; this pattern needs 2048 (classic n-th from last).
BUDGET_PATTERN = "(a|b)*a(a|b){10}"
# Shortest added witness is a^4355 (lcm 65*67): longer than the 4096-char case limit.
LONG_OLD = "((a{67})*a{1,66})?"
LONG_NEW = "(a{65})+"

TOP_KEYS = {"schema_version", "dialect", "old", "new", "cases"}
CASE_KEYS = {"input", "old_accepts", "new_accepts", "origin"}
DIAG_KEYS = {"code", "message", "side", "start", "end"}
TRACE_KEYS = {
    "schema_version",
    "dialect",
    "status",
    "pattern_valid",
    "accepted",
    "states",
    "input_length",
    "reason",
}
WINDOWS = os.name == "nt"


def P(text: str) -> str:
    """Pattern helper: ``%`` stands for a backslash."""
    return text.replace("%", BS)


class Run:
    def __init__(self, code: int, out: bytes, err: bytes) -> None:
        self.code = code
        self.out_bytes = out
        self.err_bytes = err
        self.out = out.decode("ascii").replace(CR + NL, NL)
        self.err = err.decode("ascii").replace(CR + NL, NL)


def cli(*args: str, cwd: Path | None = None) -> Run:
    proc = subprocess.run(
        [sys.executable, "-m", "regex_change", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=CLI_TIMEOUT,
        cwd=str(cwd) if cwd is not None else None,
        check=False,
    )
    for stream in (proc.stdout, proc.stderr):
        assert stream.isascii(), stream[:200]
        assert b"Traceback" not in stream
    assert proc.returncode in (0, 1, 2, 3), (proc.returncode, proc.stderr[:500])
    return Run(proc.returncode, proc.stdout, proc.stderr)


ORACLE_SCRIPT = NL.join(
    [
        "import json, re, sys",
        "q = json.load(sys.stdin)",
        "print(json.dumps([re.fullmatch(p, s, re.ASCII) is not None for p, s in q]))",
    ]
)


def re_oracle(queries: list[tuple[str, str]]) -> list[bool]:
    proc = subprocess.run(
        [sys.executable, "-I", "-c", ORACLE_SCRIPT],
        input=json.dumps(queries).encode("ascii"),
        capture_output=True,
        timeout=ORACLE_TIMEOUT,
        check=True,
    )
    result = json.loads(proc.stdout)
    assert isinstance(result, list)
    return [bool(x) for x in result]


def minimized(pattern: str) -> MinimizedDFA:
    return minimize(compile_pattern(pattern, Budget()).dfa, Budget()).minimized


def expected_representatives(old: str, new: str, present: list[str]) -> list[str]:
    mo, mn = minimized(old), minimized(new)

    def column(m: MinimizedDFA, code: int) -> tuple[int, ...]:
        return tuple(m.table[q][m.class_of[code]] for q in range(m.num_states))

    groups: dict[tuple[tuple[int, ...], tuple[int, ...]], int] = {}
    for code in range(128):
        groups.setdefault((column(mo, code), column(mn, code)), code)
    codes = sorted(groups.values())
    seen = set(present)
    out: list[str] = []
    for length in range(4):
        for combo in itertools.product(codes, repeat=length):
            s = "".join(chr(c) for c in combo)
            if s not in seen:
                seen.add(s)
                out.append(s)
                if len(out) == 20:
                    return out
    return out


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_bytes().decode("ascii"))
    assert isinstance(data, dict)
    return cast(dict[str, Any], data)


def write_bundle(path: Path, bundle: object) -> Path:
    path.write_bytes(json.dumps(bundle).encode("ascii"))
    return path


def good_bundle(cases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if cases is None:
        cases = [
            {"input": "a", "old_accepts": True, "new_accepts": False, "origin": "model:x"},
            {"input": "b", "old_accepts": False, "new_accepts": True, "origin": "user"},
        ]
    return {
        "schema_version": "1.0",
        "dialect": "ascii-fullmatch-v1",
        "old": "a",
        "new": "b",
        "cases": cases,
    }


# ----------------------------------------------------------------------------- CLI-01 codes


@pytest.mark.parametrize(
    ("old", "new", "code", "relation"),
    [
        ("a|b", "[ab]", 0, "equivalent"),
        ("", "", 0, "equivalent"),
        ("a", "a|b", 1, "expanded"),
        ("a|b", "a", 1, "narrowed"),
        ("a", "b", 1, "changed"),
        (BUDGET_PATTERN, "a", 3, None),
        ("a", BUDGET_PATTERN, 3, None),
    ],
)
def test_compare_exit_codes(old: str, new: str, code: int, relation: str | None) -> None:
    r = cli("compare", "--old=" + old, "--new=" + new)
    assert r.code == code
    if relation is None:
        assert "status: INCONCLUSIVE" in r.out
        assert "relation: unknown" in r.out
    else:
        assert f"relation: {relation} " in r.out
    rj = cli("compare", "--old=" + old, "--new=" + new, "--json")
    assert rj.code == code
    assert json.loads(rj.out)["relation"] == relation


@pytest.mark.parametrize(
    ("old", "new", "sides"),
    [("a(", "a", {"old"}), ("a", "[", {"new"}), ("(", ")", {"old", "new"}), ("^a", "a$", None)],
)
def test_compare_invalid_exit_2_and_typed_input_echo(
    old: str, new: str, sides: set[str] | None
) -> None:
    r = cli("compare", "--old=" + old, "--new=" + new)
    assert r.code == 2
    assert r.out == ""
    if sides is not None:
        for side in sides:
            assert f"{side} (as typed): {DQ}" in r.err
    rj = cli("compare", "--old=" + old, "--new=" + new, "--json")
    assert rj.code == 2
    payload = json.loads(rj.out)
    assert set(payload) == {"schema_version", "dialect", "status", "diagnostics"}
    assert payload["schema_version"] == "1.0"
    assert payload["dialect"] == "ascii-fullmatch-v1"
    assert payload["status"] == "INVALID"
    assert payload["diagnostics"]
    texts = {"old": old, "new": new}
    for d in payload["diagnostics"]:
        assert set(d) == DIAG_KEYS
        assert d["side"] in ("old", "new")
        assert type(d["start"]) is int
        assert type(d["end"]) is int
        assert 0 <= d["start"] <= d["end"] <= len(texts[d["side"]]) + 1
        assert isinstance(d["code"], str)
        assert isinstance(d["message"], str)
    if sides is not None:
        assert {d["side"] for d in payload["diagnostics"]} == sides


def test_invalid_input_echo_is_escaped_and_ascii() -> None:
    bad = "caf" + chr(0xE9) + DQ + TAB + "("
    r = cli("compare", "--old=" + bad, "--new=a")
    assert r.code == 2
    assert "old (as typed): " + DQ + "caf" + BS + "u00e9" + BS + DQ + BS + "t(" + DQ in r.err


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["frobnicate"],
        ["compare"],
        ["compare", "--old", "a"],
        ["compare", "--new", "a"],
        ["compare", "--old", "a", "--new", "b", "--bogus"],
        ["compare", "--old"],
        ["compare", "--ol", "a", "--new", "b"],
        ["trace", "--pattern", "a"],
        ["trace", "--input", "a"],
        ["export", "--old", "a", "--new", "b"],
        ["check-cases"],
        ["check-cases", "a.json", "b.json"],
        ["--json"],
    ],
)
def test_usage_errors_exit_2(argv: list[str], tmp_path: Path) -> None:
    r = cli(*argv, cwd=tmp_path)
    assert r.code == 2
    assert "usage:" in r.err
    assert list(tmp_path.iterdir()) == []


def test_trace_exit_codes() -> None:
    assert cli("trace", "--pattern=a+", "--input=aaa").code == 0
    rejected = cli("trace", "--pattern=a+", "--input=")
    assert rejected.code == 0
    assert "rejected" in rejected.out
    assert "input: " + DQ + DQ + " (empty string)" in rejected.out
    assert cli("trace", "--pattern=a(", "--input=a").code == 2
    assert cli("trace", "--pattern=a*", "--input=" + "a" * 4097).code == 2
    ok = cli("trace", "--pattern=a*", "--input=" + "a" * 4096, "--json")
    assert ok.code == 0
    assert json.loads(ok.out)["accepted"] is True
    assert cli("trace", "--pattern=.*", "--input=x" + chr(0x263A)).code == 2
    budget = cli("trace", "--pattern=" + BUDGET_PATTERN, "--input=ab")
    assert budget.code == 3
    assert "status: INCONCLUSIVE" in budget.out


def test_export_and_check_cases_exit_codes(tmp_path: Path) -> None:
    out = tmp_path / "b.json"
    assert cli("export", "--old=a", "--new=b", "--output=" + str(out)).code == 0
    assert cli("check-cases", str(out)).code == 0
    bad = tmp_path / "invalid.json"
    assert cli("export", "--old=a(", "--new=b", "--output=" + str(bad)).code == 2
    assert not bad.exists()
    inc = tmp_path / "inc.json"
    r = cli("export", "--old=" + BUDGET_PATTERN, "--new=b", "--output=" + str(inc))
    assert r.code == 3
    assert not inc.exists()
    assert "INCONCLUSIVE" in r.err
    bundle = load_json(out)
    bundle["cases"][0]["old_accepts"] = not bundle["cases"][0]["old_accepts"]
    assert cli("check-cases", str(write_bundle(tmp_path / "t.json", bundle))).code == 1
    (tmp_path / "m.json").write_bytes(b"{")
    assert cli("check-cases", str(tmp_path / "m.json")).code == 2
    b3 = good_bundle([])
    b3["old"] = BUDGET_PATTERN
    assert cli("check-cases", str(write_bundle(tmp_path / "l.json", b3))).code == 3


# ----------------------------------------------------------------------------- JSON outputs


CANONICAL_PAIRS = [
    ("a|b", "[ab]"),
    ("a", "a?"),
    ("abc", "ab"),
    ("[a-z]+", "[a-z]*"),
    (P("%d{3}"), P("%d{2,4}")),
    ("a|" + P("%x01"), "a"),
    (BUDGET_PATTERN, "a"),
    ("x", BUDGET_PATTERN),
    (LONG_OLD, LONG_NEW),
]


@pytest.mark.parametrize(("old", "new"), CANONICAL_PAIRS)
def test_compare_json_is_canonical_report(old: str, new: str) -> None:
    r = cli("compare", "--old=" + old, "--new=" + new, "--json")
    assert r.out.endswith(NL)
    assert r.out[:-1] == canonical_json(compare_patterns(old, new))
    assert NL not in r.out[:-1]


@pytest.mark.parametrize(
    ("pattern", "text"),
    [
        ("a+", "aaa"),
        ("a+", ""),
        ("(ab)*c", "ababc"),
        ("(ab)*c", "abX"),
        (P("[%x00-%x1f]*"), chr(1) + chr(31) + TAB),
        (".*", "<script>alert(1)</script>"),
        (P("%d+"), "12a3"),
    ],
)
def test_trace_json_shape_and_states(pattern: str, text: str) -> None:
    r = cli("trace", "--pattern=" + pattern, "--input=" + text, "--json")
    assert r.code == 0
    payload = json.loads(r.out)
    assert set(payload) == TRACE_KEYS
    assert payload["schema_version"] == "1.0"
    assert payload["dialect"] == "ascii-fullmatch-v1"
    assert payload["status"] == "COMPLETE"
    assert payload["pattern_valid"] is True
    assert payload["reason"] is None
    assert payload["input_length"] == len(text)
    assert len(payload["states"]) == len(text) + 1
    ref = trace(minimized(pattern), text)
    assert payload["states"] == list(ref.states)
    assert payload["accepted"] is ref.accepted
    assert payload["accepted"] is re_oracle([(pattern, text)])[0]
    plain = cli("trace", "--pattern=" + pattern, "--input=" + text)
    assert plain.code == 0
    assert " -> ".join(map(str, ref.states)) in plain.out


def test_trace_json_inconclusive_and_invalid_shapes() -> None:
    inc = json.loads(cli("trace", "--pattern=" + BUDGET_PATTERN, "--input=ab", "--json").out)
    assert set(inc) == TRACE_KEYS
    assert inc["status"] == "INCONCLUSIVE"
    assert inc["accepted"] is None
    assert inc["states"] is None
    assert inc["input_length"] == 2
    assert isinstance(inc["reason"], str)
    assert inc["reason"]

    long_r = cli("trace", "--pattern=a*", "--input=" + "a" * 4097, "--json")
    assert long_r.code == 2
    long_p = json.loads(long_r.out)
    assert long_p["status"] == "INVALID"
    assert [(d["code"], d["side"], d["start"], d["end"]) for d in long_p["diagnostics"]] == [
        ("trace_input_too_long", "input", 4096, 4097)
    ]
    na = json.loads(cli("trace", "--pattern=a*", "--input=ab" + chr(0xE9) + "c", "--json").out)
    assert [(d["code"], d["side"], d["start"], d["end"]) for d in na["diagnostics"]] == [
        ("non_ascii_input", "input", 2, 3)
    ]
    both = cli("trace", "--pattern=a{", "--input=" + chr(0x100), "--json")
    assert both.code == 2
    sides = [d["side"] for d in json.loads(both.out)["diagnostics"]]
    assert "pattern" in sides
    assert "input" in sides
    for d in json.loads(both.out)["diagnostics"]:
        assert set(d) == DIAG_KEYS


# ----------------------------------------------------------------------------- text output


def test_text_empty_and_control_witnesses() -> None:
    r = cli("compare", "--old=a", "--new=a?")
    assert r.code == 1
    assert "added (accepted by new, rejected by old): " + DQ + DQ + " (empty string)" in r.out
    assert "removed (accepted by old, rejected by new): none (proved)" in r.out
    c = cli("compare", "--old=a", "--new=a|" + P("%x01"))
    assert "added (accepted by new, rejected by old): " + DQ + BS + "x01" + DQ + " (1 char)" in (
        c.out
    )
    t = cli("compare", "--old=a", "--new=a|" + P("%t"))
    assert DQ + BS + "t" + DQ + " (1 char)" in t.out
    q = cli("compare", "--old=a", "--new=" + DQ)
    assert DQ + BS + DQ + DQ + " (1 char)" in q.out
    d = cli("compare", "--old=a", "--new=" + P("%x7f"))
    assert DQ + BS + "x7f" + DQ in d.out
    e = cli("compare", "--old=a|b", "--new=[ab]")
    assert e.out.count("none (proved)") == 2
    u = cli("compare", "--old=" + BUDGET_PATTERN, "--new=a")
    assert u.out.count("unknown (search incomplete)") == 2
    assert "none (proved)" not in u.out


@pytest.mark.parametrize(
    "value",
    ["<script>", "`x`", "; rm -rf qa_victim", "a b  c", "'q'", "&& echo hi |", "%PATH%"],
)
def test_shell_and_html_looking_patterns_are_data(value: str, tmp_path: Path) -> None:
    (tmp_path / "qa_victim").write_text("keep", encoding="ascii")
    r = cli("compare", "--old=" + value, "--new=" + value, cwd=tmp_path)
    assert r.code == 0
    assert "old pattern: " + DQ + value + DQ in r.out
    t = cli("trace", "--pattern=" + value, "--input=" + value, cwd=tmp_path)
    assert t.code == 0
    # "&& echo hi |" is an alternation with an empty branch, so it may reject itself
    verdict = "accepted" if re_oracle([(value, value)])[0] else "rejected"
    assert "result: " + verdict in t.out
    assert (tmp_path / "qa_victim").read_text(encoding="ascii") == "keep"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["qa_victim"]


@pytest.mark.parametrize("value", ["$(x)", "a$", "^rm", "`x", "<b>|$(whoami)"])
def test_shell_looking_inputs_are_plain_data(value: str, tmp_path: Path) -> None:
    t = cli("trace", "--pattern=.*", "--input=" + value, cwd=tmp_path)
    assert t.code == 0
    assert "input: " + DQ + value + DQ in t.out
    assert "result: accepted" in t.out
    assert list(tmp_path.iterdir()) == []


def test_dollar_pattern_is_invalid_and_echoed(tmp_path: Path) -> None:
    r = cli("compare", "--old=$(x)", "--new=a", cwd=tmp_path)
    assert r.code == 2
    assert "old (as typed): " + DQ + "$(x)" + DQ in r.err
    assert list(tmp_path.iterdir()) == []


# ----------------------------------------------------------------------------- output files


def test_compare_output_file_matches_stdout(tmp_path: Path) -> None:
    for extra in ([], ["--json"]):
        ref = cli("compare", "--old=a", "--new=a?", *extra)
        target = tmp_path / ("r" + str(len(extra)) + ".txt")
        r = cli("compare", "--old=a", "--new=a?", *extra, "--output=" + str(target))
        assert r.code == ref.code == 1
        assert r.out == ""
        assert "wrote report" in r.err
        content = target.read_bytes()
        assert CR.encode() not in content
        assert content.decode("ascii") == ref.out
    js = (tmp_path / "r1.txt").read_bytes().decode("ascii")
    assert js == canonical_json(compare_patterns("a", "a?")) + NL


def test_output_refuses_overwrite_without_force(tmp_path: Path) -> None:
    sentinel = bytes([0xEF, 0xBB, 0xBF]) + b"user data" + bytes([13, 10, 0xFF, 0])
    for command in (["compare"], ["compare", "--json"], ["export"]):
        target = tmp_path / "keep.out"
        target.write_bytes(sentinel)
        r = cli(*command, "--old=a", "--new=b", "--output=" + str(target))
        assert r.code == 2
        assert "already exists" in r.err
        assert "--force" in r.err
        assert target.read_bytes() == sentinel
        forced = cli(*command, "--old=a", "--new=b", "--output=" + str(target), "--force")
        assert forced.code == (0 if command == ["export"] else 1)
        assert target.read_bytes() != sentinel
        assert target.read_bytes().isascii()
        if command == ["export"]:
            assert cli("check-cases", str(target)).code == 0
        assert sorted(p.name for p in tmp_path.iterdir()) == ["keep.out"]
        target.unlink()


def test_output_existing_and_invalid_or_inconclusive(tmp_path: Path) -> None:
    target = tmp_path / "keep.out"
    target.write_bytes(b"precious")
    # invalid patterns never write, even with --force
    for command in ("compare", "export"):
        r = cli(command, "--old=a(", "--new=b", "--output=" + str(target), "--force")
        assert r.code == 2
        assert target.read_bytes() == b"precious"
    # inconclusive export writes nothing, even with --force (D-012)
    r = cli("export", "--old=" + BUDGET_PATTERN, "--new=b", "--output=" + str(target), "--force")
    assert r.code == 3
    assert target.read_bytes() == b"precious"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["keep.out"]
    new = tmp_path / "x.out"
    assert cli("compare", "--old=a(", "--new=b", "--json", "--output=" + str(new)).code == 2
    assert not new.exists()


def test_inconclusive_compare_output_writes_report(tmp_path: Path) -> None:
    target = tmp_path / "inc.json"
    r = cli("compare", "--old=" + BUDGET_PATTERN, "--new=a", "--json", "--output=" + str(target))
    assert r.code == 3
    payload = load_json(target)
    assert payload["status"] == "INCONCLUSIVE"
    assert payload["relation"] is None
    assert payload["equivalent"] is None
    text = tmp_path / "inc.txt"
    assert cli("compare", "--old=" + BUDGET_PATTERN, "--new=a", "--output=" + str(text)).code == 3
    assert "status: INCONCLUSIVE" in text.read_text(encoding="ascii")


def test_output_directory_and_empty_path_refused(tmp_path: Path) -> None:
    d = tmp_path / "dir"
    d.mkdir()
    for force in ([], ["--force"]):
        for command in ("compare", "export"):
            r = cli(command, "--old=a", "--new=b", "--output=" + str(d), *force)
            assert r.code == 2
            assert "directory" in r.err
            r2 = cli(command, "--old=a", "--new=b", "--output=", *force, cwd=tmp_path)
            assert r2.code == 2
    assert list(d.iterdir()) == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dir"]


@pytest.mark.skipif(not WINDOWS, reason="Windows reserved device names")
@pytest.mark.parametrize(
    "name", ["CON", "NUL", "nul.txt", "Com1", "LPT9.json", "aux:", "CONIN$", "con .json"]
)
def test_windows_device_names_refused(name: str, tmp_path: Path) -> None:
    for command in ("compare", "export"):
        for force in ([], ["--force"]):
            r = cli(command, "--old=a", "--new=b", "--output=" + name, *force, cwd=tmp_path)
            assert r.code == 2
            assert "device" in r.err
    r = cli("compare", "--old=a", "--new=b", "--output=" + str(tmp_path / name), "--force")
    assert r.code == 2
    c = cli("check-cases", name, cwd=tmp_path)
    assert c.code == 2
    assert "device" in c.err
    assert list(tmp_path.iterdir()) == []


def test_check_cases_unreadable_targets(tmp_path: Path) -> None:
    assert cli("check-cases", str(tmp_path)).code == 2
    assert cli("check-cases", str(tmp_path / "missing.json")).code == 2
    assert cli("check-cases", "").code == 2
    write_bundle(tmp_path / "-cases.json", good_bundle())
    r = cli("check-cases", "--", "-cases.json", cwd=tmp_path)
    assert r.code == 0
    assert "all 2 case(s) match" in r.out


# ----------------------------------------------------------------------------- EXPORT-01


ROUND_TRIP_PAIRS = [
    ("a|b", "[ab]"),
    ("a", "a?"),
    ("a?", "a"),
    ("", "a*"),
    ("abc", "ab"),
    ("[a-z]+", "[a-z]*"),
    (P("%d{3}"), P("%d{2,4}")),
    ("a|" + P("%x01"), "a"),
    (P("%t|%n"), P("%s")),
    (".", P("[^%n]")),
    ("(ab)*", "(ab|ba)*"),
    ("x{0,3}", "x{1,3}"),
    (P("%w+"), "[A-Za-z0-9_]+"),
    (P("[%x00-%x1f]"), P("%x00")),
    (DQ, "'"),
    ("<script>", "<script>|`x`"),
    ("; rm -rf x", "; rm -rf y"),
    ("a b", "a  b"),
    (P("%%"), P("%%|/")),
    (".*", ""),
    (P("%x7f"), "."),
    (P("[^a]"), P("[%x00-%x7f]")),
    (P("%W"), P("%D")),
]


@pytest.mark.parametrize(("old", "new"), ROUND_TRIP_PAIRS)
def test_export_round_trip_schema_and_expectations(old: str, new: str, tmp_path: Path) -> None:
    first, second = tmp_path / "one.json", tmp_path / "two.json"
    r = cli("export", "--old=" + old, "--new=" + new, "--output=" + str(first))
    assert r.code == 0
    assert "generated from the model" in r.out
    assert cli("export", "--old=" + old, "--new=" + new, "--output=" + str(second)).code == 0
    raw = first.read_bytes()
    assert raw == second.read_bytes()  # deterministic
    assert raw.isascii()
    assert CR.encode() not in raw
    bundle = load_json(first)
    assert set(bundle) == TOP_KEYS
    assert bundle["schema_version"] == "1.0"
    assert bundle["dialect"] == "ascii-fullmatch-v1"
    assert bundle["old"] == old
    assert bundle["new"] == new
    cases = bundle["cases"]
    assert isinstance(cases, list)
    assert 0 < len(cases) <= 100
    for case in cases:
        assert set(case) == CASE_KEYS
        assert type(case["input"]) is str
        assert case["input"].isascii()
        assert type(case["old_accepts"]) is bool
        assert type(case["new_accepts"]) is bool
        assert type(case["origin"]) is str
        assert case["origin"].startswith("model:")
    inputs = [c["input"] for c in cases]
    assert len(set(inputs)) == len(inputs)  # deduplicated

    report = compare_patterns(old, new)
    witnesses: list[tuple[str, str]] = []
    if report.added.witness is not None:
        witnesses.append((report.added.witness, "model:added_witness"))
    if report.removed.witness is not None:
        witnesses.append((report.removed.witness, "model:removed_witness"))
    present = [w for w, _ in witnesses]
    reps = expected_representatives(old, new, present)
    expected = witnesses + [(s, "model:representative") for s in reps]
    assert [(c["input"], c["origin"]) for c in cases] == expected
    assert len(reps) <= 20
    assert all(len(s) <= 3 for s in reps)
    assert f"wrote {len(cases)} case(s)" in r.out

    queries = [(old, s) for s in inputs] + [(new, s) for s in inputs]
    truth = re_oracle(queries)
    n = len(inputs)
    assert [c["old_accepts"] for c in cases] == truth[:n]
    assert [c["new_accepts"] for c in cases] == truth[n:]
    if report.relation != "equivalent":
        assert any(c["old_accepts"] != c["new_accepts"] for c in cases)

    check = cli("check-cases", str(first))
    assert check.code == 0
    assert f"result: all {n} case(s) match" in check.out


def test_tampering_each_expectation_is_reported(tmp_path: Path) -> None:
    src = tmp_path / "b.json"
    assert cli("export", "--old=a?", "--new=[ab]", "--output=" + str(src)).code == 0
    bundle = load_json(src)
    n = len(bundle["cases"])
    for index in range(n):
        for key in ("old_accepts", "new_accepts"):
            tampered = json.loads(json.dumps(bundle))
            tampered["cases"][index][key] = not tampered["cases"][index][key]
            path = write_bundle(tmp_path / f"t{index}{key}.json", tampered)
            r = cli("check-cases", str(path))
            assert r.code == 1
            lines = [ln for ln in r.out.splitlines() if ln.startswith("mismatch:")]
            assert len(lines) == 1
            assert lines[0].startswith(f"mismatch: case {index + 1} [")
            assert f"result: 1 of {n} case(s) do not match" in r.out


def test_many_mismatches_capped_at_20(tmp_path: Path) -> None:
    case = {"input": "a", "old_accepts": False, "new_accepts": True, "origin": "user pin"}
    path = write_bundle(tmp_path / "m.json", good_bundle([case] * 30))
    r = cli("check-cases", str(path))
    assert r.code == 1
    assert sum(ln.startswith("mismatch:") for ln in r.out.splitlines()) == 20
    assert "... and 10 more mismatch(es) not shown" in r.out
    assert "result: 30 of 30 case(s) do not match" in r.out


def _bundle_text(**overrides: str) -> str:
    parts = {
        "schema_version": json.dumps("1.0"),
        "dialect": json.dumps("ascii-fullmatch-v1"),
        "old": json.dumps("a"),
        "new": json.dumps("b"),
        "cases": "[]",
    }
    parts.update(overrides)
    return "{" + ", ".join(json.dumps(k) + ": " + v for k, v in parts.items()) + "}"


def _case_text(**overrides: str) -> str:
    parts = {
        "input": json.dumps("a"),
        "old_accepts": "true",
        "new_accepts": "false",
        "origin": json.dumps("model:x"),
    }
    parts.update(overrides)
    return "{" + ", ".join(json.dumps(k) + ": " + v for k, v in parts.items()) + "}"


def _with_cases(*cases: str) -> str:
    return _bundle_text(cases="[" + ", ".join(cases) + "]")


MALFORMED_TEXT: list[tuple[str, str, str | None]] = [
    ("extra_top", _bundle_text(extra="1"), "schema"),
    ("missing_top", "{" + _bundle_text()[1:].split(", ", 1)[1], "schema"),
    ("top_list", "[]", "schema"),
    ("top_string", json.dumps("x"), "schema"),
    ("cases_object", _bundle_text(cases="{}"), "schema"),
    ("cases_null", _bundle_text(cases="null"), "schema"),
    ("case_list", _with_cases("[]"), "schema"),
    ("extra_case", _with_cases(_case_text(note=json.dumps("x"))), "schema"),
    (
        "missing_case",
        _with_cases('{"input": "a", "old_accepts": true, "origin": "model:x"}'),
        "schema",
    ),
    ("bool_as_1", _with_cases(_case_text(old_accepts="1")), "schema"),
    ("bool_as_0", _with_cases(_case_text(new_accepts="0")), "schema"),
    ("bool_null", _with_cases(_case_text(old_accepts="null")), "schema"),
    ("bool_string", _with_cases(_case_text(old_accepts=json.dumps("true"))), "schema"),
    ("input_number", _with_cases(_case_text(input="5")), "schema"),
    ("input_null", _with_cases(_case_text(input="null")), "schema"),
    ("origin_empty", _with_cases(_case_text(origin=json.dumps(""))), "origin"),
    ("origin_65", _with_cases(_case_text(origin=json.dumps("o" * 65))), "origin"),
    ("origin_ctrl", _with_cases(_case_text(origin=json.dumps("a" + TAB))), "origin"),
    ("origin_non_ascii", _with_cases(_case_text(origin=json.dumps(chr(0xE9)))), "origin"),
    ("origin_number", _with_cases(_case_text(origin="7")), None),
    ("version_11", _bundle_text(schema_version=json.dumps("1.1")), "version"),
    ("version_number", _bundle_text(schema_version="1.0"), None),
    ("dialect", _bundle_text(dialect=json.dumps("pcre")), "dialect"),
    ("old_number", _bundle_text(old="5"), "schema"),
    ("new_null", _bundle_text(new="null"), "schema"),
    ("input_4097", _with_cases(_case_text(input=json.dumps("a" * 4097))), "input_too_long"),
    ("input_non_ascii", _with_cases(_case_text(input=json.dumps(chr(0xE9)))), "non_ascii_input"),
    (
        "input_raw_utf8",
        _with_cases(_case_text(input=DQ + chr(0x263A) + DQ)),
        "non_ascii_input",
    ),
    ("dup_top", _bundle_text()[:-1] + ', "old": "a"}', "duplicate_key"),
    ("dup_case", _with_cases(_case_text()[:-1] + ', "input": "a"}'), "duplicate_key"),
    ("nan", _bundle_text(old="NaN"), "invalid_constant"),
    ("infinity", _bundle_text(old="Infinity"), "invalid_constant"),
    ("neg_infinity", _bundle_text(old="-Infinity"), "invalid_constant"),
    ("overflow", _bundle_text(old="1e999"), "invalid_constant"),
    ("long_int", _with_cases(_case_text(old_accepts="1" + "0" * 5000)), None),
    ("empty", "", "json"),
    ("truncated", "{", "json"),
    ("trailing", _bundle_text() + " x", "json"),
    ("deep_list", "[" * 100000 + "]" * 100000, None),
    ("deep_in_case", _with_cases(_case_text(origin="[" * 5000 + "]" * 5000)), None),
    ("single_quotes", "{'schema_version': '1.0'}", "json"),
]


@pytest.mark.parametrize(
    ("label", "text", "code"), MALFORMED_TEXT, ids=[m[0] for m in MALFORMED_TEXT]
)
def test_malformed_bundles_exit_2(label: str, text: str, code: str | None, tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_bytes(text.encode("utf-8"))
    r = cli("check-cases", str(path))
    assert r.code == 2, label
    assert r.out == ""
    assert "not a valid case bundle" in r.err
    if code is not None:
        assert f"[{code}]" in r.err
    assert len(r.err) < 2000


def test_101_cases_rejected_100_accepted(tmp_path: Path) -> None:
    case = {"input": "a", "old_accepts": True, "new_accepts": False, "origin": "model:x"}
    ok = cli("check-cases", str(write_bundle(tmp_path / "ok.json", good_bundle([case] * 100))))
    assert ok.code == 0
    assert "all 100 case(s) match" in ok.out
    bad = cli("check-cases", str(write_bundle(tmp_path / "bad.json", good_bundle([case] * 101))))
    assert bad.code == 2
    assert "[too_many_cases]" in bad.err
    empty = cli("check-cases", str(write_bundle(tmp_path / "e.json", good_bundle([]))))
    assert empty.code == 0


def test_input_4096_accepted_and_all_ascii_codes(tmp_path: Path) -> None:
    every = "".join(chr(c) for c in range(128))
    cases = [
        {"input": "a" * 4096, "old_accepts": False, "new_accepts": False, "origin": "model:x"},
        {"input": every, "old_accepts": False, "new_accepts": False, "origin": " ~"},
        {"input": "", "old_accepts": False, "new_accepts": False, "origin": "o" * 64},
    ]
    r = cli("check-cases", str(write_bundle(tmp_path / "b.json", good_bundle(cases))))
    assert r.code == 0, r.err


def test_encoding_and_size_rules(tmp_path: Path) -> None:
    valid = json.dumps(good_bundle()).encode("ascii")
    bom = tmp_path / "bom.json"
    bom.write_bytes(bytes([0xEF, 0xBB, 0xBF]) + valid)
    r = cli("check-cases", str(bom))
    assert r.code == 2
    assert "[encoding]" in r.err
    bad_utf8 = tmp_path / "u.json"
    bad_utf8.write_bytes(valid[:-2] + bytes([0xC3, 0x28]) + valid[-2:])
    r = cli("check-cases", str(bad_utf8))
    assert r.code == 2
    assert "[encoding]" in r.err
    utf16 = tmp_path / "u16.json"
    utf16.write_bytes(valid.decode("ascii").encode("utf-16"))
    assert cli("check-cases", str(utf16)).code == 2
    # exactly the cap (valid bundle padded with whitespace) is accepted
    exact = tmp_path / "exact.json"
    exact.write_bytes(valid + b" " * (MAX_BYTES - len(valid)))
    assert exact.stat().st_size == MAX_BYTES
    r = cli("check-cases", str(exact))
    assert r.code == 0, r.err
    # one byte over is rejected as too large, before decoding (invalid UTF-8 content)
    over = tmp_path / "over.json"
    over.write_bytes(bytes([0xFF]) * (MAX_BYTES + 1))
    r = cli("check-cases", str(over))
    assert r.code == 2
    assert "[too_large]" in r.err
    over2 = tmp_path / "over2.json"
    over2.write_bytes(valid + b" " * (MAX_BYTES + 1 - len(valid)))
    r = cli("check-cases", str(over2))
    assert r.code == 2
    assert "[too_large]" in r.err


def test_largest_legal_bundle_fits_under_cap(tmp_path: Path) -> None:
    nul = chr(0)
    case = {"input": nul * 4096, "old_accepts": True, "new_accepts": True, "origin": "o" * 64}
    bundle = good_bundle([case] * 100)
    bundle["old"] = P("%x00*")
    bundle["new"] = P("%x00*|b")
    path = tmp_path / "big.json"
    path.write_bytes(json.dumps(bundle, indent=2).encode("ascii"))
    assert path.stat().st_size <= MAX_BYTES
    r = cli("check-cases", str(path))
    assert r.code == 0, r.err


def test_error_message_does_not_echo_raw_content(tmp_path: Path) -> None:
    secret = "SECRETVALUE" * 20
    cases = [{"input": secret, "old_accepts": True, "new_accepts": False, "origin": ""}]
    r = cli("check-cases", str(write_bundle(tmp_path / "s.json", good_bundle(cases))))
    assert r.code == 2
    assert "SECRETVALUE" not in r.err
    long_key = good_bundle()
    long_key["K" * 1000] = 1
    r2 = cli("check-cases", str(write_bundle(tmp_path / "k.json", long_key)))
    assert r2.code == 2
    assert "K" * 100 not in r2.err


@pytest.mark.parametrize(("old", "new"), [("a(", "b"), ("a", "[z-a]"), ("a" * 257, "a")])
def test_invalid_pattern_in_bundle_exit_2(old: str, new: str, tmp_path: Path) -> None:
    bundle = good_bundle()
    bundle["old"], bundle["new"] = old, new
    r = cli("check-cases", str(write_bundle(tmp_path / "p.json", bundle)))
    assert r.code == 2
    assert "invalid pattern" in r.err
    assert "not a valid case bundle" not in r.err
    assert r.out == ""


@pytest.mark.parametrize("side", ["old", "new"])
def test_budget_pattern_in_bundle_exit_3(side: str, tmp_path: Path) -> None:
    bundle = good_bundle()
    bundle[side] = BUDGET_PATTERN
    r = cli("check-cases", str(write_bundle(tmp_path / "p.json", bundle)))
    assert r.code == 3
    assert "limit" in r.err
    assert r.out == ""


def test_bundle_with_executable_looking_strings_is_data(tmp_path: Path) -> None:
    cases = [
        {"input": "__import__('os')", "old_accepts": False, "new_accepts": False, "origin": "x"},
        {"input": "$(rm -rf q)", "old_accepts": False, "new_accepts": False, "origin": "`id`"},
        {"input": "<script>", "old_accepts": True, "new_accepts": True, "origin": "<b>"},
    ]
    bundle = good_bundle(cases)
    bundle["old"] = bundle["new"] = "<script>"
    (tmp_path / "q").write_text("keep", encoding="ascii")
    r = cli("check-cases", str(write_bundle(tmp_path / "x.json", bundle)), cwd=tmp_path)
    assert r.code == 0
    assert (tmp_path / "q").read_text(encoding="ascii") == "keep"


# ----------------------------------------------------------------------------- long witness


def test_long_witness_is_achievable_and_excluded_with_warning(tmp_path: Path) -> None:
    report = compare_patterns(LONG_OLD, LONG_NEW)
    assert report.status == "COMPLETE"
    assert report.added.witness == "a" * 4355
    assert report.removed.witness == ""
    assert re_oracle([(LONG_NEW, "a" * 4355), (LONG_OLD, "a" * 4355)]) == [True, False]
    c = cli("compare", "--old=" + LONG_OLD, "--new=" + LONG_NEW)
    assert c.code == 1
    assert "(4355 chars)" in c.out
    out = tmp_path / "long.json"
    r = cli("export", "--old=" + LONG_OLD, "--new=" + LONG_NEW, "--output=" + str(out))
    assert r.code == 0
    assert "4355 characters" in r.err
    assert "left out" in r.err
    bundle = load_json(out)
    cases = bundle["cases"]
    assert all(len(case["input"]) <= 4096 for case in cases)
    assert cases[0] == {
        "input": "",
        "old_accepts": True,
        "new_accepts": False,
        "origin": "model:removed_witness",
    }
    assert not any(case["origin"] == "model:added_witness" for case in cases)
    assert cli("check-cases", str(out)).code == 0


# ----------------------------------------------------------------------------- edge probes


def test_lone_surrogates_are_rejected_with_ascii_output(tmp_path: Path) -> None:
    sur = chr(0xD800)
    escaped = BS + "ud800"
    r = cli("compare", "--old=" + sur, "--new=a")
    assert r.code == 2
    assert "old (as typed): " + DQ + escaped + DQ in r.err
    t = cli("trace", "--pattern=a", "--input=" + sur, "--json")
    assert t.code == 2
    assert [d["code"] for d in json.loads(t.out)["diagnostics"]] == ["non_ascii_input"]
    variants: list[tuple[dict[str, Any], int, str]] = []
    b1 = good_bundle([])
    b1["old"] = sur
    variants.append((b1, 2, "invalid pattern"))
    b2 = good_bundle()
    b2["cases"][0]["input"] = sur
    variants.append((b2, 2, "[non_ascii_input]"))
    b3 = good_bundle()
    b3["cases"][0]["origin"] = sur
    variants.append((b3, 2, "[origin]"))
    b4 = good_bundle()
    b4[sur + "k"] = 1
    variants.append((b4, 2, "[schema]"))
    for index, (bundle, code, marker) in enumerate(variants):
        res = cli("check-cases", str(write_bundle(tmp_path / f"s{index}.json", bundle)))
        assert res.code == code
        assert marker in res.err


def test_output_path_edge_cases(tmp_path: Path) -> None:
    name = "caf" + chr(0xE9) + ".txt"
    r = cli("compare", "--old=a", "--new=b", "--output=" + name, cwd=tmp_path)
    assert r.code == 1
    assert "caf" + BS + "u00e9.txt" in r.err
    assert (tmp_path / name).is_file()
    missing = cli("export", "--old=a", "--new=b", "--output=nodir/x.json", cwd=tmp_path)
    assert missing.code == 2
    assert not (tmp_path / "nodir").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == [name]
