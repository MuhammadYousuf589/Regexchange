"""Bounded, deterministic graph JSON for NFA, DFA and minimized DFA (data for FR-009/T08).

Shape of one graph::

    {"kind": "nfa" | "dfa" | "minimized",
     "omitted": bool, "reason": str | null,
     "states": [int, ...], "start": int | null, "accepting": [int, ...],
     "sink": int | null,
     "edges": [{"from": int, "to": int, "label": str}, ...]}

Edges are grouped by ``(from, to)``: all codes that move ``from`` to ``to`` form one edge
whose ``label`` describes that character set (see :func:`describe_codes`). NFA epsilon
moves are separate edges labelled ``"epsilon"``. Edges are sorted by ``(from, to)`` with a
character edge before an epsilon edge on the same pair; states and accepting lists are
ascending. Output is a pure function of the automaton, hence deterministic.

Sink handling: DFA and minimized-DFA graphs are complete, so they include the rejecting
sink and every edge into it. ``sink`` names that state (DFA: the empty NFA-subset state;
minimized DFA: the unique dead state; NFA: always ``null``) so a renderer can dim or fold
it. Nothing is hidden silently.

Diagram limit (LANGUAGE_SPEC): a graph with more than 150 states or more than 1000 grouped
edges is *omitted*: ``omitted`` true, empty ``states``/``accepting``/``edges``, ``start``
and ``sink`` null and a fixed-text ``reason`` with the counts. Omission only affects the
diagram, never the comparison verdict.

Labels are printable ASCII only: controls, space, DEL and backslash are escaped
(``\\n``, ``\\r``, ``\\t``, ``\\x00``..``\\x1F``, ``\\x20``, ``\\x7F``, ``\\\\``), and
``[ ] - ^`` are backslash-escaped so ranges and brackets stay unambiguous. Rendering safety
in the UI (HTML escaping) is the renderer's job (T08); these strings never contain raw
control characters.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Literal

from ..automata import DFA, NFA, MinimizedDFA

__all__ = [
    "DIAGRAM_EDGE_LIMIT",
    "DIAGRAM_STATE_LIMIT",
    "EPSILON_LABEL",
    "GraphKind",
    "describe_codes",
    "graph_json",
    "render_code",
]

DIAGRAM_STATE_LIMIT: Final = 150
DIAGRAM_EDGE_LIMIT: Final = 1000
EPSILON_LABEL: Final = "epsilon"

GraphKind = Literal["nfa", "dfa", "minimized"]

_ALPHABET_SIZE: Final = 128
_NAMED: Final[Mapping[int, str]] = MappingProxyType({9: "\\t", 10: "\\n", 13: "\\r"})
_QUOTED: Final = frozenset("\\[]-^")


def render_code(code: int) -> str:
    """Printable-ASCII rendering of one code 0..127 (see module docstring)."""
    if type(code) is not int or not 0 <= code < _ALPHABET_SIZE:
        raise ValueError("code must be an int 0..127")
    if code in _NAMED:
        return _NAMED[code]
    if code <= 32 or code == 127:
        return f"\\x{code:02X}"
    char = chr(code)
    return "\\" + char if char in _QUOTED else char


def _runs(codes: list[int]) -> list[tuple[int, int]]:
    """Maximal ascending runs ``(low, high)`` of sorted distinct codes."""
    runs: list[tuple[int, int]] = []
    for code in codes:
        if runs and runs[-1][1] == code - 1:
            runs[-1] = (runs[-1][0], code)
        else:
            runs.append((code, code))
    return runs


def _items(runs: list[tuple[int, int]]) -> str:
    parts: list[str] = []
    for low, high in runs:
        if high - low >= 2:
            parts.append(f"{render_code(low)}-{render_code(high)}")
        else:
            parts.extend(render_code(c) for c in range(low, high + 1))
    return "".join(parts)


def describe_codes(codes: frozenset[int] | set[int]) -> str:
    """Short human description of a non-empty set of ASCII codes.

    ``"any"`` for all 128 codes; ``"any except X"`` when exactly one code is missing;
    a bare ``"a"`` for one code or ``"a-c"`` for one run of three or more codes; otherwise
    bracketed: ``"[^...]"`` when the complement needs fewer runs, else ``"[...]"`` (so a
    two-code set is ``"[ab]"``). Inside brackets runs of three or more use ``low-high``.
    """
    members = sorted(codes)
    if not members:
        raise ValueError("cannot describe an empty character set")
    if members[0] < 0 or members[-1] >= _ALPHABET_SIZE:
        raise ValueError("codes must be within 0..127")
    present = set(members)
    missing = [c for c in range(_ALPHABET_SIZE) if c not in present]
    if not missing:
        return "any"
    if len(missing) == 1:
        return "any except " + render_code(missing[0])
    runs = _runs(members)
    if len(runs) == 1 and runs[0][1] - runs[0][0] != 1:
        return _items(runs)  # one code, or one run of three or more codes
    missing_runs = _runs(missing)
    if len(missing_runs) < len(runs):
        return "[^" + _items(missing_runs) + "]"
    return "[" + _items(runs) + "]"


def _omitted(kind: GraphKind, reason: str) -> dict[str, object]:
    return {
        "kind": kind,
        "omitted": True,
        "reason": reason,
        "states": [],
        "start": None,
        "accepting": [],
        "sink": None,
        "edges": [],
    }


def _too_many_states(count: int) -> str:
    return (
        f"diagram omitted: {count} states exceed the diagram limit of {DIAGRAM_STATE_LIMIT} states"
    )


def _too_many_edges(count: int) -> str:
    return (
        f"diagram omitted: {count} grouped edges exceed the diagram limit of "
        f"{DIAGRAM_EDGE_LIMIT} edges"
    )


def _graph(
    kind: GraphKind,
    num_states: int,
    start: int,
    accepting: frozenset[int],
    sink: int | None,
    grouped: dict[tuple[int, int], set[int]],
    epsilon: list[tuple[int, int]],
) -> dict[str, object]:
    keys = sorted(set(grouped) | set(epsilon))
    epsilon_set = set(epsilon)
    edges: list[dict[str, object]] = []
    for source, target in keys:
        codes = grouped.get((source, target))
        if codes:
            edges.append({"from": source, "to": target, "label": describe_codes(codes)})
        if (source, target) in epsilon_set:
            edges.append({"from": source, "to": target, "label": EPSILON_LABEL})
    if len(edges) > DIAGRAM_EDGE_LIMIT:
        return _omitted(kind, _too_many_edges(len(edges)))
    return {
        "kind": kind,
        "omitted": False,
        "reason": None,
        "states": list(range(num_states)),
        "start": start,
        "accepting": sorted(accepting),
        "sink": sink,
        "edges": edges,
    }


def graph_json(automaton: NFA | DFA | MinimizedDFA) -> dict[str, object]:
    """Bounded graph payload for one automaton (see module docstring)."""
    if isinstance(automaton, NFA):
        kind: GraphKind = "nfa"
    elif isinstance(automaton, MinimizedDFA):
        kind = "minimized"
    elif isinstance(automaton, DFA):
        kind = "dfa"
    else:
        raise TypeError("graph_json expects an NFA, DFA or MinimizedDFA")
    count = automaton.num_states
    if count > DIAGRAM_STATE_LIMIT:
        return _omitted(kind, _too_many_states(count))
    grouped: dict[tuple[int, int], set[int]] = {}
    epsilon: list[tuple[int, int]] = []
    if isinstance(automaton, NFA):
        for source in range(count):
            for codes, target in automaton.labeled[source]:
                grouped.setdefault((source, target), set()).update(codes)
            epsilon.extend((source, target) for target in set(automaton.epsilon[source]))
        return _graph(
            kind, count, automaton.start, frozenset({automaton.accept}), None, grouped, epsilon
        )
    for source in range(count):
        row = automaton.table[source]
        for index, cls in enumerate(automaton.classes):
            grouped.setdefault((source, row[index]), set()).update(cls)
    return _graph(
        kind, count, automaton.start, automaton.accepting, automaton.sink, grouped, epsilon
    )
