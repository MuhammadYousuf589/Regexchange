"""EXPORT-01: case bundle build, strict import and re-check (FR-010).

Control and non-ASCII characters are built with ``chr`` so this file stays pure ASCII.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
from pathlib import Path
from typing import Any

import pytest

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.analysis.cases import (
    BUNDLE_KEYS,
    CASE_KEYS,
    MAX_BUNDLE_BYTES,
    MAX_CASE_INPUT_LENGTH,
    MAX_CASES,
    MAX_REPRESENTATIVES,
    ORIGIN_ADDED,
    ORIGIN_REMOVED,
    ORIGIN_REPRESENTATIVE,
    Bundle,
    BundleError,
    Case,
    build_bundle,
    check_bundle,
    dump_bundle,
    escape_ascii,
    load_bundle,
    oversized_witnesses,
)
from regex_change.analysis.compare import InvalidPatternsError, analyze_patterns
from regex_change.analysis.report import Direction
from regex_change.automata import accepts

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
PAIRS = [(c["old"], c["new"], c["added"], c["removed"]) for c in FIXTURES["cases"]]
BS = chr(92)
EXPLOSIVE = "[ab]*a[ab]{11}"  # needs 2^12 DFA states > 2000


def make(old: str, new: str) -> dict[str, Any]:
    return build_bundle(analyze_patterns(old, new), old=old, new=new)


def valid_dict() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "dialect": "ascii-fullmatch-v1",
        "old": "a",
        "new": "a|b",
        "cases": [
            {"input": "b", "old_accepts": False, "new_accepts": True, "origin": ORIGIN_ADDED},
            {"input": "", "old_accepts": False, "new_accepts": False, "origin": "user:empty"},
        ],
    }


def encoded(value: object) -> bytes:
    return json.dumps(value).encode("ascii")


def error_code(data: bytes | str) -> str:
    with pytest.raises(BundleError) as info:
        load_bundle(data)
    return info.value.code


# --------------------------------------------------------------------------- build


@pytest.mark.parametrize(("old", "new", "added", "removed"), PAIRS)
def test_fixture_bundles(old: str, new: str, added: str | None, removed: str | None) -> None:
    analysis = analyze_patterns(old, new)
    bundle: dict[str, Any] = build_bundle(analysis, old=old, new=new)
    assert list(bundle) == list(BUNDLE_KEYS)
    assert bundle["schema_version"] == "1.0"
    assert bundle["dialect"] == "ascii-fullmatch-v1"
    assert (bundle["old"], bundle["new"]) == (old, new)
    cases = bundle["cases"]
    assert all(list(case) == list(CASE_KEYS) for case in cases)
    expected_witnesses = [
        (text, origin)
        for text, origin in ((added, ORIGIN_ADDED), (removed, ORIGIN_REMOVED))
        if text is not None
    ]
    assert [(c["input"], c["origin"]) for c in cases[: len(expected_witnesses)]] == (
        expected_witnesses
    )
    reps = [c for c in cases if c["origin"] == ORIGIN_REPRESENTATIVE]
    assert 1 <= len(reps) <= MAX_REPRESENTATIVES
    assert len(cases) <= MAX_CASES
    inputs = [c["input"] for c in cases]
    assert len(inputs) == len(set(inputs))
    assert all(len(text) <= 3 for text in (c["input"] for c in reps))
    old_min, new_min = analysis.old.minimized, analysis.new.minimized
    assert old_min is not None
    assert new_min is not None
    for case in cases:
        assert type(case["old_accepts"]) is bool
        assert type(case["new_accepts"]) is bool
        assert case["old_accepts"] == accepts(old_min, case["input"])
        assert case["new_accepts"] == accepts(new_min, case["input"])
    assert make(old, new) == bundle  # deterministic


def test_empty_witness_kept_and_deduplicated() -> None:
    cases = make("a*", "a+")["cases"]
    assert cases[0] == {
        "input": "",
        "old_accepts": True,
        "new_accepts": False,
        "origin": ORIGIN_REMOVED,
    }
    assert [c["input"] for c in cases].count("") == 1


def test_representatives_are_shortlex_over_class_minimums() -> None:
    cases = make("a", "a|b")["cases"]
    assert cases[0]["input"] == "b"
    assert cases[0]["origin"] == ORIGIN_ADDED
    alphabet = [chr(0), "a", "b"]  # smallest code of classes {a}, {b}, everything else
    expected = ["".join(p) for n in range(4) for p in itertools.product(alphabet, repeat=n)]
    expected = [text for text in expected if text != "b"][:MAX_REPRESENTATIVES]
    reps = [c["input"] for c in cases if c["origin"] == ORIGIN_REPRESENTATIVE]
    assert reps == expected
    assert len(cases) == 1 + MAX_REPRESENTATIVES


def test_single_class_enumeration_exhausts_below_twenty() -> None:
    cases = make("a|b", "[ab]")["cases"]
    # classes {a,b} and the rest -> representatives chr(0) and "a": 1 + 2 + 4 + 8 = 15.
    assert len(cases) == 15
    assert cases[0]["input"] == ""
    assert {c["origin"] for c in cases} == {ORIGIN_REPRESENTATIVE}


def test_bundle_text_is_ascii_and_deterministic() -> None:
    text = dump_bundle(make("a", "a|" + BS + "x01"))
    assert text.isascii()
    assert text.endswith("\n")
    assert BS + "u0001" in text
    assert dump_bundle(make("a", "a|" + BS + "x01")) == text


def test_oversized_witness_excluded() -> None:
    analysis = analyze_patterns("a", "a|b")
    long_report = dataclasses.replace(
        analysis.report, added=Direction(True, "b" * (MAX_CASE_INPUT_LENGTH + 1))
    )
    patched = dataclasses.replace(analysis, report=long_report)
    assert oversized_witnesses(patched) == ("added",)
    assert oversized_witnesses(analysis) == ()
    bundle: dict[str, Any] = build_bundle(patched, old="a", new="a|b")
    assert all(c["origin"] != ORIGIN_ADDED for c in bundle["cases"])
    exact = dataclasses.replace(analysis.report, added=Direction(True, "b" * MAX_CASE_INPUT_LENGTH))
    exact_analysis = dataclasses.replace(analysis, report=exact)
    kept: dict[str, Any] = build_bundle(exact_analysis, old="a", new="a|b")
    assert kept["cases"][0]["origin"] == ORIGIN_ADDED


def test_build_rejects_inconclusive_and_mismatched_sources() -> None:
    inconclusive = analyze_patterns(EXPLOSIVE, "a")
    assert inconclusive.report.status == "INCONCLUSIVE"
    with pytest.raises(ValueError, match="COMPLETE"):
        build_bundle(inconclusive, old=EXPLOSIVE, new="a")
    analysis = analyze_patterns("a", "b")
    with pytest.raises(ValueError, match="do not match"):
        build_bundle(analysis, old="a", new="c")
    with pytest.raises(ValueError, match="do not match"):
        build_bundle(analysis, old="a", new="(")
    with pytest.raises(TypeError):
        build_bundle(analysis, old="a", new=b"b")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        build_bundle("report", old="a", new="b")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- load


def test_load_valid_bytes_and_str() -> None:
    bundle = load_bundle(encoded(valid_dict()))
    assert bundle == Bundle(
        "a",
        "a|b",
        (Case("b", False, True, ORIGIN_ADDED), Case("", False, False, "user:empty")),
    )
    assert load_bundle(json.dumps(valid_dict())) == bundle
    assert bundle.to_dict() == valid_dict()


def test_round_trip_all_match() -> None:
    for old, new, _, _ in PAIRS:
        text = dump_bundle(make(old, new))
        result = check_bundle(load_bundle(text.encode("ascii")))
        assert result.ok
        assert not result.mismatches
        assert len(result.results) == len(json.loads(text)["cases"])


def test_tampered_expectation_is_mismatch() -> None:
    data = make("a", "a|b")
    data["cases"][0]["new_accepts"] = False
    result = check_bundle(load_bundle(dump_bundle(data)))
    assert not result.ok
    assert [m.index for m in result.mismatches] == [0]
    assert result.mismatches[0].new_actual is True


def test_oversize_rejected_before_parsing() -> None:
    assert error_code(b"[" * (MAX_BUNDLE_BYTES + 1)) == "too_large"
    assert error_code("[" * (MAX_BUNDLE_BYTES + 1)) == "too_large"
    # multi-byte characters: fewer characters than the cap but more bytes
    assert error_code(chr(233) * (MAX_BUNDLE_BYTES // 2 + 1)) == "too_large"


def test_encoding_errors() -> None:
    assert error_code(bytes([0xFF, 0x7B, 0x7D])) == "encoding"
    assert error_code(bytes([0xEF, 0xBB, 0xBF]) + encoded(valid_dict())) == "encoding"
    assert error_code(chr(0xD800)) == "encoding"


def test_raw_non_ascii_input_rejected() -> None:
    raw = encoded(valid_dict()).replace(b'"input": "b"', b'"input": "' + bytes([0xC3, 0xA9]) + b'"')
    assert error_code(raw) == "non_ascii_input"
    escaped = encoded(valid_dict()).replace(b'"input": "b"', b'"input": "' + b"\\" + b'u00e9"')
    assert error_code(escaped) == "non_ascii_input"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        "[1, 2",
        "{'a': 1}",
        "{}garbage",
        "[" * 100000 + "]" * 100000,
        '{"cases": ' + "1" * 5000 + "}",
    ],
)
def test_json_errors(text: str) -> None:
    assert error_code(text) in {"json", "schema"}


def test_duplicate_keys_rejected() -> None:
    text = json.dumps(valid_dict())[:-1] + ', "old": "b"}'
    assert error_code(text) == "duplicate_key"
    nested = '{"input": "a", "input": "b"}'
    data = json.dumps(valid_dict()).replace(json.dumps(valid_dict()["cases"][1]), nested)
    assert error_code(data) == "duplicate_key"


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_constants_rejected(constant: str) -> None:
    text = json.dumps(valid_dict()).replace('"old_accepts": false', f'"old_accepts": {constant}', 1)
    assert error_code(text) == "invalid_constant"


def mutate(path: tuple[Any, ...], value: object, *, delete: bool = False) -> bytes:
    data = valid_dict()
    target: Any = data
    for key in path[:-1]:
        target = target[key]
    if delete:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return encoded(data)


@pytest.mark.parametrize(
    ("path", "value", "code"),
    [
        (("extra",), 1, "schema"),
        (("cases", 0, "note"), "x", "schema"),
        (("schema_version",), 1.0, "version"),
        (("schema_version",), "1.1", "version"),
        (("schema_version",), "2.0", "version"),
        (("dialect",), "pcre", "dialect"),
        (("dialect",), None, "dialect"),
        (("old",), 1, "schema"),
        (("new",), None, "schema"),
        (("new",), ["a"], "schema"),
        (("cases",), {}, "schema"),
        (("cases",), "[]", "schema"),
        (("cases", 0), ["b", False, True, "x"], "schema"),
        (("cases", 0, "input"), 1, "schema"),
        (("cases", 0, "input"), None, "schema"),
        (("cases", 0, "old_accepts"), 0, "schema"),
        (("cases", 0, "new_accepts"), 1, "schema"),
        (("cases", 0, "new_accepts"), "true", "schema"),
        (("cases", 0, "new_accepts"), None, "schema"),
        (("cases", 0, "origin"), 7, "schema"),
        (("cases", 0, "origin"), "", "origin"),
        (("cases", 0, "origin"), "x" * 65, "origin"),
        (("cases", 0, "origin"), "bad" + chr(10), "origin"),
        (("cases", 0, "input"), "a" * (MAX_CASE_INPUT_LENGTH + 1), "input_too_long"),
        (("cases", 0, "input"), "a" + chr(233), "non_ascii_input"),
        (("cases",), [valid_dict()["cases"][0]] * (MAX_CASES + 1), "too_many_cases"),
    ],
)
def test_schema_violations(path: tuple[Any, ...], value: object, code: str) -> None:
    assert error_code(mutate(path, value)) == code


@pytest.mark.parametrize(
    "path",
    [("schema_version",), ("dialect",), ("old",), ("new",), ("cases",), ("cases", 0, "origin")],
)
def test_missing_keys(path: tuple[Any, ...]) -> None:
    assert error_code(mutate(path, None, delete=True)) == "schema"


def test_top_level_must_be_object() -> None:
    assert error_code("[]") == "schema"
    assert error_code('"x"') == "schema"


def test_limits_accepted_at_boundary() -> None:
    data = valid_dict()
    case = {
        "input": chr(0) + "a" * (MAX_CASE_INPUT_LENGTH - 2) + chr(127),
        "old_accepts": False,
        "new_accepts": False,
        "origin": "o" * 64,
    }
    data["cases"] = [case] * MAX_CASES
    text = json.dumps(data)  # ensure_ascii escapes controls
    bundle = load_bundle(text)
    assert len(bundle.cases) == MAX_CASES
    assert len(bundle.cases[0].input) == MAX_CASE_INPUT_LENGTH
    data["cases"] = []
    assert load_bundle(encoded(data)).cases == ()


def test_worst_case_escaped_bundle_fits_cap() -> None:
    data = valid_dict()
    data["old"] = data["new"] = chr(1) * 256
    data["cases"] = [
        {
            "input": chr(1) * MAX_CASE_INPUT_LENGTH,
            "old_accepts": True,
            "new_accepts": True,
            "origin": "~" * 64,
        }
    ] * MAX_CASES
    raw = json.dumps(data, indent=2).encode("ascii")
    assert len(raw) <= MAX_BUNDLE_BYTES
    assert len(load_bundle(raw).cases) == MAX_CASES


def test_error_messages_do_not_echo_raw_content() -> None:
    secret = "<script>" + chr(7)
    with pytest.raises(BundleError) as info:
        load_bundle(mutate(("cases", 0, "input"), secret + chr(233)))
    assert secret not in info.value.message
    with pytest.raises(BundleError) as info:
        load_bundle(mutate((secret,), 1))
    assert chr(7) not in info.value.message
    assert info.value.message.isascii()
    assert not isinstance(info.value, ValueError)


def test_load_rejects_other_types() -> None:
    with pytest.raises(TypeError):
        load_bundle(123)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- check


def test_check_invalid_patterns_reports_both_sides() -> None:
    data = valid_dict()
    data["old"], data["new"] = "(?=a)", "a("
    with pytest.raises(InvalidPatternsError) as info:
        check_bundle(load_bundle(encoded(data)))
    assert {d.side for d in info.value.diagnostics} == {"old", "new"}


def test_check_non_ascii_pattern_is_invalid_pattern_not_schema() -> None:
    data = valid_dict()
    data["new"] = chr(233)
    bundle = load_bundle(encoded(data))
    with pytest.raises(InvalidPatternsError):
        check_bundle(bundle)


def test_check_limit_raises_budget_exceeded() -> None:
    data = valid_dict()
    data["old"] = EXPLOSIVE
    with pytest.raises(BudgetExceeded):
        check_bundle(load_bundle(encoded(data)))
    with pytest.raises(BudgetExceeded):
        check_bundle(load_bundle(encoded(valid_dict())), Budget(nfa_state_limit=1))


def test_check_argument_types() -> None:
    with pytest.raises(TypeError):
        check_bundle(valid_dict())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        check_bundle(load_bundle(encoded(valid_dict())), budget=1)  # type: ignore[arg-type]


def test_escape_ascii() -> None:
    text = BS + chr(34) + chr(10) + chr(13) + chr(9) + chr(0) + chr(127) + chr(233) + chr(0x1F600)
    assert escape_ascii(text) == (
        BS
        + BS
        + BS
        + chr(34)
        + BS
        + "n"
        + BS
        + "r"
        + BS
        + "t"
        + BS
        + "x00"
        + BS
        + "x7f"
        + BS
        + "u00e9"
        + BS
        + "U0001f600"
    )
    assert escape_ascii("abcdef", limit=3) == "abc..."
    assert escape_ascii("abc", limit=3) == "abc"


@pytest.mark.parametrize("number", ["1e999", "-1e999", "1E400"])
def test_overflowing_floats_rejected_at_parse(number: str) -> None:
    text = json.dumps(valid_dict()).replace('"old_accepts": false', f'"old_accepts": {number}', 1)
    assert error_code(text) == "invalid_constant"


def test_finite_float_still_a_schema_error() -> None:
    text = json.dumps(valid_dict()).replace('"old_accepts": false', '"old_accepts": 1.5', 1)
    assert error_code(text) == "schema"
