"""Independent QA acceptance tests for T05 (FR-006 CMP-01 witnesses / shortestness / tie
order, FR-007 CMP-02 equivalence / inclusion / unknown, FR-014 report schema, NFR-001,
NFR-003 determinism) plus bounded graph JSON (D-044) and analyze_patterns (D-046).

Derived from docs/SRS.md (Behavior and workflows), docs/LANGUAGE_SPEC.md (Analysis
semantics, Hard initial budgets), docs/architecture/API.md (ComparisonReport),
docs/DECISIONS.md (D-009..D-011, D-035..D-046) and the public docstrings of
regex_change.analysis. Written without reading the developer's T05 unit tests.

Independent oracles used here:
- A reference product BFS written here over the UNMINIMIZED subset DFAs returned by the
  public ``compile_pattern``: it steps every one of the 128 codes in ascending order,
  never prunes, checks acceptance in discovery order and keeps the first parent. It gives
  the shortest, lexicographically first added/removed witness or proves none exists.
- Python ``re.fullmatch(p, s, re.ASCII)`` run ONLY as a bounded test oracle inside a
  time-limited subprocess (list argv, ``-I``, JSON data on stdin, never interpolated into
  a command line). It enumerates EVERY string over all 128 codes up to length 2 in
  shortlex order (exhaustive) to cross-check the reference BFS, and verifies each reported
  witness is accepted by exactly the expected side.
Finite enumeration checks the implementation; it is not a universal proof.
Sample patterns are data; nothing here is evaluated or passed to a shell.

This file intentionally contains no backslash characters: backslashes are built with
``chr(92)`` (pattern helper ``P`` maps ``%`` to a backslash) and controls with ``chr``.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from collections import deque
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any, cast

import pytest

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.analysis.compare import (
    Analysis,
    InvalidPatternsError,
    analyze_patterns,
    compare_patterns,
)
from regex_change.analysis.graphs import graph_json
from regex_change.analysis.report import ComparisonReport, canonical_json
from regex_change.automata import DFA, NFA, MinimizedDFA, compile_pattern
from regex_change.language import PatternError, parse

ROOT = Path(__file__).resolve().parents[2]
ORACLE_TIMEOUT = 180
BS = chr(92)
NUL = chr(0)
NL = chr(10)
DEL = chr(127)


def P(text: str) -> str:
    """Pattern helper: ``%`` stands for one backslash (no literal % used in patterns)."""
    return text.replace("%", BS)


EMPTY_LANG = P("[^%x00-%x7F]")  # complement of all ASCII: the empty language

# ----------------------------------------------------------------------------- oracle

_ENUM_SCRIPT = """
import json, re, sys, warnings
warnings.simplefilter("ignore")
data = json.load(sys.stdin)
strs = [""] + [chr(a) for a in range(128)]
strs += [chr(a) + chr(b) for a in range(128) for b in range(128)]
out = []
for old, new in data:
    ro = re.compile(old, re.ASCII)
    rn = re.compile(new, re.ASCII)
    added = None
    removed = None
    for s in strs:
        mo = ro.fullmatch(s) is not None
        mn = rn.fullmatch(s) is not None
        if mn and not mo and added is None:
            added = s
        if mo and not mn and removed is None:
            removed = s
        if added is not None and removed is not None:
            break
    out.append([added, removed])
json.dump(out, sys.stdout)
"""

_MATCH_SCRIPT = """
import json, re, sys, warnings
warnings.simplefilter("ignore")
data = json.load(sys.stdin)
out = []
for p, strings in data:
    rx = re.compile(p, re.ASCII)
    out.append([rx.fullmatch(s) is not None for s in strings])
json.dump(out, sys.stdout)
"""


def _run_py(script: str, payload: object) -> Any:
    proc = subprocess.run(
        [sys.executable, "-I", "-c", script],
        input=json.dumps(payload, ensure_ascii=True),
        capture_output=True,
        text=True,
        timeout=ORACLE_TIMEOUT,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


def _enum_short(pairs: list[tuple[str, str]]) -> list[tuple[str | None, str | None]]:
    """Shortlex-first (added, removed) among ALL strings of length <= 2 over 128 codes."""
    result = _run_py(_ENUM_SCRIPT, [[o, n] for o, n in pairs])
    assert isinstance(result, list)
    assert len(result) == len(pairs)
    return [(r[0], r[1]) for r in result]


def _re_matches(items: list[tuple[str, list[str]]]) -> list[list[bool]]:
    result = _run_py(_MATCH_SCRIPT, [[p, s] for p, s in items])
    assert isinstance(result, list)
    assert len(result) == len(items)
    return cast(list[list[bool]], result)


# ------------------------------------------------------------- reference product BFS


class Ref:
    """Reference shortlex witnesses from an unpruned product BFS over 128 codes."""

    def __init__(self, added: str | None, removed: str | None, pairs: int, exhausted: bool) -> None:
        self.added = added
        self.removed = removed
        self.pairs = pairs
        self.exhausted = exhausted


def _ref(old: str, new: str) -> Ref:
    do = compile_pattern(old, Budget()).dfa
    dn = compile_pattern(new, Budget()).dfa
    start = (do.start, dn.start)
    parent: dict[tuple[int, int], tuple[tuple[int, int], int] | None] = {start: None}
    queue: deque[tuple[int, int]] = deque([start])
    added: str | None = None
    removed: str | None = None

    def path(pair: tuple[int, int]) -> str:
        out: list[str] = []
        link = parent[pair]
        while link is not None:
            prev, code = link
            out.append(chr(code))
            link = parent[prev]
        return "".join(reversed(out))

    while queue:
        pair = queue.popleft()
        o, n = pair
        oa, na = do.is_accepting(o), dn.is_accepting(n)
        if na and not oa and added is None:
            added = path(pair)
        if oa and not na and removed is None:
            removed = path(pair)
        if added is not None and removed is not None:
            return Ref(added, removed, len(parent), False)
        for code in range(128):
            nxt = (do.step(o, code), dn.step(n, code))
            if nxt not in parent:
                parent[nxt] = (pair, code)
                queue.append(nxt)
    return Ref(added, removed, len(parent), True)


def _shortlex_key(s: str) -> tuple[int, list[int]]:
    return (len(s), [ord(c) for c in s])


# ---------------------------------------------------------------------- corpus

# (old, new, expected added, expected removed), hand-derived from the spec semantics.
CORPUS: list[tuple[str, str, str | None, str | None]] = [
    ("a|b", "[ab]", None, None),
    ("a", "a|b", "b", None),
    ("a*", "a+", None, ""),
    ("a", "b", "b", "a"),
    ("", "()", None, None),
    ("a{2}", "aa", None, None),
    ("", EMPTY_LANG, None, ""),
    (EMPTY_LANG, EMPTY_LANG, None, None),
    (EMPTY_LANG, "a", "a", None),
    (".", P("[^%n]"), None, None),
    (".", P("[%x00-%x7f]"), NL, None),
    (P("[%x00-%x7f]"), P("[%x01-%x7f]"), None, NUL),
    ("[A-Za-z]", "[a-z]", None, "A"),
    ("[a-z]", "[A-Za-z]", "A", None),
    ("[a-c]", "[b-d]", "d", "a"),
    (P("%d"), "[0-9]", None, None),
    (P("%w"), "[A-Za-z0-9_]", None, None),
    (P("%s"), P("[ %t%n%r%x0b%x0c]"), None, None),
    (P("%S"), P("[^%s]"), None, None),
    (P("%D"), "[0-9]", "0", NUL),
    ("a{3,5}", "a{3}|a{4}|a{5}", None, None),
    ("a{2,}", "aa+", None, None),
    ("a{0,2}", "a?a?", None, None),
    ("(ab)*", "(ab)*ab|", None, None),
    ("a{100}", "a{99}", "a" * 99, "a" * 100),
    ("a{50}b", "a{50}c", "a" * 50 + "c", "a" * 50 + "b"),
    ("(a|b)*", "(a*b*)*", None, None),
    ("a(ba)*", "(ab)*a", None, None),
    ("(a|b)c", "ac|bc", None, None),
    ("a|a", "a", None, None),
    ("(a*)*", "a*", None, None),
    ("x?", "|x", None, None),
    ("a{0}", "", None, None),
    ("a{1}", "a", None, None),
    ("a b", P("a%x20b"), None, None),
    (P("[%x00%n]"), "", "", NUL),
    ("[ -~]", "[!-~]", None, " "),
    (P("%x7f"), "a", "a", DEL),
    ("<b>", "<i>", "<i>", "<b>"),
    ("[a&&b]", "[ab&]", None, None),
    (P("%."), "[.]", None, None),
    (P("%*"), "[*]", None, None),
    (P("%%"), P("[%%]"), None, None),
    (P("%t"), P("%x09"), None, None),
    (P("%r%n"), P("%x0d%x0A"), None, None),
    ("a.b", P("a[^%x00]b"), "a" + NL + "b", "a" + NUL + "b"),
    (".*", P("[^%n]*"), None, None),
    (".*", P("(.|%n)*"), NL, None),
    ("a*", "a*b?", "b", None),
    ("(a|b){3}", "[ab][ab][ab]", None, None),
    ("[a-z]{2}", "[a-y][a-z]", None, "za"),
    ("[0-9]+", "[1-9][0-9]*|0", None, "00"),
    (P("%[%]"), P("[%[][%]]"), None, None),
    (P("%-"), P("[%-]"), None, None),
    ("a{2,3}", "a{3,4}", "aaaa", "aa"),
    ("", "a*", "a", None),
    (P("%x00"), P("%x01"), chr(1), NUL),
    (P("(%n|%r)+"), P("[%n%r]*"), "", None),
    ("[ab]*a[ab]{4}", "[ab]*a[ab]{3}", "aaaa", "abaaa"),
]


def _rand_pattern(rng: random.Random, depth: int = 0) -> str:
    atoms = ["a", "b", "c", ".", "[ab]", "[^a]", "[a-c]", P("%d"), " "]
    parts: list[str] = []
    for _ in range(rng.randint(1, 3)):
        if depth < 2 and rng.random() < 0.3:
            inner = "|".join(_rand_pattern(rng, depth + 1) for _ in range(rng.randint(1, 3)))
            atom = "(" + inner + ")"
        else:
            atom = rng.choice(atoms)
        atom += rng.choice(["", "", "", "*", "+", "?", "{2}", "{0,2}", "{1,3}", "{2,}"])
        parts.append(atom)
    return "".join(parts)


def _mutate(rng: random.Random, pattern: str) -> str:
    choice = rng.randint(0, 4)
    if choice == 0:
        return pattern + rng.choice(["?", "*", "a", "|b", "|"])
    if choice == 1:
        return "(" + pattern + ")" + rng.choice(["?", "+", "{1,2}"])
    if choice == 2:
        return pattern.replace("a", "b", 1)
    if choice == 3:
        return pattern + "|" + _rand_pattern(rng)
    return pattern


def _random_pairs(seed: int, count: int) -> list[tuple[str, str]]:
    rng = random.Random(seed)  # noqa: S311 - deterministic test data, not crypto
    pairs: list[tuple[str, str]] = []
    while len(pairs) < count:
        old = _rand_pattern(rng)
        new = _mutate(rng, old) if rng.random() < 0.5 else _rand_pattern(rng)
        try:
            compile_pattern(old, Budget())
            compile_pattern(new, Budget())
        except (PatternError, BudgetExceeded):  # keep only pairs that compile in budget
            continue
        pairs.append((old, new))
    return pairs


RANDOM_PAIRS = _random_pairs(20261114, 70)

# ------------------------------------------------------------------------- helpers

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
GRAPH_KEYS = {"kind", "omitted", "reason", "states", "start", "accepting", "sink", "edges"}
SIDE_METRIC_KEYS = {"nfa_states", "dfa_states", "minimized_states"}


class CountingClock:
    """Count-based fake clock: 0.0 for the first ``trip_after`` reads, then 1000.0."""

    def __init__(self, trip_after: int | None) -> None:
        self.trip_after = trip_after
        self.reads = 0

    def __call__(self) -> float:
        self.reads += 1
        if self.trip_after is not None and self.reads > self.trip_after:
            return 1000.0
        return 0.0


def _relation(added: str | None, removed: str | None) -> tuple[str, bool, bool, bool]:
    if added is None and removed is None:
        return "equivalent", True, True, True
    if removed is None:
        return "expanded", False, True, False
    if added is None:
        return "narrowed", False, False, True
    return "changed", False, False, False


def _assert_complete_matches(
    report: ComparisonReport, added: str | None, removed: str | None
) -> None:
    d = report.to_dict()
    assert d["status"] == "COMPLETE"
    assert d["added"] == {"complete": True, "witness": added}
    assert d["removed"] == {"complete": True, "witness": removed}
    rel, eq, osn, nso = _relation(added, removed)
    assert (d["relation"], d["equivalent"], d["old_subset_new"], d["new_subset_old"]) == (
        rel,
        eq,
        osn,
        nso,
    )
    assert d["reason"] is None
    assert cast(dict[str, Any], d["metrics"])["partial"] is False


def _assert_inconclusive_sound(report: ComparisonReport, ref: Ref, *texts: str) -> None:
    d = report.to_dict()
    assert d["status"] == "INCONCLUSIVE"
    for key in ("relation", "equivalent", "old_subset_new", "new_subset_old"):
        assert d[key] is None, key
    metrics = cast(dict[str, Any], d["metrics"])
    assert metrics["partial"] is True
    reason = d["reason"]
    assert isinstance(reason, str)
    assert reason
    assert reason.isascii()
    assert all(32 <= ord(ch) <= 126 for ch in reason)
    for text in texts:
        if len(text) >= 3:
            assert text not in reason
    for name, truth in (("added", ref.added), ("removed", ref.removed)):
        direction = cast(dict[str, Any], d[name])
        if direction["complete"]:
            assert direction["witness"] == truth, name
        else:
            assert direction["witness"] is None, name


def _limited(old: str, new: str, **kwargs: Any) -> ComparisonReport:
    return compare_patterns(old, new, budget=Budget(**kwargs))


# =================================================================== CMP-01 witnesses


@pytest.fixture(scope="module")
def corpus_refs() -> dict[tuple[str, str], Ref]:
    return {(o, n): _ref(o, n) for o, n, _a, _r in CORPUS}


@pytest.fixture(scope="module")
def random_refs() -> dict[tuple[str, str], Ref]:
    return {pair: _ref(*pair) for pair in RANDOM_PAIRS}


def test_reference_bfs_agrees_with_hand_expectations(
    corpus_refs: dict[tuple[str, str], Ref],
) -> None:
    for old, new, added, removed in CORPUS:
        ref = corpus_refs[(old, new)]
        assert (ref.added, ref.removed) == (added, removed), (old, new)


def test_reference_bfs_agrees_with_exhaustive_re_enumeration(
    corpus_refs: dict[tuple[str, str], Ref],
    random_refs: dict[tuple[str, str], Ref],
) -> None:
    pairs = list(corpus_refs) + [p for p in random_refs if p not in corpus_refs]
    short = _enum_short(pairs)
    refs = {**corpus_refs, **random_refs}
    for pair, (s_added, s_removed) in zip(pairs, short, strict=True):
        ref = refs[pair]
        for truth, found in ((ref.added, s_added), (ref.removed, s_removed)):
            if truth is not None and len(truth) <= 2:
                assert found == truth, pair
            else:
                assert found is None, pair


@pytest.mark.parametrize(("old", "new", "added", "removed"), CORPUS)
def test_corpus_witnesses_and_relation(
    old: str, new: str, added: str | None, removed: str | None
) -> None:
    report = compare_patterns(old, new)
    _assert_complete_matches(report, added, removed)


def test_random_pairs_match_reference(random_refs: dict[tuple[str, str], Ref]) -> None:
    relations: set[str] = set()
    for (old, new), ref in random_refs.items():
        report = compare_patterns(old, new)
        _assert_complete_matches(report, ref.added, ref.removed)
        relations.add(cast(str, report.relation))
        if ref.exhausted:
            # Pruned search over minimized DFAs never visits more than the unpruned
            # reachable product of the unminimized DFAs.
            assert 1 <= report.metrics.visited_pairs <= ref.pairs
    # The seeded corpus exercises every relation.
    assert relations == {"equivalent", "expanded", "narrowed", "changed"}


def test_witnesses_verified_by_re_subprocess(
    corpus_refs: dict[tuple[str, str], Ref],
    random_refs: dict[tuple[str, str], Ref],
) -> None:
    items: list[tuple[str, list[str]]] = []
    expect: list[list[bool]] = []
    for old, new in list(corpus_refs) + list(random_refs):
        d = compare_patterns(old, new).to_dict()
        added = cast(dict[str, Any], d["added"])["witness"]
        removed = cast(dict[str, Any], d["removed"])["witness"]
        ws = [w for w in (added, removed) if w is not None]
        if not ws:
            continue
        items.append((old, ws))
        items.append((new, ws))
        exp_old = [w == removed for w in ws]
        expect.append(exp_old)
        expect.append([not e for e in exp_old])
    got = _re_matches(items)
    assert got == expect


def test_empty_string_witness_distinct_from_null() -> None:
    r1 = compare_patterns("a*", "a+").to_dict()
    assert cast(dict[str, Any], r1["removed"])["witness"] == ""
    assert cast(dict[str, Any], r1["added"])["witness"] is None
    text = canonical_json(compare_patterns("a*", "a+"))
    assert '"removed":{"complete":true,"witness":""}' in text
    assert '"added":{"complete":true,"witness":null}' in text


def test_tie_order_by_ascii_code() -> None:
    cases = [
        (P("[%x00-%x7f]"), "[b]", NUL),  # NUL first
        ("[A-Za-z]", "q", "A"),  # uppercase before lowercase
        ("[a-zA-Z0-9]", "q", "0"),  # digits before uppercase
        (P("[ -~%t]"), "q", chr(9)),  # TAB (9) before space (32)
        ("[~!]", "q", "!"),  # 33 before 126
        (P("[%x7f%x7e]"), "q", "~"),  # 126 before DEL
        ("(b|a)(b|a)", "q", "aa"),  # position by position
        ("ba|ab|a", "q", "a"),  # shorter first regardless of order
    ]
    for old, new, removed in cases:
        report = compare_patterns(old, new)
        assert report.removed.witness == removed, (old, new)


def test_long_witness_and_controls_in_witness() -> None:
    report = compare_patterns(P("a{100}%x00"), "a{100}")
    assert report.removed.witness == "a" * 100 + NUL
    assert report.added.witness == "a" * 100
    text = canonical_json(report)
    assert text.isascii()
    assert BS + "u0000" in text
    assert NUL not in text


# ===================================================== CMP-02 relations / inclusion


def test_relation_boolean_mapping_all_four() -> None:
    table = {
        ("a|b", "[ab]"): ("equivalent", True, True, True),
        ("a", "a|b"): ("expanded", False, True, False),
        ("a*", "a+"): ("narrowed", False, False, True),
        ("a", "b"): ("changed", False, False, False),
    }
    for (old, new), expected in table.items():
        r = compare_patterns(old, new)
        assert (r.relation, r.equivalent, r.old_subset_new, r.new_subset_old) == expected


def test_empty_language_comparisons() -> None:
    r = compare_patterns(EMPTY_LANG, EMPTY_LANG)
    assert r.relation == "equivalent"
    r = compare_patterns(EMPTY_LANG, "")
    assert (r.relation, r.added.witness, r.removed.witness) == ("expanded", "", None)
    r = compare_patterns(".*", EMPTY_LANG)
    assert (r.relation, r.removed.witness) == ("narrowed", "")
    r = compare_patterns(P("[^%x00-%x7f]a"), EMPTY_LANG)
    assert r.relation == "equivalent"


def test_product_limit_n_versus_n_plus_one(corpus_refs: dict[tuple[str, str], Ref]) -> None:
    checked = 0
    for old, new, added, removed in CORPUS:
        base = compare_patterns(old, new)
        v = base.metrics.visited_pairs
        if v < 2:
            continue
        at = _limited(old, new, product_pair_limit=v)
        _assert_complete_matches(at, added, removed)
        assert at.metrics.visited_pairs == v
        assert at.limits["product_pairs"] == v
        below = _limited(old, new, product_pair_limit=v - 1)
        _assert_inconclusive_sound(below, corpus_refs[(old, new)], old, new)
        assert below.metrics.visited_pairs == v - 1
        assert below.relation is None
        assert below.equivalent is None
        checked += 1
    assert checked >= 20


def test_product_limit_sweep_retains_true_witnesses() -> None:
    old, new = "b", "[ab]*a[ab]{7}"
    ref = _ref(old, new)
    assert (ref.added, ref.removed) == ("a" * 8, "b")
    v = compare_patterns(old, new).metrics.visited_pairs
    seen_removed_only = False
    previous_found: set[str] = set()
    limits = sorted({1, 2, 3, 4, 5, 8, 13, 50, 100, v // 2, v - 2, v - 1, v})
    for limit in limits:
        r = _limited(old, new, product_pair_limit=limit)
        if limit >= v:
            _assert_complete_matches(r, ref.added, ref.removed)
            continue
        _assert_inconclusive_sound(r, ref)
        assert r.metrics.visited_pairs == limit
        found = {n for n, dr in (("added", r.added), ("removed", r.removed)) if dr.complete}
        assert previous_found <= found  # monotone: a found witness stays found
        previous_found = found
        if found == {"removed"}:
            seen_removed_only = True
    assert seen_removed_only


def test_limit_one_pair_keeps_epsilon_witness() -> None:
    r = _limited("", "a", product_pair_limit=1)
    assert r.status == "INCONCLUSIVE"
    assert r.removed.complete is True
    assert r.removed.witness == ""
    assert r.added.complete is False
    assert r.added.witness is None
    assert r.metrics.visited_pairs == 1


@pytest.mark.parametrize(
    ("old", "new"),
    [("a|b", "[ab]"), ("(a|b)*", "(a*b*)*"), ("a{3,5}", "a{3}|a{4}|a{5}"), ("a", "b")],
)
def test_nfa_and_dfa_limits_n_versus_n_plus_one(old: str, new: str) -> None:
    ref = _ref(old, new)
    base = compare_patterns(old, new)
    om, nm = base.metrics.old, base.metrics.new
    assert om.nfa_states is not None
    assert nm.nfa_states is not None
    assert om.dfa_states is not None
    assert nm.dfa_states is not None
    max_nfa = max(om.nfa_states, nm.nfa_states)
    max_dfa = max(om.dfa_states, nm.dfa_states)
    _assert_complete_matches(_limited(old, new, nfa_state_limit=max_nfa), ref.added, ref.removed)
    _assert_complete_matches(_limited(old, new, dfa_state_limit=max_dfa), ref.added, ref.removed)
    for kwargs in ({"nfa_state_limit": max_nfa - 1}, {"dfa_state_limit": max_dfa - 1}):
        r = _limited(old, new, **kwargs)
        _assert_inconclusive_sound(r, ref, old, new)
        assert r.relation != "equivalent"
        assert r.metrics.visited_pairs == 0
        assert not r.added.complete
        assert not r.removed.complete


def test_limit_metrics_null_for_unfinished_stages() -> None:
    # Old side trips its NFA budget: nothing is built for old.
    r = _limited("abcdefgh", "a", nfa_state_limit=5)
    d = r.to_dict()
    m = cast(dict[str, Any], d["metrics"])
    assert m["old"] == {"nfa_states": None, "dfa_states": None, "minimized_states": None}
    assert m["visited_pairs"] == 0
    graphs = cast(dict[str, Any], d["graphs"])
    assert graphs["old"] is None
    if m["new"]["nfa_states"] is None:
        assert graphs["new"] is None
    # New side trips its DFA budget: NFA size still reported, later stages null.
    r = _limited("a", "abcdefgh", dfa_state_limit=5)
    d = r.to_dict()
    m = cast(dict[str, Any], d["metrics"])
    assert r.status == "INCONCLUSIVE"
    assert m["old"]["nfa_states"] == 2
    assert m["old"]["minimized_states"] is not None
    assert isinstance(m["new"]["nfa_states"], int)
    assert m["new"]["dfa_states"] is None
    assert m["new"]["minimized_states"] is None
    graphs = cast(dict[str, Any], d["graphs"])
    new_graphs = graphs["new"]
    assert new_graphs is not None
    assert new_graphs["nfa"] is not None
    assert new_graphs["dfa"] is None
    assert new_graphs["minimized"] is None
    assert cast(dict[str, Any], d["limits"])["dfa_states"] == 5


def test_lowered_limits_never_yield_equivalent() -> None:
    identities = [("(a|b)*", "(a*b*)*"), ("a(ba)*", "(ab)*a"), ("a{2,}", "aa+")]
    for old, new in identities:
        base = compare_patterns(old, new)
        assert base.relation == "equivalent"
        v = base.metrics.visited_pairs
        # A limit of N pairs is enough when the pruned product has at most N pairs (for
        # (a|b)* vs (a*b*)* the product is a single pair), so lower it below the need.
        for kwargs in (
            {"product_pair_limit": v - 1} if v >= 2 else {"nfa_state_limit": 2},
            {"nfa_state_limit": 1},
            {"dfa_state_limit": 1},
            {"clock": CountingClock(1)},
        ):
            r = _limited(old, new, **kwargs)
            assert r.status == "INCONCLUSIVE"
            assert r.relation is None
            assert r.equivalent is None
            assert r.old_subset_new is None
            assert r.new_subset_old is None
            assert r.added.witness is None
            assert r.removed.witness is None


def _deadline_sweep(old: str, new: str) -> list[tuple[int, ComparisonReport]]:
    counter = CountingClock(None)
    compare_patterns(old, new, budget=Budget(clock=counter))
    total = counter.reads
    assert total >= 3
    ks = {1, 2, 3, 4, 5, total // 4, total // 2}
    ks.update(range(max(1, total - 12), total + 1))
    out = []
    for k in sorted(ks):
        out.append((k, compare_patterns(old, new, budget=Budget(clock=CountingClock(k)))))
    return out


def test_fake_clock_deadline_sweep_is_sound() -> None:
    old, new = "b", "[ab]*a[ab]{9}"
    ref = _ref(old, new)
    assert (ref.added, ref.removed) == ("a" * 10, "b")
    results = _deadline_sweep(old, new)
    statuses = [r.status for _k, r in results]
    assert statuses[0] == "INCONCLUSIVE"
    assert statuses[-1] == "COMPLETE"
    # Monotone: once a budget is large enough to complete, larger budgets complete too.
    first_complete = statuses.index("COMPLETE")
    assert all(s == "COMPLETE" for s in statuses[first_complete:])
    product_stage = False
    for _k, r in results:
        if r.status == "COMPLETE":
            _assert_complete_matches(r, ref.added, ref.removed)
        else:
            _assert_inconclusive_sound(r, ref, old, new)
            if r.metrics.new.minimized_states is not None:
                product_stage = True
                assert r.metrics.old.minimized_states is not None
    assert product_stage, "no sweep point tripped during the product search"
    # The product-stage deadline retains the early removed witness.
    retained = [r for _k, r in results if r.status == "INCONCLUSIVE" and r.removed.complete]
    assert retained
    assert all(r.removed.witness == "b" for r in retained)
    assert all(r.limits["deadline_seconds"] == 2.0 for _k, r in results)


def test_reason_is_fixed_text_not_echoing_patterns() -> None:
    a = _limited("zqxa", "zqxb", product_pair_limit=1)
    b = _limited("mmmc", "mmmd", product_pair_limit=1)
    assert a.reason is not None
    assert a.reason == b.reason
    assert b.reason is not None
    assert "zqx" not in a.reason
    assert "mmm" not in b.reason
    c = _limited("<script>a", "x", nfa_state_limit=3)
    assert c.reason is not None
    assert "<" not in c.reason
    assert "script" not in c.reason
    d = compare_patterns("kkk|k", "kkk", budget=Budget(clock=CountingClock(1)))
    assert d.reason is not None
    assert "kkk" not in d.reason
    assert d.reason.isascii()


# ====================================================================== invalid input


def test_invalid_input_raises_invalid_patterns_error_with_sides() -> None:
    assert not issubclass(InvalidPatternsError, ValueError)
    bad_old, bad_new = "(?=a)", "[z-a]"
    expected_old = [d.to_dict() for d in _diags(bad_old)]
    expected_new = [d.to_dict() for d in _diags(bad_new)]
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns(bad_old, "a")
    got = [d.to_dict() for d in info.value.diagnostics]
    assert got == [{**d, "side": "old"} for d in expected_old]
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns("a", bad_new)
    got = [d.to_dict() for d in info.value.diagnostics]
    assert got == [{**d, "side": "new"} for d in expected_new]
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns(bad_old, bad_new)
    got = [d.to_dict() for d in info.value.diagnostics]
    assert got == [{**d, "side": "old"} for d in expected_old] + [
        {**d, "side": "new"} for d in expected_new
    ]
    for bad in ("(?=a)", P("(a)%1"), "(?i)a", "^a$", "a*?", "[]", chr(233), "a{4,2}"):
        with pytest.raises(InvalidPatternsError):
            compare_patterns(bad, bad)
        with pytest.raises(InvalidPatternsError):
            analyze_patterns("a", bad)


def _diags(pattern: str) -> tuple[Any, ...]:
    with pytest.raises(PatternError) as info:
        parse(pattern)
    return tuple(info.value.diagnostics)


def test_invalid_wins_over_limits_and_deadline() -> None:
    budgets: list[Callable[[], Budget]] = [
        lambda: Budget(nfa_state_limit=1),
        lambda: Budget(dfa_state_limit=1),
        lambda: Budget(product_pair_limit=1),
        lambda: Budget(clock=CountingClock(1)),
    ]
    for make in budgets:
        with pytest.raises(InvalidPatternsError) as info:
            compare_patterns("a{100}a{100}", "a(", budget=make())
        assert {d.side for d in info.value.diagnostics} == {"new"}
        with pytest.raises(InvalidPatternsError):
            compare_patterns("^", "a{100}", budget=make())


def test_type_errors_for_non_str() -> None:
    with pytest.raises(TypeError):
        compare_patterns(cast(Any, b"a"), "a")
    with pytest.raises(TypeError):
        compare_patterns("a", cast(Any, None))


# ============================================================================ schema


def _check_graph(graph: Any, kind: str) -> None:
    if graph is None:
        return
    assert set(graph) == GRAPH_KEYS
    assert graph["kind"] == kind
    assert isinstance(graph["omitted"], bool)
    if graph["omitted"]:
        assert isinstance(graph["reason"], str)
        assert graph["reason"].isascii()
        assert graph["states"] == []
        assert graph["edges"] == []
        assert graph["accepting"] == []
        assert graph["start"] is None
        assert graph["sink"] is None
    else:
        assert graph["reason"] is None
        assert len(graph["states"]) <= 150
        assert len(graph["edges"]) <= 1000
        for edge in graph["edges"]:
            assert set(edge) == {"from", "to", "label"}
            label = edge["label"]
            assert isinstance(label, str)
            assert label
            assert all(32 <= ord(ch) <= 126 for ch in label), label


def _check_schema(d: Mapping[str, Any]) -> None:
    assert set(d) == TOP_KEYS
    assert d["schema_version"] == "1.0"
    assert d["dialect"] == "ascii-fullmatch-v1"
    assert d["status"] in ("COMPLETE", "INCONCLUSIVE")
    for name in ("added", "removed"):
        assert set(d[name]) == {"complete", "witness"}
        assert isinstance(d[name]["complete"], bool)
    assert set(d["metrics"]) == {"old", "new", "visited_pairs", "partial"}
    for side in ("old", "new"):
        assert set(d["metrics"][side]) == SIDE_METRIC_KEYS
        for value in d["metrics"][side].values():
            assert value is None or (type(value) is int and value >= 1)
    assert type(d["metrics"]["visited_pairs"]) is int
    assert type(d["metrics"]["partial"]) is bool
    assert d["metrics"]["partial"] == (d["status"] == "INCONCLUSIVE")
    assert isinstance(d["diagnostics"], list)
    assert set(d["graphs"]) == {"old", "new"}
    for side in ("old", "new"):
        side_graphs = d["graphs"][side]
        if side_graphs is not None:
            assert set(side_graphs) == {"nfa", "dfa", "minimized"}
            for kind in ("nfa", "dfa", "minimized"):
                _check_graph(side_graphs[kind], kind)
    limits = d["limits"]
    for key, value in {
        "pattern_length": 256,
        "group_depth": 32,
        "repeat_bound": 100,
        "diagram_states": 150,
        "diagram_edges": 1000,
        "trace_length": 4096,
    }.items():
        assert limits[key] == value, key
    for key in ("nfa_states", "dfa_states", "product_pairs", "deadline_seconds"):
        assert key in limits


def test_schema_exact_keys_and_round_trip(corpus_refs: dict[tuple[str, str], Ref]) -> None:
    for old, new in corpus_refs:
        r = compare_patterns(old, new)
        d = r.to_dict()
        _check_schema(d)
        assert d["diagnostics"] == []
        assert "elapsed_ms" not in d
        assert json.loads(json.dumps(d)) == d
        text = canonical_json(r)
        assert text.isascii()
        assert json.loads(text) == d
        assert "elapsed" not in text
        lim = cast(dict[str, Any], d["limits"])
        assert (lim["nfa_states"], lim["dfa_states"], lim["product_pairs"]) == (
            5000,
            2000,
            100000,
        )
        assert lim["deadline_seconds"] == 2.0


def test_schema_for_inconclusive_reports_and_lowered_limit_values() -> None:
    cases: list[tuple[dict[str, Any], str, str]] = [
        ({"product_pair_limit": 2}, "a{20}", "a{21}"),
        ({"nfa_state_limit": 7}, "abcdefgh", "a"),
        ({"dfa_state_limit": 4}, "a", "abcdefgh"),
        ({"clock": CountingClock(1), "deadline_seconds": 1.5}, "a", "b"),
    ]
    for kwargs, old, new in cases:
        budget = Budget(**kwargs)
        r = compare_patterns(old, new, budget=budget)
        d = r.to_dict()
        _check_schema(d)
        assert d["status"] == "INCONCLUSIVE"
        lim = cast(dict[str, Any], d["limits"])
        assert lim["nfa_states"] == budget.limits["nfa_states"]
        assert lim["dfa_states"] == budget.limits["dfa_states"]
        assert lim["product_pairs"] == budget.limits["product_pairs"]
        assert lim["deadline_seconds"] == budget.deadline_seconds
        assert json.loads(canonical_json(r)) == d


def test_elapsed_excluded_from_semantics() -> None:
    a = compare_patterns("a{30}|b", "a{29}|b")
    b = compare_patterns("a{30}|b", "a{29}|b")
    assert canonical_json(a) == canonical_json(b)
    assert a == b
    with_elapsed = a.to_dict(include_elapsed=True)
    assert set(with_elapsed) == TOP_KEYS | {"elapsed_ms"}


_DET_SCRIPT = """
import json, sys
from regex_change.analysis.compare import compare_patterns
from regex_change.analysis.report import canonical_json
data = json.load(sys.stdin)
json.dump([canonical_json(compare_patterns(o, n)) for o, n in data], sys.stdout)
"""


def test_canonical_json_identical_across_hash_seeds() -> None:
    pairs = [(o, n) for o, n, _a, _r in CORPUS] + RANDOM_PAIRS[:20]
    local = [canonical_json(compare_patterns(o, n)) for o, n in pairs]
    payload = json.dumps(pairs, ensure_ascii=True)
    for seed in ("0", "1", "4242"):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed
        proc = subprocess.run(
            [sys.executable, "-c", _DET_SCRIPT],
            input=payload,
            capture_output=True,
            text=True,
            timeout=ORACLE_TIMEOUT,
            check=False,
            env=env,
            cwd=str(ROOT),
        )
        assert proc.returncode == 0, proc.stderr[-2000:]
        assert json.loads(proc.stdout) == local, seed


# ============================================================================ graphs


def _parse_label(label: str) -> frozenset[int]:
    """Decode a D-044/D-046 label back to its code set (independent decoder)."""
    if label == "any":
        return frozenset(range(128))
    prefix = "any except "
    if label.startswith(prefix):
        codes = _parse_items(label[len(prefix) :])
        assert len(codes) == 1
        return frozenset(range(128)) - codes
    if label.startswith("[^") and label.endswith("]"):
        return frozenset(range(128)) - _parse_items(label[2:-1])
    if label.startswith("[") and label.endswith("]"):
        return _parse_items(label[1:-1])
    return _parse_items(label)


def _tokens(text: str) -> Iterator[tuple[int, bool]]:
    """Yield (code, is_plain_hyphen) for each rendered code in ``text``."""
    named = {"t": 9, "n": 10, "r": 13}
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == BS:
            nxt = text[i + 1]
            if nxt == "x":
                yield int(text[i + 2 : i + 4], 16), False
                i += 4
                continue
            if nxt in named:
                yield named[nxt], False
            else:
                assert nxt in BS + "[]-^", text
                yield ord(nxt), False
            i += 2
            continue
        assert ch not in "[]^" + BS, text
        assert ch != " ", text  # space must be rendered as an escape
        yield ord(ch), ch == "-"
        i += 1


def _parse_items(text: str) -> frozenset[int]:
    toks = list(_tokens(text))
    codes: set[int] = set()
    i = 0
    while i < len(toks):
        code, plain = toks[i]
        assert not plain, text
        if i + 2 < len(toks) and toks[i + 1][1]:
            high = toks[i + 2][0]
            assert high - code >= 2, text
            codes.update(range(code, high + 1))
            i += 3
        else:
            codes.add(code)
            i += 1
    return frozenset(codes)


def _check_dfa_graph(graph: Mapping[str, Any], automaton: DFA | MinimizedDFA) -> None:
    assert graph["omitted"] is False
    assert graph["states"] == list(range(automaton.num_states))
    assert graph["start"] == automaton.start
    assert graph["accepting"] == sorted(automaton.accepting)
    assert graph["sink"] == automaton.sink
    grouped: dict[tuple[int, int], set[int]] = {}
    for s in range(automaton.num_states):
        for c in range(128):
            grouped.setdefault((s, automaton.step(s, c)), set()).add(c)
    got: dict[tuple[int, int], frozenset[int]] = {}
    for edge in graph["edges"]:
        key = (edge["from"], edge["to"])
        assert key not in got
        got[key] = _parse_label(edge["label"])
    assert got == {k: frozenset(v) for k, v in grouped.items()}
    assert [(e["from"], e["to"]) for e in graph["edges"]] == sorted(got)


def _check_nfa_graph(graph: Mapping[str, Any], nfa: NFA) -> None:
    assert graph["omitted"] is False
    assert graph["states"] == list(range(nfa.num_states))
    assert graph["start"] == nfa.start
    assert graph["accepting"] == [nfa.accept]
    assert graph["sink"] is None
    labeled: dict[tuple[int, int], set[int]] = {}
    eps: set[tuple[int, int]] = set()
    for s in range(nfa.num_states):
        for codes, t in nfa.labeled[s]:
            labeled.setdefault((s, t), set()).update(codes)
        for t in nfa.epsilon[s]:
            eps.add((s, t))
    got_l: dict[tuple[int, int], frozenset[int]] = {}
    got_e: set[tuple[int, int]] = set()
    for edge in graph["edges"]:
        key = (edge["from"], edge["to"])
        if edge["label"] == "epsilon":
            got_e.add(key)
        else:
            got_l[key] = _parse_label(edge["label"])
    assert got_e == eps
    assert got_l == {k: frozenset(v) for k, v in labeled.items()}


def test_graph_edges_consistent_with_automata() -> None:
    pairs = [(o, n) for o, n, _a, _r in CORPUS if "{100}" not in o and "{50}" not in o]
    for old, new in pairs:
        an = analyze_patterns(old, new)
        graphs = cast(dict[str, Any], an.report.to_dict()["graphs"])
        for name, side in (("old", an.old), ("new", an.new)):
            g = graphs[name]
            assert side.nfa is not None
            assert side.dfa is not None
            assert side.minimized is not None
            if not g["nfa"]["omitted"]:
                _check_nfa_graph(g["nfa"], side.nfa)
            if not g["dfa"]["omitted"]:
                _check_dfa_graph(g["dfa"], side.dfa)
            if not g["minimized"]["omitted"]:
                _check_dfa_graph(g["minimized"], side.minimized)


def test_graph_state_limit_boundary_and_verdict_unchanged() -> None:
    an = analyze_patterns("a{75}", "a{74}b")
    g = cast(dict[str, Any], an.report.to_dict()["graphs"])
    assert an.old.nfa is not None
    assert an.old.nfa.num_states == 150
    assert g["old"]["nfa"]["omitted"] is False
    an2 = analyze_patterns("a{100}a{48}", "a{100}a{49}")
    g2 = cast(dict[str, Any], an2.report.to_dict()["graphs"])
    assert an2.old.dfa is not None
    assert an2.old.dfa.num_states == 150
    assert an2.new.dfa is not None
    assert an2.new.dfa.num_states == 151
    assert g2["old"]["dfa"]["omitted"] is False
    assert g2["new"]["dfa"]["omitted"] is True
    assert g2["new"]["minimized"]["omitted"] is True
    assert "151" in g2["new"]["dfa"]["reason"]
    assert "150" in g2["new"]["dfa"]["reason"]
    assert g2["old"]["nfa"]["omitted"] is True  # 296 NFA states
    ref = _ref("a{100}a{48}", "a{100}a{49}")
    _assert_complete_matches(an2.report, ref.added, ref.removed)
    assert an2.report.added.witness == "a" * 149


def _edge_count(automaton: DFA | MinimizedDFA) -> int:
    return len({(s, automaton.step(s, c)) for s in range(automaton.num_states) for c in range(128)})


def test_graph_edge_limit_matches_independent_count_and_verdict() -> None:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefgh"
    saw_omitted = saw_kept = False
    for k in (18, 20, 22, 24, 26, 30):
        pattern = ".*(" + "|".join(c + c for c in letters[:k]) + ")"
        an = analyze_patterns(pattern, "AA")
        g = cast(dict[str, Any], an.report.to_dict()["graphs"])["old"]
        for kind, auto in (("dfa", an.old.dfa), ("minimized", an.old.minimized)):
            assert auto is not None
            count = _edge_count(auto)
            assert auto.num_states <= 150
            assert g[kind]["omitted"] is (count > 1000), (k, kind, count)
            if count > 1000:
                saw_omitted = True
                assert str(count) in g[kind]["reason"]
                assert "1000" in g[kind]["reason"]
            else:
                saw_kept = True
                _check_dfa_graph(g[kind], auto)
        ref = _ref(pattern, "AA")
        _assert_complete_matches(an.report, ref.added, ref.removed)
    assert saw_omitted
    assert saw_kept


def test_html_looking_input_is_plain_data() -> None:
    an = analyze_patterns("<b>", "<i>&amp;")
    assert an.report.removed.witness == "<b>"
    assert an.report.added.witness == "<i>&amp;"
    text = canonical_json(an.report)
    assert "<b>" in text
    assert "&amp;" in text
    assert "&lt;" not in text
    g = cast(dict[str, Any], an.report.to_dict()["graphs"])
    labels = {e["label"] for e in g["old"]["minimized"]["edges"]}
    assert "<" in labels
    assert ">" in labels


def test_graph_json_direct_labels_escape_controls_and_space() -> None:
    gj = graph_json(compile_pattern(P(" %x00%x7f%t%n%r%%%-%^%[%]"), Budget()).nfa)
    labels = [cast(str, e["label"]) for e in cast(list[dict[str, Any]], gj["edges"])]
    joined = "".join(labels)
    assert all(32 <= ord(ch) <= 126 for ch in joined)
    assert BS + "x20" in joined
    assert BS + "x00" in joined
    assert BS + "x7F" in joined
    assert BS + "t" in joined
    assert BS + "n" in joined
    assert BS + "r" in joined
    assert BS + BS in joined
    assert BS + "-" in joined
    assert BS + "^" in joined
    assert BS + "[" in joined
    assert BS + "]" in joined
    assert " " not in joined


# ================================================================== analyze_patterns


def test_analyze_equals_compare_and_side_products() -> None:
    for old, new, _a, _r in CORPUS[:25]:
        an = analyze_patterns(old, new)
        assert isinstance(an, Analysis)
        rep = compare_patterns(old, new)
        assert an.report == rep
        assert canonical_json(an.report) == canonical_json(rep)
        for side, metrics in ((an.old, rep.metrics.old), (an.new, rep.metrics.new)):
            assert side.ast is not None
            assert side.nfa is not None
            assert side.dfa is not None
            assert side.minimized is not None
            assert metrics.nfa_states == side.nfa.num_states
            assert metrics.dfa_states == side.dfa.num_states
            assert metrics.minimized_states == side.minimized.num_states


def test_analyze_side_products_none_when_limited() -> None:
    an = analyze_patterns("a", "abcdefgh", budget=Budget(dfa_state_limit=5))
    assert an.report.status == "INCONCLUSIVE"
    assert an.old.minimized is not None
    assert an.new.ast is not None
    assert an.new.nfa is not None
    assert an.new.dfa is None
    assert an.new.minimized is None
    an = analyze_patterns("abcdefgh", "a", budget=Budget(nfa_state_limit=5))
    assert an.old.ast is not None
    assert an.old.nfa is None
    assert an.old.dfa is None
    assert an.old.minimized is None
