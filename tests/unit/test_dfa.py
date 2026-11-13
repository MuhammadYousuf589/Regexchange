"""AUTO-02: subset construction, completeness, sink, canonical ids; DFA budget (FR-004)."""

from __future__ import annotations

import itertools
from collections import deque

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.automata import (
    DFA,
    NFA,
    accepts,
    build_dfa,
    build_nfa,
    compile_pattern,
    joint_classes,
    symbol_classes,
)
from regex_change.language import Alternation, CharSet, Group, PatternError, Span, parse

PATTERNS = [
    "",
    "()",
    "a",
    "a|b",
    "[ab]",
    "a*",
    "a+",
    "a?",
    "abc",
    "(a|b)*abb",
    ".*",
    "[\\x00-\\x7f]*",
    "(\\d|\\D)*",
    "[^\\x00-\\x7f]",
    "\\w+@\\w+\\.com",
    "a{2,4}b{0,2}",
    "(ab|a)*b?",
    "\\s*[A-Z][a-z]{0,3}",
]


def dfa_of(pattern: str, budget: Budget | None = None) -> DFA:
    return compile_pattern(pattern, budget or Budget()).dfa


def per_code_bfs_numbering(dfa: DFA) -> list[int]:
    """Reference canonical numbering: BFS from 0, codes 0..127 ascending, first discovery."""
    order = [dfa.start]
    seen = {dfa.start}
    queue = deque([dfa.start])
    while queue:
        state = queue.popleft()
        for code in range(128):
            target = dfa.step(state, code)
            if target not in seen:
                seen.add(target)
                order.append(target)
                queue.append(target)
    return order


@pytest.mark.parametrize("pattern", PATTERNS)
def test_transition_function_is_total(pattern: str) -> None:
    dfa = dfa_of(pattern)
    table = dfa.transitions
    assert len(table) == dfa.num_states == dfa.dfa_states
    for state, row in enumerate(table):
        assert len(row) == 128
        assert row == dfa.row(state)
        for code, target in enumerate(row):
            assert 0 <= target < dfa.num_states
            assert dfa.step(state, code) == target


@pytest.mark.parametrize("pattern", PATTERNS)
def test_ids_are_canonical_bfs_order(pattern: str) -> None:
    dfa = dfa_of(pattern)
    assert dfa.start == 0
    assert per_code_bfs_numbering(dfa) == list(range(dfa.num_states))  # all reachable too


@pytest.mark.parametrize("pattern", PATTERNS)
def test_sink_is_unique_rejecting_and_absorbing(pattern: str) -> None:
    dfa = dfa_of(pattern)
    empties = [i for i, subset in enumerate(dfa.subsets) if not subset]
    if dfa.sink is None:
        assert empties == []
    else:
        assert empties == [dfa.sink]
        assert dfa.sink not in dfa.accepting
        assert dfa.row(dfa.sink) == (dfa.sink,) * 128
    assert len(set(dfa.subsets)) == dfa.num_states


def test_sink_materialized_only_when_a_transition_is_missing() -> None:
    assert dfa_of("[\\x00-\\x7f]*").sink is None
    assert dfa_of("(\\d|\\D)*").sink is None
    assert dfa_of(".*").sink is not None  # LF missing
    full = dfa_of("[\\x00-\\x7f]*")
    assert full.num_states == 2
    assert full.accepting == frozenset({0, 1})


def test_empty_language_is_start_plus_sink() -> None:
    dfa = dfa_of("[^\\x00-\\x7f]")
    assert dfa.num_states == 2
    assert dfa.sink == 1
    assert dfa.accepting == frozenset()
    assert dfa.row(0) == (1,) * 128


def test_sink_id_is_its_bfs_position() -> None:
    assert dfa_of("a").sink == 1  # class of code 0 (no edge) is explored first
    dfa = dfa_of("\\x00")
    assert dfa.sink == 2  # code 0 leads to the accepting state first
    assert dfa.accepting == frozenset({1})


@pytest.mark.parametrize(
    ("pattern", "empty_accepted"),
    [("", True), ("()", True), ("a*", True), ("a?", True), ("a+", False), ("a", False)],
)
def test_empty_string_acceptance(pattern: str, empty_accepted: bool) -> None:
    dfa = dfa_of(pattern)
    assert accepts(dfa, "") is empty_accepted
    assert (0 in dfa.accepting) is empty_accepted


def test_canonical_ids_stable_across_builds_and_equal_structures() -> None:
    first = dfa_of("(a|b)*abb")
    for _ in range(3):
        assert dfa_of("(a|b)*abb") == first
    # Groups are transparent, so these structurally equal inputs give identical DFAs.
    assert dfa_of("a|b") == dfa_of("(a|b)") == dfa_of("((a)|(b))")
    hand = Group(
        Alternation(
            (CharSet(frozenset({97}), Span(5, 6)), CharSet(frozenset({98}), Span(7, 8))),
            Span(4, 9),
        ),
        Span(3, 10),
    )
    assert build_dfa(build_nfa(hand, Budget()), Budget()) == dfa_of("a|b")


def test_symbol_classes_partition_coarsest_and_ordered() -> None:
    nfa = compile_pattern("[a-f]x|[d-z]\\d", Budget()).nfa
    classes = symbol_classes(nfa)
    assert sorted(c for cls in classes for c in cls) == list(range(128))
    assert [min(c) for c in classes] == sorted(min(c) for c in classes)
    labels = {codes for edges in nfa.labeled for codes, _ in edges}
    for label in labels:
        assert all(cls <= label or not (cls & label) for cls in classes)
    for left, right in itertools.combinations(classes, 2):
        assert any((left <= label) != (right <= label) for label in labels)


def test_no_labels_gives_single_class() -> None:
    nfa = compile_pattern("", Budget()).nfa
    assert symbol_classes(nfa) == (frozenset(range(128)),)


@pytest.mark.parametrize("text", [b"a", None, 3, "é", "ab☃"])
def test_accepts_rejects_non_str_and_non_ascii(text: object) -> None:
    with pytest.raises(ValueError, match="text must"):
        accepts(dfa_of("a"), text)  # type: ignore[arg-type]


def test_accepts_full_ascii_input_and_full_match_only() -> None:
    dfa = dfa_of(".*")
    assert accepts(dfa, "".join(chr(c) for c in range(128) if c != 10))
    assert not accepts(dfa, "a\nb")
    abc = dfa_of("abc")
    assert accepts(abc, "abc")
    assert not accepts(abc, "abcd")
    assert not accepts(abc, "ab")
    assert not accepts(abc, "xabc")


def test_step_and_row_validate_arguments() -> None:
    dfa = dfa_of("a")
    for bad_state in (-1, dfa.num_states, True):
        with pytest.raises(ValueError, match="state out of range"):
            dfa.step(bad_state, 97)
        with pytest.raises(ValueError, match="state out of range"):
            dfa.row(bad_state)
    for bad_code in (-1, 128, False):
        with pytest.raises(ValueError, match="code must be"):
            dfa.step(0, bad_code)
    assert dfa.is_accepting(2)
    assert not dfa.is_accepting(0)


def test_invalid_side_rejected() -> None:
    nfa = compile_pattern("a", Budget()).nfa
    with pytest.raises(ValueError, match="side must be"):
        build_dfa(nfa, Budget(), "both")  # type: ignore[arg-type]


@settings(max_examples=200, deadline=None)
@given(
    st.lists(
        st.sampled_from(["a", "b", ".", "|", "*", "?", "(", ")", "[ab]", "\\d", "{2}"]),
        max_size=10,
    ).map("".join)
)
def test_generated_dfas_complete_canonical_and_sink_correct(pattern: str) -> None:
    try:
        node = parse(pattern)
    except PatternError:  # invalid generated pattern: nothing to check
        return
    dfa = build_dfa(build_nfa(node, Budget()), Budget())
    assert per_code_bfs_numbering(dfa) == list(range(dfa.num_states))
    assert len(set(dfa.subsets)) == dfa.num_states
    if dfa.sink is not None:
        assert dfa.row(dfa.sink) == (dfa.sink,) * 128
        assert dfa.sink not in dfa.accepting
    assert build_dfa(build_nfa(node, Budget()), Budget()) == dfa


# ---------------------------------------------------------------- model validation


def _fields(**overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "num_states": 2,
        "accepting": frozenset({1}),
        "classes": (frozenset(range(128)),),
        "class_of": (0,) * 128,
        "table": ((1,), (1,)),
        "sink": None,
        "subsets": (frozenset({0}), frozenset({1})),
    }
    fields.update(overrides)
    return fields


def test_valid_hand_built_dfa_accepted() -> None:
    dfa = DFA(**_fields())  # type: ignore[arg-type]
    assert accepts(dfa, "") is False
    assert accepts(dfa, "zz") is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"num_states": 0},
        {"num_states": False},
        {"start": 1},
        {"accepting": frozenset({2})},
        {"class_of": (0,) * 127},
        {"classes": (frozenset(range(64)),), "class_of": (0,) * 128},
        {"classes": (frozenset(), frozenset(range(128))), "table": ((1, 1), (1, 1))},
        {
            "classes": (frozenset(range(64, 128)), frozenset(range(64))),
            "class_of": (1,) * 64 + (0,) * 64,
            "table": ((1, 1), (1, 1)),
        },
        {
            "classes": (frozenset(range(64)), frozenset(range(60, 128))),
            "class_of": (0,) * 64 + (1,) * 64,
            "table": ((1, 1), (1, 1)),
        },
        {"classes": (frozenset(range(129)),)},
        {"class_of": (1,) * 128},
        {"table": ((1,),)},
        {"table": ((1,), (2,))},
        {"table": ((1, 1), (1,))},
        {"subsets": (frozenset(),)},
        {"sink": 1},
        {"sink": 5},
        {"sink": 0, "accepting": frozenset()},
    ],
)
def test_dfa_model_validation(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="DFA"):
        DFA(**_fields(**overrides))  # type: ignore[arg-type]


# ---------------------------------------------------------------- DFA budget (LIMIT-01 core)


def test_dfa_blowup_raises_dfa_states() -> None:
    budget = Budget()
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern("(a|b)*a(a|b){10}", budget, "new")
    assert (info.value.kind, info.value.limit, info.value.side) == ("dfa_states", 2000, "new")
    assert budget.used("dfa_states", "new") == 2000


def test_dfa_blowup_just_under_budget_builds() -> None:
    # 2**10 suffix subsets + the distinct Thompson start subset + sink (unminimized).
    dfa = dfa_of("(a|b)*a(a|b){9}")
    assert dfa.num_states == 1026
    assert dfa.sink is not None


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 5, 6])
def test_dfa_lowered_limit_exact_boundary(limit: int) -> None:
    budget = Budget(dfa_state_limit=limit)
    nfa = compile_pattern("abc", Budget()).nfa  # start, a, ab, abc, sink = 5 states
    if limit >= 5:
        assert build_dfa(nfa, budget).num_states == 5
        assert budget.used("dfa_states") == 5
    else:
        with pytest.raises(BudgetExceeded) as info:
            build_dfa(nfa, budget)
        assert info.value.kind == "dfa_states"
        assert budget.used("dfa_states") == limit


def test_sink_counts_against_dfa_budget() -> None:
    nfa = compile_pattern("\\x00", Budget()).nfa  # ids: 0 start, 1 accept, 2 sink
    with pytest.raises(BudgetExceeded) as info:
        build_dfa(nfa, Budget(dfa_state_limit=2))
    assert info.value.kind == "dfa_states"
    assert build_dfa(nfa, Budget(dfa_state_limit=3)).sink == 2


def test_dfa_deadline_on_entry_and_during_expansion() -> None:
    nfa = compile_pattern("(a|b)*a(a|b){6}", Budget()).nfa
    now = [0.0]
    budget = Budget(clock=lambda: now[0])
    now[0] = 9.0
    with pytest.raises(BudgetExceeded) as info:
        build_dfa(nfa, budget)
    assert info.value.kind == "deadline"
    assert budget.used("dfa_states") == 0

    reads = itertools.count()
    ticking = Budget(deadline_seconds=1.0, clock=lambda: next(reads) * 0.01)
    with pytest.raises(BudgetExceeded) as info:
        build_dfa(nfa, ticking)  # needs far more than 100 subset moves
    assert info.value.kind == "deadline"
    assert 0 < ticking.used("dfa_states") < 2000


def test_nfa_with_unreachable_accept_has_no_accepting_states() -> None:
    nfa = NFA(
        num_states=3,
        start=0,
        accept=2,
        epsilon=((), (), ()),
        labeled=(((frozenset({97}), 1),), (), ()),
    )
    dfa = build_dfa(nfa, Budget())
    assert dfa.accepting == frozenset()
    assert dfa.num_states == 3  # start, {1} dead-but-nonempty, sink


# ---------------------------------------------------------------- fix round


def test_dfa_deadline_read_points() -> None:
    # "a": 3 DFA states x 2 classes ({a} and every other code). Reads = construction 1
    # + entry 1 + worklist tops 3 + subset closures 6 + post-build 1 = 12.
    nfa = compile_pattern("a", Budget()).nfa
    assert len(symbol_classes(nfa)) == 2
    reads = itertools.count()

    def constant_counting_clock() -> float:
        next(reads)
        return 0.0

    build_dfa(nfa, Budget(clock=constant_counting_clock))
    assert next(reads) == 12


def test_dfa_deadline_checked_after_model_is_built() -> None:
    nfa = compile_pattern("a", Budget()).nfa
    readings = [0.0] * 11 + [5.0]  # only the post-build read is late
    budget = Budget(clock=lambda: readings.pop(0))
    with pytest.raises(BudgetExceeded) as info:
        build_dfa(nfa, budget)
    assert info.value.kind == "deadline"
    assert budget.used("dfa_states") == 3


def test_non_empty_dead_state_is_not_the_sink() -> None:
    dfa = dfa_of("a[^\\x00-\\x7f]")  # after "a" only an empty class remains
    after_a = dfa.step(0, ord("a"))
    assert dfa.subsets[after_a]
    assert after_a != dfa.sink
    assert not dfa.is_accepting(after_a)
    assert dfa.row(after_a) == (dfa.sink,) * 128


def test_is_accepting_validates_state() -> None:
    dfa = dfa_of("a")
    for bad in (-1, dfa.num_states, True):
        with pytest.raises(ValueError, match="state out of range"):
            dfa.is_accepting(bad)


@pytest.mark.parametrize(
    "overrides",
    [
        {"class_of": (1,) + (0,) * 127},
        {"class_of": (True,) + (0,) * 127},
        {"accepting": {1}},
        {"classes": (frozenset({True, 0} | set(range(2, 128))),)},
        {"table": ((1,), (0,)), "sink": 1, "accepting": frozenset()},
        {  # empty-subset sink that is not absorbing
            "table": ((1,), (0,)),
            "sink": 1,
            "accepting": frozenset(),
            "subsets": (frozenset({0}), frozenset()),
        },
        {  # class_of indices in range but swapped against classes
            "classes": (frozenset(range(64)), frozenset(range(64, 128))),
            "class_of": (1,) * 64 + (0,) * 64,
            "table": ((1, 1), (1, 1)),
        },
        {"table": ((1,), (1,)), "sink": 1, "accepting": frozenset()},
    ],
)
def test_dfa_model_validation_fix_round(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="DFA"):
        DFA(**_fields(**overrides))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("first", "second"),
    [("a", "b"), ("[a-f]x", "[d-z]\\d"), ("", ".*"), ("\\w+", "\\s|\\d"), ("a|b", "a|b")],
)
def test_joint_classes_partition_and_order(first: str, second: str) -> None:
    left, right = dfa_of(first), dfa_of(second)
    joint = joint_classes(left, right)
    assert sorted(c for cls in joint for c in cls) == list(range(128))
    assert [min(c) for c in joint] == sorted(min(c) for c in joint)
    keys = []
    for cls in joint:
        key = {(left.class_of[c], right.class_of[c]) for c in cls}
        assert len(key) == 1  # refines both partitions
        keys.append(key.pop())
    assert len(set(keys)) == len(keys)  # coarsest: no two joint classes share a key
    for own in (*left.classes, *right.classes):
        assert own == frozenset().union(*(j for j in joint if j <= own))


def test_joint_classes_with_itself_equals_own_classes() -> None:
    dfa = dfa_of("[a-c]x\\d")
    assert joint_classes(dfa, dfa) == dfa.classes
