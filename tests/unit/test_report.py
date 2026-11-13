"""API-01 (schema part): ComparisonReport shape, invariants and canonical JSON (FR-014)."""

from __future__ import annotations

import dataclasses
import json

import pytest

from regex_change.analysis.budget import Budget
from regex_change.analysis.compare import compare_patterns
from regex_change.analysis.report import (
    DIALECT,
    SCHEMA_VERSION,
    ComparisonReport,
    Direction,
    Metrics,
    SideMetrics,
    canonical_dumps,
    canonical_json,
    diagnostic_dict,
    invalid_payload,
    trace_payload,
)
from regex_change.language import Code, Diagnostic

BS = chr(92)
NUL = chr(0)

TOP_KEYS = {
    "schema_version",
    "dialect",
    "status",
    "relation",
    "equivalent",
    "old_subset_new",
    "new_subset_old",
    "added",
    "removed",
    "metrics",
    "diagnostics",
    "graphs",
    "limits",
    "reason",
}
SIDE_METRIC_KEYS = {"nfa_states", "dfa_states", "minimized_states"}
GRAPH_KEYS = {"kind", "omitted", "reason", "states", "start", "accepting", "sink", "edges"}


def metrics(partial: bool = False) -> Metrics:
    return Metrics(SideMetrics(1, 2, 2), SideMetrics(1, 2, 2), visited_pairs=1, partial=partial)


def test_exact_key_sets_complete_report() -> None:
    payload = compare_patterns("a", "b").to_dict()
    assert set(payload) == TOP_KEYS
    assert payload["schema_version"] == SCHEMA_VERSION == "1.0"
    assert payload["dialect"] == DIALECT == "ascii-fullmatch-v1"
    assert payload["status"] == "COMPLETE"
    assert payload["diagnostics"] == []
    assert payload["reason"] is None
    for direction in ("added", "removed"):
        part = payload[direction]
        assert isinstance(part, dict)
        assert set(part) == {"complete", "witness"}
    m = payload["metrics"]
    assert isinstance(m, dict)
    assert set(m) == {"old", "new", "visited_pairs", "partial"}
    assert set(m["old"]) == SIDE_METRIC_KEYS
    assert set(m["new"]) == SIDE_METRIC_KEYS
    graphs = payload["graphs"]
    assert isinstance(graphs, dict)
    assert set(graphs) == {"old", "new"}
    for side in ("old", "new"):
        assert set(graphs[side]) == {"nfa", "dfa", "minimized"}
        for kind in ("nfa", "dfa", "minimized"):
            assert set(graphs[side][kind]) == GRAPH_KEYS
            assert graphs[side][kind]["kind"] == kind
    assert "elapsed_ms" not in payload


def test_inconclusive_report_shape() -> None:
    payload = compare_patterns("a{10}", "a", budget=Budget(dfa_state_limit=3)).to_dict()
    assert set(payload) == TOP_KEYS
    assert payload["status"] == "INCONCLUSIVE"
    for key in ("relation", "equivalent", "old_subset_new", "new_subset_old"):
        assert payload[key] is None
    assert payload["metrics"]["partial"] is True  # type: ignore[index]
    assert payload["metrics"]["new"] == {  # type: ignore[index]
        "nfa_states": None,
        "dfa_states": None,
        "minimized_states": None,
    }
    assert isinstance(payload["reason"], str)


def test_elapsed_only_when_requested_and_excluded_from_canonical() -> None:
    report = compare_patterns("a|b", "[ab]")
    with_time = report.to_dict(include_elapsed=True)
    assert set(with_time) == TOP_KEYS | {"elapsed_ms"}
    assert isinstance(with_time["elapsed_ms"], float)
    assert "elapsed" not in canonical_json(report)
    other = dataclasses.replace(report, elapsed_ms=123456.0)
    assert canonical_json(other) == canonical_json(report)
    assert other == report  # elapsed time does not take part in equality


def test_canonical_json_format_and_round_trip() -> None:
    report = compare_patterns("(a|b)*abb", "(a|b)*ab")
    text = canonical_json(report)
    assert text.isascii()
    assert "\n" not in text
    assert ": " not in text
    assert ", " not in text
    assert json.loads(text) == report.to_dict()
    assert text == json.dumps(json.loads(text), sort_keys=True, separators=(",", ":"))


def test_empty_string_and_null_stay_distinct_in_json() -> None:
    report = compare_patterns("a*", "a+")
    data = json.loads(canonical_json(report))
    assert data["removed"]["witness"] == ""
    assert data["added"]["witness"] is None
    assert data["relation"] == "narrowed"


def test_control_character_witness_is_escaped_and_round_trips() -> None:
    report = compare_patterns("a", ".")
    assert report.added.witness == NUL
    text = canonical_json(report)
    assert all(32 <= ord(ch) < 127 for ch in text)
    assert '"witness":"' + BS + 'u0000"' in text
    assert json.loads(text)["added"]["witness"] == NUL
    report = compare_patterns("a", BS + "n|" + BS + "x7f|a")
    data = json.loads(canonical_json(report))
    assert data["added"]["witness"] == chr(10)


def test_to_dict_returns_independent_copies() -> None:
    report = compare_patterns("a", "b")
    first = report.to_dict()
    first["graphs"]["old"]["nfa"]["edges"].clear()  # type: ignore[index]
    first["limits"]["product_pairs"] = 1  # type: ignore[index]
    second = report.to_dict()
    assert second["graphs"]["old"]["nfa"]["edges"]  # type: ignore[index]
    assert second["limits"]["product_pairs"] == 100000  # type: ignore[index]


def test_report_is_immutable() -> None:
    report = compare_patterns("a", "b")
    with pytest.raises(dataclasses.FrozenInstanceError):
        report.status = "INCONCLUSIVE"  # type: ignore[misc]
    with pytest.raises(TypeError):
        report.limits["product_pairs"] = 1  # type: ignore[index]


def test_diagnostics_serialized_with_spans() -> None:
    diag = Diagnostic(Code.SYNTAX_ERROR, "missing ')'", 0, 1).with_side("old")
    report = dataclasses.replace(
        ComparisonReport.complete(Direction(True, None), Direction(True, None), metrics()),
        diagnostics=(diag,),
    )
    assert report.to_dict()["diagnostics"] == [
        {"code": "syntax_error", "message": "missing ')'", "side": "old", "start": 0, "end": 1}
    ]


@pytest.mark.parametrize(
    ("added", "removed", "relation", "booleans"),
    [
        (None, None, "equivalent", (True, True, True)),
        ("b", None, "expanded", (False, True, False)),
        (None, "", "narrowed", (False, False, True)),
        ("b", "a", "changed", (False, False, False)),
    ],
)
def test_complete_factory_derives_relation(
    added: str | None, removed: str | None, relation: str, booleans: tuple[bool, ...]
) -> None:
    report = ComparisonReport.complete(Direction(True, added), Direction(True, removed), metrics())
    assert report.relation == relation
    assert (report.equivalent, report.old_subset_new, report.new_subset_old) == booleans


def test_complete_requires_both_directions_complete() -> None:
    with pytest.raises(ValueError, match="both directions"):
        ComparisonReport.complete(Direction(True, "a"), Direction(False, None), metrics())


def test_complete_rejects_inconsistent_relation() -> None:
    with pytest.raises(ValueError, match="follow from the witnesses"):
        ComparisonReport(
            status="COMPLETE",
            relation="equivalent",
            equivalent=True,
            old_subset_new=True,
            new_subset_old=True,
            added=Direction(True, "b"),
            removed=Direction(True, None),
            metrics=metrics(),
        )


def test_complete_rejects_reason_or_partial() -> None:
    with pytest.raises(ValueError, match="no limit reason"):
        ComparisonReport.complete(Direction(True, None), Direction(True, None), metrics(True))


def test_inconclusive_requires_null_relation_reason_and_partial() -> None:
    unknown = Direction(False, None)
    report = ComparisonReport.inconclusive(Direction(True, "b"), unknown, metrics(True), "limit")
    assert report.relation is None
    assert report.equivalent is None
    with pytest.raises(ValueError, match="leave relation"):
        ComparisonReport(
            status="INCONCLUSIVE",
            relation="expanded",
            equivalent=None,
            old_subset_new=None,
            new_subset_old=None,
            added=unknown,
            removed=unknown,
            metrics=metrics(True),
            reason="limit",
        )
    with pytest.raises(ValueError, match="leave relation"):
        ComparisonReport(
            status="INCONCLUSIVE",
            relation=None,
            equivalent=False,
            old_subset_new=None,
            new_subset_old=None,
            added=unknown,
            removed=unknown,
            metrics=metrics(True),
            reason="limit",
        )
    with pytest.raises(ValueError, match="reason"):
        ComparisonReport.inconclusive(unknown, unknown, metrics(True), "")
    with pytest.raises(ValueError, match="partial"):
        ComparisonReport.inconclusive(unknown, unknown, metrics(False), "limit")


def test_status_and_graph_keys_validated() -> None:
    with pytest.raises(ValueError, match="status"):
        ComparisonReport(
            status="DONE",  # type: ignore[arg-type]
            relation=None,
            equivalent=None,
            old_subset_new=None,
            new_subset_old=None,
            added=Direction(True, None),
            removed=Direction(True, None),
            metrics=metrics(),
        )
    with pytest.raises(ValueError, match="graphs"):
        ComparisonReport.complete(
            Direction(True, None), Direction(True, None), metrics(), graphs={"old": None}
        )


def test_direction_invariants() -> None:
    assert Direction(True, None).proved_empty
    assert not Direction(True, "").proved_empty
    assert not Direction(False, None).proved_empty
    with pytest.raises(ValueError, match="incomplete"):
        Direction(False, "a")
    with pytest.raises(ValueError, match="ASCII"):
        Direction(True, chr(233))
    with pytest.raises(TypeError):
        Direction(1, None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Direction(True, b"a")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- shared payloads (T06)


def test_canonical_dumps_matches_canonical_json() -> None:
    report = compare_patterns("a", "a|" + BS + "x00")
    assert canonical_dumps(report.to_dict()) == canonical_json(report)
    assert canonical_dumps({"b": 1, "a": [NUL]}) == '{"a":["' + BS + 'u0000"],"b":1}'
    with pytest.raises(ValueError, match="JSON compliant"):
        canonical_dumps({"x": float("nan")})


def test_invalid_payload_shape() -> None:
    diagnostic = Diagnostic(Code.SYNTAX_ERROR, "unmatched", 0, 1, "old")
    extra = diagnostic_dict("non_ascii_input", "bad input", "input", 2, 3)
    payload = invalid_payload([diagnostic, extra])
    assert payload == {
        "schema_version": SCHEMA_VERSION,
        "dialect": DIALECT,
        "status": "INVALID",
        "diagnostics": [
            {"code": "syntax_error", "message": "unmatched", "side": "old", "start": 0, "end": 1},
            {
                "code": "non_ascii_input",
                "message": "bad input",
                "side": "input",
                "start": 2,
                "end": 3,
            },
        ],
    }
    assert json.loads(canonical_dumps(payload)) == payload


def test_invalid_payload_rejects_bad_items() -> None:
    with pytest.raises(ValueError, match="at least one"):
        invalid_payload([])
    with pytest.raises(ValueError, match="exactly"):
        invalid_payload([{"code": "x", "message": "m", "side": None, "start": 0}])
    with pytest.raises(ValueError, match="exactly"):
        invalid_payload(["syntax_error"])  # type: ignore[list-item]


def test_diagnostic_dict_validation() -> None:
    assert diagnostic_dict("c", "m", None, 0, 0)["side"] is None
    with pytest.raises(TypeError):
        diagnostic_dict(1, "m", None, 0, 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        diagnostic_dict("c", "m", 1, 0, 0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="span"):
        diagnostic_dict("c", "m", None, 2, 1)
    with pytest.raises(ValueError, match="span"):
        diagnostic_dict("c", "m", None, True, 1)
    with pytest.raises(ValueError, match="ASCII"):
        diagnostic_dict("c", "m" + chr(233), None, 0, 1)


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


def test_trace_payload_complete_and_inconclusive() -> None:
    done = trace_payload(
        status="COMPLETE", accepted=False, states=(0, 1), input_length=1, reason=None
    )
    assert set(done) == TRACE_KEYS
    assert done["states"] == [0, 1]
    assert done["pattern_valid"] is True
    assert done["reason"] is None
    cut = trace_payload(
        status="INCONCLUSIVE", accepted=None, states=None, input_length=4, reason="limit"
    )
    assert set(cut) == TRACE_KEYS
    assert (cut["accepted"], cut["states"], cut["reason"]) == (None, None, "limit")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"status": "COMPLETE", "accepted": None, "states": [0], "input_length": 0, "reason": None},
        {"status": "COMPLETE", "accepted": 1, "states": [0], "input_length": 0, "reason": None},
        {"status": "COMPLETE", "accepted": True, "states": None, "input_length": 0, "reason": None},
        {"status": "COMPLETE", "accepted": True, "states": [0], "input_length": 0, "reason": "r"},
        {"status": "COMPLETE", "accepted": True, "states": [0], "input_length": 1, "reason": None},
        {
            "status": "COMPLETE",
            "accepted": True,
            "states": [True],
            "input_length": 0,
            "reason": None,
        },
        {
            "status": "INCONCLUSIVE",
            "accepted": True,
            "states": None,
            "input_length": 0,
            "reason": "r",
        },
        {
            "status": "INCONCLUSIVE",
            "accepted": None,
            "states": [0],
            "input_length": 0,
            "reason": "r",
        },
        {
            "status": "INCONCLUSIVE",
            "accepted": None,
            "states": None,
            "input_length": 0,
            "reason": "",
        },
        {
            "status": "INCONCLUSIVE",
            "accepted": None,
            "states": None,
            "input_length": 0,
            "reason": None,
        },
        {"status": "INVALID", "accepted": None, "states": None, "input_length": 0, "reason": "r"},
        {"status": "COMPLETE", "accepted": True, "states": [0], "input_length": -1, "reason": None},
    ],
)
def test_trace_payload_invariants(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="trace|status|input_length"):
        trace_payload(**kwargs)  # type: ignore[arg-type]
