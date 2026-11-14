"""CMP-01/CMP-02: product BFS witnesses, relations and honest limits (FR-006, FR-007).

Python ``re`` appears only as an independent bounded oracle (tests only, D-003). The oracle
enumerates, in shortlex order (length, then ASCII code), every string over all 128 codes up
to length 2 plus every string over a small pattern-relevant alphabet (including code 0,
controls, digits and characters below ``a``) up to length 4, and checks that the reported
witness is exactly the first enumerated string accepted by exactly one side.
"""

from __future__ import annotations

import dataclasses
import functools
import itertools
import json
import os
import re
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

import pytest
from hypothesis import given, reject, settings
from hypothesis import strategies as st

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.analysis.compare import (
    Analysis,
    InvalidPatternsError,
    SearchResult,
    analyze_patterns,
    compare_patterns,
    search_product,
)
from regex_change.analysis.report import ComparisonReport, Direction, canonical_json
from regex_change.automata import (
    MinimizedDFA,
    accepts,
    compile_pattern,
    minimize,
    trace,
)

ROOT = Path(__file__).resolve().parents[2]
BS = chr(92)  # backslash, built with chr() to keep this file free of escape surprises
NUL = chr(0)
DEL = chr(127)

FULL_CODES = [chr(c) for c in range(128)]
SMALL_ALPHABET = [NUL, chr(9), chr(10), " ", "0", "A", "_", "a", "b", "c", DEL]


def shortlex(text: str) -> tuple[int, str]:
    return (len(text), text)


def _space() -> list[str]:
    strings = {"".join(p) for n in range(3) for p in itertools.product(FULL_CODES, repeat=n)}
    strings |= {"".join(p) for n in range(5) for p in itertools.product(SMALL_ALPHABET, repeat=n)}
    return sorted(strings, key=shortlex)


SPACE = _space()
SPACE_SET = frozenset(SPACE)


@functools.cache
def oracle_vector(pattern: str) -> bytes:
    """Acceptance of every SPACE string by Python ``re`` (ASCII full match)."""
    compiled = re.compile(pattern, re.ASCII)
    return bytes(compiled.fullmatch(text) is not None for text in SPACE)


def oracle_first(old: str, new: str) -> tuple[str | None, str | None]:
    """First enumerated (added, removed) witness, or None when none is enumerated."""
    a, b = oracle_vector(old), oracle_vector(new)
    added = next((SPACE[i] for i in range(len(SPACE)) if b[i] and not a[i]), None)
    removed = next((SPACE[i] for i in range(len(SPACE)) if a[i] and not b[i]), None)
    return added, removed


def re_accepts(pattern: str, text: str) -> bool:
    return re.fullmatch(pattern, text, re.ASCII) is not None


def minimal(pattern: str) -> MinimizedDFA:
    budget = Budget()
    return minimize(compile_pattern(pattern, budget).dfa, budget).minimized


def check_direction(
    reported: Direction, oracle: str | None, accepted_by: str, rejected_by: str, strict: bool
) -> None:
    """The reported witness is verified and agrees with the shortlex ``re`` oracle.

    SPACE contains *every* string of length <= 2 over all 128 codes, so a witness of length
    <= 2 must equal the oracle's first witness exactly. For a longer witness the space is
    only partial: it must be accepted by exactly one side and no enumerated witness may
    precede it in shortlex order; in strict mode it must also lie in SPACE (then it equals
    the oracle's first witness). A wrong witness whose true counterpart lies outside SPACE
    is caught by the independent unpruned reference search (``reference_witnesses``).
    """
    assert reported.complete
    witness = reported.witness
    if witness is None:
        assert oracle is None, f"proved empty but oracle found {oracle!r}"
        return
    # Accepted by exactly one side, by re and by the project's own automata/trace.
    assert re_accepts(accepted_by, witness)
    assert not re_accepts(rejected_by, witness)
    assert accepts(minimal(accepted_by), witness)
    assert not accepts(minimal(rejected_by), witness)
    assert trace(minimal(accepted_by), witness).accepted
    if len(witness) <= 2:
        assert oracle == witness  # exhaustive over all 128 codes up to length 2
        return
    assert oracle is not None or not strict, "strict corpus witness must be enumerated"
    assert oracle is None or shortlex(oracle) >= shortlex(witness), (
        f"enumerated witness {oracle!r} precedes reported {witness!r}"
    )
    if strict:
        assert witness in SPACE_SET, f"witness {witness!r} lies outside the enumerated space"
        assert oracle == witness


def reference_witnesses(old: str, new: str) -> tuple[str | None, str | None]:
    """Unpruned reference product BFS over all 128 codes (independent of joint classes).

    Explores the whole reachable product (no pruning, no early stop), checks pairs when
    dequeued, expands codes 0..127 ascending and keeps the first parent.
    """
    a, b = minimal(old), minimal(new)
    start = (a.start, b.start)
    path: dict[tuple[int, int], str] = {start: ""}
    queue = deque([start])
    added: str | None = None
    removed: str | None = None
    while queue:
        pair = queue.popleft()
        old_ok, new_ok = a.is_accepting(pair[0]), b.is_accepting(pair[1])
        if added is None and new_ok and not old_ok:
            added = path[pair]
        if removed is None and old_ok and not new_ok:
            removed = path[pair]
        for code in range(128):
            target = (a.step(pair[0], code), b.step(pair[1], code))
            if target not in path:
                path[target] = path[pair] + chr(code)
                queue.append(target)
    return added, removed


def check_against_oracle(old: str, new: str, *, strict: bool) -> ComparisonReport:
    report = compare_patterns(old, new)
    assert report.status == "COMPLETE"
    added, removed = oracle_first(old, new)
    check_direction(report.added, added, new, old, strict)
    check_direction(report.removed, removed, old, new, strict)
    assert (report.added.witness, report.removed.witness) == reference_witnesses(old, new)
    return report


def test_oracle_rejects_wrong_long_witnesses() -> None:
    # True added witness is NUL NUL NUL (enumerated); a later valid witness must not pass.
    empty, three = "[^" + BS + "x00-" + BS + "x7f]", "..."
    for wrong in ("aaa", chr(5) * 3, "a" + NUL + NUL):
        with pytest.raises(AssertionError):
            check_direction(
                Direction(True, wrong), oracle_first(empty, three)[0], three, empty, True
            )
        with pytest.raises(AssertionError):
            check_direction(
                Direction(True, wrong), oracle_first(empty, three)[0], three, empty, False
            )
    # True witness lies outside SPACE (codes 5/6): the re oracle sees nothing, so strict mode
    # and the reference search must catch a wrong one.
    outside = "[" + BS + "x05-" + BS + "x06]{3}"
    wrong_dir = Direction(True, chr(5) + chr(5) + chr(6))
    assert oracle_first(empty, outside)[0] is None
    with pytest.raises(AssertionError):
        check_direction(wrong_dir, None, outside, empty, True)
    assert reference_witnesses(empty, outside)[0] == chr(5) * 3
    assert compare_patterns(empty, outside).added == Direction(True, chr(5) * 3)


# --- CMP-01: acceptance fixture -------------------------------------------------------


def _fixture() -> dict[str, list[dict[str, object]]]:
    data = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


FIXTURE = _fixture()


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: f"{c['old']!r}->{c['new']!r}")
def test_acceptance_cases_exact(case: dict[str, object]) -> None:
    old, new = str(case["old"]), str(case["new"])
    report = compare_patterns(old, new)
    assert report.status == "COMPLETE"
    assert report.relation == case["relation"]
    assert report.added == Direction(True, case["added"])  # type: ignore[arg-type]
    assert report.removed == Direction(True, case["removed"])  # type: ignore[arg-type]
    assert report.reason is None
    assert report.metrics.partial is False
    check_against_oracle(old, new, strict=True)


def test_fixture_has_empty_string_removed_witness() -> None:
    report = compare_patterns("a*", "a+")
    assert report.removed.witness == ""
    assert report.removed.witness is not None
    payload = report.to_dict()
    assert payload["removed"] == {"complete": True, "witness": ""}
    assert payload["added"] == {"complete": True, "witness": None}
    assert '"removed":{"complete":true,"witness":""}' in canonical_json(report)


@pytest.mark.parametrize("pattern", FIXTURE["invalid"])
def test_fixture_invalid_patterns_raise_typed_error(pattern: str) -> None:
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns(pattern, "a")
    assert info.value.diagnostics
    assert all(d.side == "old" for d in info.value.diagnostics)
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns("a", pattern)
    assert all(d.side == "new" for d in info.value.diagnostics)


# --- CMP-01: brute-force oracle -------------------------------------------------------

CORPUS = [
    "",
    "()",
    "a",
    "b",
    "ab",
    "a|b",
    "[ab]",
    "a*",
    "a+",
    "a?",
    "(ab)*",
    "(a|b)*abb",
    "a{2,3}",
    ".",
    ".*",
    "[^a]",
    BS + "d",
    BS + "w*",
    BS + "s",
    "[^" + BS + "x00-" + BS + "x7f]",
    BS + "x00|" + BS + "n",
    "[A-Z_]?a",
    " |0",
    BS + "D" + BS + "W?",
    "[" + BS + "x01-`]",
    "(a|" + BS + "x7f)c?",
]


@pytest.mark.parametrize("old", CORPUS)
def test_corpus_pairs_match_shortlex_oracle(old: str) -> None:
    for new in CORPUS:
        check_against_oracle(old, new, strict=True)


@pytest.mark.parametrize(
    ("old", "new", "added", "removed"),
    [
        ("a", ".", NUL, None),  # tie order: code 0 precedes every other code
        ("x", "[^x]", NUL, "x"),
        ("[b-z]", "[a-z]", "a", None),
        ("", "b|aa", "b", ""),  # shortest beats lexicographically smaller "aa"
        ("a", "a" + BS + "x00|b", "b", "a"),  # "b" (len 1) before "a\x00" (len 2)
        ("a*", "a*|" + BS + "x00" + BS + "x00", NUL + NUL, None),
        ("a", "A|a", "A", None),  # 'A' (65) precedes 'a' (97)
        ("[ab]c", "[ab]d", "ad", "ac"),
        ("(a|b)*abb", "(a|b)*ab", "ab", "abb"),
        ("." + "*", "[^" + BS + "n]*", None, None),
        (".", "[^" + BS + "n]", None, None),
        ("." + "*", "(.|" + BS + "n)*", chr(10), None),
    ],
)
def test_witness_shortestness_and_tie_order(
    old: str, new: str, added: str | None, removed: str | None
) -> None:
    report = check_against_oracle(old, new, strict=True)
    assert report.added.witness == added
    assert report.removed.witness == removed


def _patterns() -> st.SearchStrategy[str]:
    atoms = st.sampled_from(["a", "b", "()", "[ab]", ".", BS + "x00", "[^a]", "A", BS + "d"])
    quantifiers = st.sampled_from(["", "", "*", "+", "?", "{2}", "{0,2}", "{1,}"])

    def extend(inner: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
        group = inner.map(lambda s: f"({s})")
        repetition = st.tuples(st.one_of(atoms, group), quantifiers).map("".join)
        concat = st.lists(repetition, min_size=1, max_size=3).map("".join)
        return st.lists(concat, min_size=1, max_size=2).map("|".join)

    return st.recursive(atoms, extend, max_leaves=5)


def _reject_over_budget(old: str, new: str) -> None:
    """Discard generated pairs that hit a limit (honest INCONCLUSIVE, tested elsewhere)."""
    try:
        minimal(old)
        minimal(new)
    except BudgetExceeded:
        reject()
    if compare_patterns(old, new).status == "INCONCLUSIVE":
        reject()


@settings(max_examples=60, deadline=None)
@given(_patterns(), _patterns())
def test_generated_pairs_match_shortlex_oracle(old: str, new: str) -> None:
    _reject_over_budget(old, new)
    check_against_oracle(old, new, strict=False)


def test_long_witness_is_verified_beyond_enumeration() -> None:
    report = compare_patterns("a{30}", "a{31}")
    assert report.relation == "changed"
    assert report.added.witness == "a" * 31
    assert report.removed.witness == "a" * 30


# --- CMP-02: relation and booleans ----------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "relation", "booleans"),
    [
        ("a|b", "[ab]", "equivalent", (True, True, True)),
        ("a", "a|b", "expanded", (False, True, False)),
        ("a*", "a+", "narrowed", (False, False, True)),
        ("a", "b", "changed", (False, False, False)),
    ],
)
def test_relation_and_inclusion_booleans(
    old: str, new: str, relation: str, booleans: tuple[bool, bool, bool]
) -> None:
    report = compare_patterns(old, new)
    assert report.relation == relation
    assert (report.equivalent, report.old_subset_new, report.new_subset_old) == booleans
    assert report.old_subset_new is (report.removed.witness is None)
    assert report.new_subset_old is (report.added.witness is None)


EMPTY = "[^" + BS + "x00-" + BS + "x7f]"


@pytest.mark.parametrize(
    ("old", "new", "relation", "added", "removed"),
    [
        (EMPTY, EMPTY, "equivalent", None, None),
        (EMPTY, "a" + EMPTY, "equivalent", None, None),
        (EMPTY, "a{0}", "expanded", "", None),
        ("", EMPTY, "narrowed", None, ""),
        (EMPTY, ".*", "expanded", "", None),
        ("a" + EMPTY + "|b", "b", "equivalent", None, None),
    ],
)
def test_empty_language_comparisons(
    old: str, new: str, relation: str, added: str | None, removed: str | None
) -> None:
    report = compare_patterns(old, new)
    assert report.status == "COMPLETE"
    assert (report.relation, report.added.witness, report.removed.witness) == (
        relation,
        added,
        removed,
    )


def test_changed_is_proved_before_exhausting_product() -> None:
    old, new = BS + "x00.{0,50}", BS + "x01.{0,50}"
    report = compare_patterns(old, new)
    assert report.status == "COMPLETE"
    assert report.relation == "changed"
    assert report.added.witness == chr(1)
    assert report.removed.witness == NUL
    assert report.metrics.partial is False
    # The search stopped as soon as both witnesses were found.
    assert report.metrics.visited_pairs <= 4
    exhaustive = compare_patterns(old, old)
    assert exhaustive.metrics.visited_pairs > 40


def test_product_limit_trip_rule_n_allowed_n_plus_one_aborts() -> None:
    old, new = "a{0,20}", "a{0,20}"
    full = compare_patterns(old, new)
    visited = full.metrics.visited_pairs
    assert full.relation == "equivalent"
    at_limit = compare_patterns(old, new, budget=Budget(product_pair_limit=visited))
    assert canonical_json(at_limit).replace(f'"product_pairs":{visited}', "X") == canonical_json(
        full
    ).replace('"product_pairs":100000', "X")
    below = compare_patterns(old, new, budget=Budget(product_pair_limit=visited - 1))
    assert below.status == "INCONCLUSIVE"
    assert below.metrics.visited_pairs == visited - 1


def assert_inconclusive(report: ComparisonReport) -> None:
    assert report.status == "INCONCLUSIVE"
    assert report.relation is None
    assert report.equivalent is None
    assert report.old_subset_new is None
    assert report.new_subset_old is None
    assert report.metrics.partial is True
    assert report.reason is not None
    assert report.reason.isascii()
    payload = report.to_dict()
    for key in ("relation", "equivalent", "old_subset_new", "new_subset_old"):
        assert payload[key] is None


def test_equivalent_patterns_never_reported_equivalent_under_limit() -> None:
    report = compare_patterns("a{0,20}", "a{0,20}", budget=Budget(product_pair_limit=5))
    assert_inconclusive(report)
    assert report.added == Direction(False, None)
    assert report.removed == Direction(False, None)
    assert report.metrics.visited_pairs == 5
    assert "product pair budget (limit 5)" in (report.reason or "")
    assert "product search" in (report.reason or "")


def test_added_witness_retained_when_removed_unresolved() -> None:
    report = compare_patterns("a{10}", "a{10}|b", budget=Budget(product_pair_limit=5))
    assert_inconclusive(report)
    assert report.added == Direction(True, "b")
    assert report.removed == Direction(False, None)
    full = compare_patterns("a{10}", "a{10}|b")
    assert full.relation == "expanded"
    assert full.added == report.added


def test_removed_witness_retained_when_added_unresolved() -> None:
    report = compare_patterns("a{10}|b", "a{10}", budget=Budget(product_pair_limit=5))
    assert_inconclusive(report)
    assert report.removed == Direction(True, "b")
    assert report.added == Direction(False, None)


def test_empty_witness_retained_under_limit() -> None:
    report = compare_patterns("a{0,30}", "a{1,30}", budget=Budget(product_pair_limit=1))
    assert_inconclusive(report)
    assert report.removed == Direction(True, "")
    assert report.added == Direction(False, None)
    assert report.to_dict()["removed"] == {"complete": True, "witness": ""}


def test_dfa_limit_on_old_side() -> None:
    report = compare_patterns("a{10}", "a", budget=Budget(dfa_state_limit=3))
    assert_inconclusive(report)
    assert report.added == Direction(False, None)
    assert report.removed == Direction(False, None)
    assert report.metrics.visited_pairs == 0
    assert report.metrics.old.nfa_states == compile_pattern("a{10}", Budget()).nfa.num_states
    assert report.metrics.old.dfa_states is None
    assert report.metrics.old.minimized_states is None
    assert report.metrics.new.nfa_states is None
    assert report.reason == (
        "the DFA state budget (limit 3) was exhausted during compilation of the old pattern; "
        "the comparison is inconclusive and no relation is claimed"
    )
    graphs = report.to_dict()["graphs"]
    assert isinstance(graphs, dict)
    assert graphs["new"] is None
    assert graphs["old"]["dfa"] is None
    assert graphs["old"]["nfa"]["kind"] == "nfa"


def test_dfa_limit_on_new_side_keeps_old_metrics() -> None:
    report = compare_patterns("a", "a{10}", budget=Budget(dfa_state_limit=5))
    assert_inconclusive(report)
    assert report.metrics.old.minimized_states == 3
    assert report.metrics.new.dfa_states is None
    assert "new pattern" in (report.reason or "")


def test_nfa_limit_is_inconclusive() -> None:
    report = compare_patterns("a", "(ab){50}", budget=Budget(nfa_state_limit=10))
    assert_inconclusive(report)
    assert report.metrics.new.nfa_states is None
    assert "NFA state budget (limit 10)" in (report.reason or "")


class FlipClock:
    """Returns 0.0 for the first ``calm`` calls, then 10.0 (past any deadline)."""

    def __init__(self, calm: int) -> None:
        self.calm = calm
        self.calls = 0

    def __call__(self) -> float:
        self.calls += 1
        return 0.0 if self.calls <= self.calm else 10.0


def test_deadline_during_compilation() -> None:
    report = compare_patterns("a", "b", budget=Budget(clock=FlipClock(1)))
    assert_inconclusive(report)
    assert report.reason == (
        "the time budget (limit 2.0 seconds) was exhausted during compilation of the old "
        "pattern; the comparison is inconclusive and no relation is claimed"
    )
    assert report.metrics.old.nfa_states is None
    assert report.elapsed_ms is None or report.elapsed_ms >= 0


def test_deadline_during_product_search(monkeypatch: pytest.MonkeyPatch) -> None:
    import regex_change.analysis.compare as compare_module

    clock = FlipClock(10**9)
    original = compare_module.search_product

    def expire_then_search(old: MinimizedDFA, new: MinimizedDFA, budget: Budget) -> SearchResult:
        clock.calm = clock.calls  # every later reading is past the deadline
        return original(old, new, budget)

    monkeypatch.setattr(compare_module, "search_product", expire_then_search)
    report = compare_patterns("a", "a", budget=Budget(clock=clock))
    assert_inconclusive(report)
    assert "time budget" in (report.reason or "")
    assert "product search" in (report.reason or "")
    assert report.metrics.old.minimized_states == 3
    assert report.metrics.visited_pairs == 0


def test_deadline_mid_search_retains_verified_witness() -> None:
    old = minimal("a{0,100}a{0,100}a{0,100}")
    new = minimal("a{0,100}a{0,100}a{0,100}|b")
    # Construction read and the initial check are calm; the next read (the periodic check
    # at the 256th admitted pair) is past the deadline.
    result = search_product(old, new, Budget(clock=FlipClock(2)))
    assert result.exceeded is not None
    assert result.exceeded.kind == "deadline"
    assert result.added == Direction(True, "b")
    assert result.removed is None
    assert 3 <= result.visited_pairs <= 256
    exhaustive = search_product(old, new, Budget())
    assert exhaustive.exceeded is None
    assert exhaustive.added == Direction(True, "b")
    assert exhaustive.removed == Direction(True, None)


PRUNING_CASES = [
    ("a{5}", "a{0,4}|b", "", "aaaaa"),  # added resolves at the start, removed at depth 5
    ("ab{4}c", "a|ab{4}d", "a", "abbbbc"),
    ("(a|b){4}c", "b|(a|b){4}d", "b", "aaaac"),
    ("a|(a|b){4}c", "(a|b){4}d", "aaaad", "a"),  # removed first, then added
    (".{3}z", "a", "a", NUL + NUL + NUL + "z"),
    ("a*b", "a*c|" + BS + "x00", NUL, "b"),
]


@pytest.mark.parametrize(("old", "new", "added", "removed"), PRUNING_CASES)
def test_pruning_after_one_direction_resolves(old: str, new: str, added: str, removed: str) -> None:
    report = compare_patterns(old, new)
    assert report.status == "COMPLETE"
    assert report.relation == "changed"
    assert (report.added.witness, report.removed.witness) == (added, removed)
    assert reference_witnesses(old, new) == (added, removed)


@pytest.mark.parametrize("old", CORPUS)
def test_pruned_search_matches_unpruned_reference(old: str) -> None:
    for new in CORPUS + [c[1] for c in PRUNING_CASES]:
        report = compare_patterns(old, new)
        assert report.status == "COMPLETE"
        assert (report.added.witness, report.removed.witness) == reference_witnesses(old, new)


@settings(max_examples=80, deadline=None)
@given(_patterns(), _patterns())
def test_generated_pruned_search_matches_unpruned_reference(old: str, new: str) -> None:
    _reject_over_budget(old, new)
    report = compare_patterns(old, new)
    assert report.status == "COMPLETE"
    assert (report.added.witness, report.removed.witness) == reference_witnesses(old, new)


def test_dead_pairs_are_pruned() -> None:
    # Both sides die after any first character other than 'a'; dead pairs are not visited.
    result = search_product(minimal("a"), minimal("a"), Budget())
    assert result.visited_pairs == 2  # (start, start) and (accept, accept)
    result = search_product(minimal(EMPTY), minimal(EMPTY), Budget())
    assert result.visited_pairs == 1
    assert result.added == Direction(True, None)


# --- analyze_patterns -------------------------------------------------------------------


def test_analyze_patterns_exposes_per_side_automata() -> None:
    analysis = analyze_patterns("a|b", "[ab]c?")
    assert isinstance(analysis, Analysis)
    assert canonical_json(analysis.report) == canonical_json(compare_patterns("a|b", "[ab]c?"))
    assert analysis.report == compare_patterns("a|b", "[ab]c?")
    for side, pattern in ((analysis.old, "a|b"), (analysis.new, "[ab]c?")):
        compiled = compile_pattern(pattern, Budget())
        assert side.ast == compiled.ast
        assert side.nfa == compiled.nfa
        assert side.dfa == compiled.dfa
        assert side.minimized == minimal(pattern)
    with pytest.raises(dataclasses.FrozenInstanceError):
        analysis.report = analysis.report  # type: ignore[misc]


def test_analyze_patterns_partial_sides_under_limit() -> None:
    analysis = analyze_patterns("a{10}", "a", budget=Budget(dfa_state_limit=3))
    assert analysis.report.status == "INCONCLUSIVE"
    assert analysis.old.ast is not None
    assert analysis.old.nfa is not None
    assert analysis.old.dfa is None
    assert analysis.old.minimized is None
    assert analysis.new.ast is not None
    assert analysis.new.nfa is None
    assert analysis.new.minimized is None


def test_analyze_patterns_invalid_raises() -> None:
    with pytest.raises(InvalidPatternsError):
        analyze_patterns("a", "(")
    with pytest.raises(TypeError):
        analyze_patterns("a", 1)  # type: ignore[arg-type]


# --- invalid input ----------------------------------------------------------------------


def test_invalid_old_side_only() -> None:
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns("(", "a")
    assert [d.side for d in info.value.diagnostics] == ["old"]
    assert info.value.diagnostics[0].code == "syntax_error"


def test_invalid_both_sides_collects_old_then_new() -> None:
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns("a{4,2}", "^a$")
    sides = [d.side for d in info.value.diagnostics]
    assert sides[0] == "old"
    assert sides[-1] == "new"
    assert sides == sorted(sides, key=lambda s: s != "old")
    codes = {(d.side, str(d.code)) for d in info.value.diagnostics}
    assert ("old", "invalid_bound") in codes
    assert ("new", "unsupported_syntax") in codes
    assert all(d.message.isascii() for d in info.value.diagnostics)


def test_invalid_wins_over_limits_and_deadline() -> None:
    with pytest.raises(InvalidPatternsError):
        compare_patterns("a{10}", "[z-a]", budget=Budget(dfa_state_limit=1))
    with pytest.raises(InvalidPatternsError):
        compare_patterns("a", "a*?", budget=Budget(clock=FlipClock(1)))


def test_invalid_patterns_error_is_not_a_value_error() -> None:
    assert not issubclass(InvalidPatternsError, ValueError)
    assert issubclass(InvalidPatternsError, Exception)
    with pytest.raises(InvalidPatternsError) as info:
        compare_patterns("(", ")")
    assert not isinstance(info.value, ValueError)
    assert [d.side for d in info.value.diagnostics] == ["old", "new"]


def test_invalid_patterns_error_requires_diagnostics() -> None:
    with pytest.raises(ValueError, match="at least one"):
        InvalidPatternsError([])


@pytest.mark.parametrize(
    "call",
    [
        lambda: compare_patterns(b"a", "a"),  # type: ignore[arg-type]
        lambda: compare_patterns("a", None),  # type: ignore[arg-type]
        lambda: compare_patterns("a", "a", budget=object()),  # type: ignore[arg-type]
    ],
)
def test_type_errors(call: Callable[[], object]) -> None:
    with pytest.raises(TypeError):
        call()


def test_limits_section_lists_all_limits() -> None:
    limits = compare_patterns("a", "a", budget=Budget(product_pair_limit=7)).to_dict()["limits"]
    assert limits == {
        "pattern_length": 256,
        "group_depth": 32,
        "repeat_bound": 100,
        "nfa_states": 5000,
        "dfa_states": 2000,
        "product_pairs": 7,
        "deadline_seconds": 2.0,
        "diagram_states": 150,
        "diagram_edges": 1000,
        "trace_length": 4096,
    }


def test_metrics_for_complete_comparison() -> None:
    report = compare_patterns("a|b", "[ab]")
    old = minimal("a|b")
    assert report.metrics.old.minimized_states == old.num_states
    assert report.metrics.new.minimized_states == old.num_states
    assert report.metrics.old.nfa_states == compile_pattern("a|b", Budget()).nfa.num_states
    assert report.metrics.old.dfa_states == compile_pattern("a|b", Budget()).dfa.num_states


def test_near_budget_pair_completes_end_to_end_with_default_budget() -> None:
    """M5: a pair near the DFA-state budget finishes COMPLETE through the public entry point.

    ``(.{0,100}){19}`` compiles to about 1900 DFA states (limit 2000) and ``{18}`` to about 1800.
    The default ``Budget()`` (real clock, 2 s algorithm deadline) is used on purpose, so this is
    the only test that proves the shipped limits still admit this class of pattern. It takes
    about 1 s idle. On a heavily loaded machine the 2 s deadline can legitimately fire, which is
    an INCONCLUSIVE result of kind "deadline" (never a wrong verdict): that single case is
    retried ONCE and the retry is announced on stderr. Any other INCONCLUSIVE reason, or a
    second deadline, fails the test. The outer wall bound only catches a gross hang.
    """
    old, new = "(.{0,100}){19}", "(.{0,100}){18}"
    report = None
    for attempt in (1, 2):
        started = time.perf_counter()
        report = compare_patterns(old, new)
        elapsed = time.perf_counter() - started
        assert elapsed < 30.0, f"gross slowdown: {elapsed:.1f}s"
        if report.status == "COMPLETE":
            break
        reason = str(report.reason)
        if attempt == 1 and "time budget" in reason:
            print(
                f"RETRY: attempt 1 hit the 2 s deadline under load ({elapsed:.2f}s)",
                file=sys.stderr,
            )
            continue
        pytest.fail(f"attempt {attempt}: expected COMPLETE, got {report.status}: {reason}")
    assert report is not None
    assert report.status == "COMPLETE"
    assert report.relation == "narrowed"
    assert report.removed.complete
    assert report.added.complete
    assert report.added.witness is None
    assert report.removed.witness is not None
    assert len(report.removed.witness) == 1801  # shortest string only the {19} form accepts
    assert report.metrics.old.dfa_states > 1800


# --- determinism (NFR-003) ----------------------------------------------------------------

DETERMINISM_PAIRS = [
    ["a|b", "[ab]"],
    ["a*", "a+"],
    ["(a|b)*abb", "(a|b)*ab"],
    ["a", "."],
    [BS + "w{3}", BS + "d" + BS + "w{2}"],
    ["a{10}", "a{10}|b"],
]

_CHILD = """
import json, sys
from regex_change.analysis.compare import compare_patterns
from regex_change.analysis.report import canonical_json
pairs = json.load(sys.stdin)
for old, new in pairs:
    sys.stdout.write(canonical_json(compare_patterns(old, new)) + "\\n")
"""


def _local_canonical() -> str:
    return "".join(canonical_json(compare_patterns(o, n)) + "\n" for o, n in DETERMINISM_PAIRS)


def test_canonical_json_repeatable_in_process() -> None:
    assert _local_canonical() == _local_canonical()


def test_canonical_json_identical_across_hash_seeds() -> None:
    expected = _local_canonical()
    for seed in ("0", "1", "12345"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        completed = subprocess.run(
            [sys.executable, "-c", _CHILD],
            input=json.dumps(DETERMINISM_PAIRS),
            capture_output=True,
            text=True,
            env=env,
            check=True,
            timeout=120,
        )
        assert completed.stdout.replace("\r\n", "\n") == expected
