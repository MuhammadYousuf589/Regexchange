"""Bounded graph JSON: exact small output, labels, omission limits (data for FR-009)."""

from __future__ import annotations

import json

import pytest

from regex_change.analysis.budget import Budget
from regex_change.analysis.compare import compare_patterns
from regex_change.analysis.graphs import (
    DIAGRAM_EDGE_LIMIT,
    DIAGRAM_STATE_LIMIT,
    EPSILON_LABEL,
    describe_codes,
    graph_json,
    render_code,
)
from regex_change.automata import (
    DFA,
    NFA,
    MinimizedDFA,
    compile_pattern,
    minimize,
)

BS = chr(92)


def compiled(pattern: str) -> tuple[NFA, DFA, MinimizedDFA]:
    budget = Budget()
    result = compile_pattern(pattern, budget)
    return result.nfa, result.dfa, minimize(result.dfa, budget).minimized


def printable(text: str) -> bool:
    return all(32 <= ord(ch) < 127 for ch in text)


def test_small_pattern_exact_output() -> None:
    nfa, dfa, minimized = compiled("a")
    assert graph_json(nfa) == {
        "kind": "nfa",
        "omitted": False,
        "reason": None,
        "states": [0, 1],
        "start": 0,
        "accepting": [1],
        "sink": None,
        "edges": [{"from": 0, "to": 1, "label": "a"}],
    }
    expected_edges = [
        {"from": 0, "to": 1, "label": "any except a"},
        {"from": 0, "to": 2, "label": "a"},
        {"from": 1, "to": 1, "label": "any"},
        {"from": 2, "to": 1, "label": "any"},
    ]
    assert graph_json(minimized) == {
        "kind": "minimized",
        "omitted": False,
        "reason": None,
        "states": [0, 1, 2],
        "start": 0,
        "accepting": [2],
        "sink": 1,
        "edges": expected_edges,
    }
    dfa_graph = graph_json(dfa)
    assert dfa_graph["kind"] == "dfa"
    assert dfa_graph["sink"] == dfa.sink


def test_nfa_epsilon_edges_are_labelled() -> None:
    nfa, _, _ = compiled("a*")
    graph = graph_json(nfa)
    labels = [e["label"] for e in graph["edges"]]  # type: ignore[attr-defined]
    assert EPSILON_LABEL in labels
    assert "a" in labels
    expected = {(s, t) for s in range(nfa.num_states) for t in nfa.epsilon[s]}
    got = {
        (e["from"], e["to"])
        for e in graph["edges"]  # type: ignore[attr-defined]
        if e["label"] == EPSILON_LABEL
    }
    assert got == expected


@pytest.mark.parametrize(
    "pattern", ["a", "a|b", "(a|b)*abb", "[^a-c]x", BS + "w+" + BS + "d?", ".*" + BS + "n", ""]
)
def test_dfa_edges_cover_transition_function(pattern: str) -> None:
    _, dfa, minimized = compiled(pattern)
    for automaton in (dfa, minimized):
        graph = graph_json(automaton)
        pairs = {(e["from"], e["to"]) for e in graph["edges"]}  # type: ignore[attr-defined]
        expected = {
            (s, automaton.step(s, c)) for s in range(automaton.num_states) for c in range(128)
        }
        assert pairs == expected
        assert len(pairs) == len(graph["edges"])  # type: ignore[arg-type]
        keys = [(e["from"], e["to"]) for e in graph["edges"]]  # type: ignore[attr-defined]
        assert keys == sorted(keys)


@pytest.mark.parametrize(
    ("codes", "label"),
    [
        ({97}, "a"),
        ({97, 98}, "[ab]"),  # two codes are bracketed, never a bare "ab"
        ({0, 1}, "[" + BS + "x00" + BS + "x01]"),
        ({120, 121, 122}, "x-z"),
        ({97, 98, 99}, "a-c"),
        ({10}, BS + "n"),
        ({9}, BS + "t"),
        ({13}, BS + "r"),
        ({0}, BS + "x00"),
        ({31}, BS + "x1F"),
        ({32}, BS + "x20"),
        ({127}, BS + "x7F"),
        ({92}, BS + BS),
        ({45}, BS + "-"),
        ({93}, BS + "]"),
        ({94}, BS + "^"),
        (set(range(128)), "any"),
        (set(range(128)) - {10}, "any except " + BS + "n"),
        (set(range(128)) - {97, 98, 99}, "[^a-c]"),
        ({97, 99}, "[ac]"),
        ({48, 49, 50, 51, 97, 98, 99}, "[0-3a-c]"),
        (set(range(0, 32)) | {127}, "[^" + BS + "x20-~]"),  # complement is one run
        (set(range(0, 32)) | {65, 127}, "[^" + BS + "x20-@B-~]"),
        ({0, 10, 97}, "[" + BS + "x00" + BS + "na]"),  # equal run counts: positive form
        (set(range(128)) - set(range(48, 58)) - {95}, "[^0-9_]"),
    ],
)
def test_describe_codes(codes: set[int], label: str) -> None:
    assert describe_codes(frozenset(codes)) == label
    assert printable(label)


def test_render_code_is_printable_and_unique() -> None:
    rendered = [render_code(c) for c in range(128)]
    assert len(set(rendered)) == 128
    assert all(printable(r) and r.isascii() for r in rendered)
    assert all(r != " " for r in rendered)


@pytest.mark.parametrize("bad", [-1, 128, True, "a"])
def test_render_code_rejects_bad_values(bad: object) -> None:
    with pytest.raises(ValueError, match="0..127"):
        render_code(bad)  # type: ignore[arg-type]


def test_describe_codes_rejects_empty_and_out_of_range() -> None:
    with pytest.raises(ValueError, match="empty"):
        describe_codes(frozenset())
    with pytest.raises(ValueError, match="0..127"):
        describe_codes(frozenset({128}))


def test_graph_json_rejects_other_objects() -> None:
    with pytest.raises(TypeError):
        graph_json("a")  # type: ignore[arg-type]


def test_state_limit_boundary() -> None:
    # a{148}: 149 path states + sink = 150 DFA states (allowed); a{149}: 151 (omitted).
    _, dfa, minimized = compiled("a{100}a{48}")
    assert dfa.num_states == DIAGRAM_STATE_LIMIT
    assert graph_json(dfa)["omitted"] is False
    assert graph_json(minimized)["omitted"] is False
    nfa, dfa, minimized = compiled("a{100}a{49}")
    assert dfa.num_states == DIAGRAM_STATE_LIMIT + 1
    for automaton in (nfa, dfa, minimized):
        graph = graph_json(automaton)
        assert graph["omitted"] is True
        assert graph["states"] == []
        assert graph["edges"] == []
        assert graph["accepting"] == []
        assert graph["start"] is None
        assert graph["sink"] is None
        reason = graph["reason"]
        assert isinstance(reason, str)
        assert printable(reason)
        assert "150 states" in reason


def _fanout_dfa(extra: bool) -> MinimizedDFA:
    """100 states, each moving to 10 distinct targets (11 for state 0 when ``extra``)."""
    count = 100
    table = []
    for state in range(count):
        width = 11 if (extra and state == 0) else 10
        table.append(tuple((state + (code % width)) % count for code in range(128)))
    return MinimizedDFA(
        num_states=count,
        accepting=frozenset({0}),
        classes=tuple(frozenset({c}) for c in range(128)),
        class_of=tuple(range(128)),
        table=tuple(table),
        sink=None,
    )


def test_edge_limit_boundary() -> None:
    at_limit = graph_json(_fanout_dfa(extra=False))
    assert at_limit["omitted"] is False
    assert len(at_limit["edges"]) == DIAGRAM_EDGE_LIMIT  # type: ignore[arg-type]
    over = graph_json(_fanout_dfa(extra=True))
    assert over["omitted"] is True
    assert over["reason"] == (
        "diagram omitted: 1001 grouped edges exceed the diagram limit of 1000 edges"
    )


def test_diagram_omission_does_not_change_verdict() -> None:
    report = compare_patterns("a{100}a{60}", "a{100}a{60}|b")
    assert report.status == "COMPLETE"
    assert report.relation == "expanded"
    assert report.added.witness == "b"
    graphs = report.to_dict()["graphs"]
    assert graphs["old"]["dfa"]["omitted"] is True  # type: ignore[index]
    assert graphs["old"]["nfa"]["omitted"] is True  # type: ignore[index]


@pytest.mark.parametrize(
    "pattern",
    [
        BS + "x00|" + BS + "x1f|" + BS + "x7f",
        "[" + BS + "x00-" + BS + "x1f]*",
        BS + "s+" + BS + "S",
        "[" + BS + "]" + BS + "[" + BS + "-" + BS + BS + "^]",
        ".",
        BS + "W" + BS + "D",
    ],
)
def test_labels_never_contain_raw_control_characters(pattern: str) -> None:
    report = compare_patterns(pattern, "a")
    text = json.dumps(report.to_dict()["graphs"], ensure_ascii=False)
    assert printable(text.replace("\n", ""))
    assert "\n" not in text
    for side in ("old", "new"):
        for kind in ("nfa", "dfa", "minimized"):
            for edge in report.to_dict()["graphs"][side][kind]["edges"]:  # type: ignore[index]
                assert printable(edge["label"])


def test_graph_output_is_deterministic() -> None:
    first = json.dumps(compare_patterns("(a|b)*abb", BS + "w+").to_dict()["graphs"])
    second = json.dumps(compare_patterns("(a|b)*abb", BS + "w+").to_dict()["graphs"])
    assert first == second
