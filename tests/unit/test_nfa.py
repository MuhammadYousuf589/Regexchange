"""AUTO-01: epsilon closure and Thompson construction; NFA budget (FR-003, FR-013, ISS-005)."""

from __future__ import annotations

import itertools
import sys
import time

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.automata import NFA, build_nfa, compile_pattern, epsilon_closure, nfa_accepts
from regex_change.language import (
    Alternation,
    CharSet,
    Concat,
    Empty,
    Group,
    Node,
    PatternError,
    Repeat,
    Span,
    parse,
)

S = Span(0, 0)
A = CharSet(frozenset({ord("a")}), S)
B = CharSet(frozenset({ord("b")}), S)


def hand_nfa(
    n: int,
    epsilon: dict[int, list[int]] | None = None,
    labeled: dict[int, list[tuple[str, int]]] | None = None,
    start: int = 0,
    accept: int | None = None,
) -> NFA:
    eps = epsilon or {}
    lab = labeled or {}
    return NFA(
        num_states=n,
        start=start,
        accept=n - 1 if accept is None else accept,
        epsilon=tuple(tuple(eps.get(s, [])) for s in range(n)),
        labeled=tuple(
            tuple((frozenset(map(ord, chars)), t) for chars, t in lab.get(s, [])) for s in range(n)
        ),
    )


def words(alphabet: str, max_len: int) -> list[str]:
    return ["".join(p) for n in range(max_len + 1) for p in itertools.product(alphabet, repeat=n)]


def language(node: Node, alphabet: str = "ab", max_len: int = 4) -> set[str]:
    nfa = build_nfa(node, Budget())
    return {w for w in words(alphabet, max_len) if nfa_accepts(nfa, w)}


def expected_states(node: Node) -> int:
    """Independent statement of the documented Thompson state counts."""
    if isinstance(node, Empty | CharSet):
        return 2
    if isinstance(node, Group):
        return expected_states(node.child)
    if isinstance(node, Concat):
        return sum(expected_states(c) for c in node.children)
    if isinstance(node, Alternation):
        return 2 + sum(expected_states(c) for c in node.children)
    assert isinstance(node, Repeat)
    if node.max == 0:
        return 2
    child = expected_states(node.child)
    if node.max is None:
        return node.min * child + 2 + child
    optional = node.max - node.min
    return node.min * child + (2 + optional * child if optional else 0)


# ---------------------------------------------------------------- epsilon closure


def test_closure_of_empty_set_is_empty() -> None:
    assert epsilon_closure(hand_nfa(2), []) == frozenset()


def test_closure_follows_chains_transitively() -> None:
    nfa = hand_nfa(5, epsilon={0: [1], 1: [2], 2: [3]})
    assert epsilon_closure(nfa, [0]) == frozenset({0, 1, 2, 3})
    assert epsilon_closure(nfa, [2]) == frozenset({2, 3})
    assert epsilon_closure(nfa, [4]) == frozenset({4})


def test_closure_terminates_on_cycles_and_self_loops() -> None:
    nfa = hand_nfa(4, epsilon={0: [1, 0], 1: [2], 2: [0], 3: [3]})
    assert epsilon_closure(nfa, [1]) == frozenset({0, 1, 2})
    assert epsilon_closure(nfa, [3]) == frozenset({3})


def test_closure_ignores_labeled_edges_and_merges_inputs() -> None:
    nfa = hand_nfa(4, epsilon={2: [3]}, labeled={0: [("a", 1)]})
    assert epsilon_closure(nfa, [0]) == frozenset({0})
    assert epsilon_closure(nfa, [0, 2, 2]) == frozenset({0, 2, 3})
    assert epsilon_closure(nfa, iter([1])) == frozenset({1})


@pytest.mark.parametrize("bad", [-1, 2, True, "0"])
def test_closure_rejects_invalid_states(bad: object) -> None:
    with pytest.raises(ValueError, match="NFA state"):
        epsilon_closure(hand_nfa(2), [bad])  # type: ignore[list-item]


def test_closure_on_long_chain_is_iterative() -> None:
    n = 5000
    nfa = hand_nfa(n, epsilon={s: [s + 1] for s in range(n - 1)})
    assert len(epsilon_closure(nfa, [0])) == n


# ---------------------------------------------------------------- Thompson structure


def test_empty_is_two_states_with_one_epsilon_edge() -> None:
    nfa = build_nfa(Empty(S), Budget())
    assert nfa.num_states == nfa.nfa_states == 2
    assert nfa.epsilon[nfa.start] == (nfa.accept,)
    assert all(not edges for edges in nfa.labeled)
    assert language(Empty(S)) == {""}


def test_charset_is_two_states_with_one_labeled_edge() -> None:
    node = CharSet(frozenset({ord("a"), ord("c")}), S)
    nfa = build_nfa(node, Budget())
    assert nfa.num_states == 2
    assert nfa.labeled[nfa.start] == ((frozenset({97, 99}), nfa.accept),)
    assert language(node, "abc", 2) == {"a", "c"}


def test_empty_charset_adds_no_edge_and_matches_nothing() -> None:
    node = CharSet(frozenset(), S)
    nfa = build_nfa(node, Budget())
    assert nfa.num_states == 2
    assert all(not edges for edges in nfa.labeled)
    assert all(not row for row in nfa.epsilon)
    assert language(node) == set()


def test_concat_alternation_and_group() -> None:
    concat = Concat((A, B, A), S)
    assert build_nfa(concat, Budget()).num_states == 6
    assert language(concat) == {"aba"}
    alt = Alternation((A, B, Empty(S)), S)
    assert build_nfa(alt, Budget()).num_states == 2 + 6
    assert language(alt) == {"", "a", "b"}
    assert build_nfa(Group(concat, S), Budget()) == build_nfa(concat, Budget())


@pytest.mark.parametrize(
    ("low", "high", "states", "accepted"),
    [
        (0, 0, 2, {""}),
        (1, 1, 2, {"a"}),
        (0, 1, 4, {"", "a"}),
        (2, 3, 8, {"aa", "aaa"}),
        (0, 3, 8, {"", "a", "aa", "aaa"}),
        (2, None, 8, {"aa", "aaa", "aaaa"}),
        (0, None, 4, {"", "a", "aa", "aaa", "aaaa"}),
        (1, None, 6, {"a", "aa", "aaa", "aaaa"}),
        (3, 3, 6, {"aaa"}),
    ],
)
def test_repeat_expansion(low: int, high: int | None, states: int, accepted: set[str]) -> None:
    node = Repeat(A, low, high, S)
    nfa = build_nfa(node, Budget())
    assert nfa.num_states == states == expected_states(node)
    assert language(node) == accepted


def test_repeat_zero_does_not_build_child() -> None:
    nfa = build_nfa(Repeat(Concat((A, B), S), 0, 0, S), Budget())
    assert nfa.num_states == 2
    assert all(not edges for edges in nfa.labeled)


def test_nested_repeat_language_and_size() -> None:
    node = Repeat(Group(Repeat(A, 2, 2, S), S), 0, 2, S)  # (a{2}){0,2}
    assert build_nfa(node, Budget()).num_states == 2 + 2 * 4
    assert language(node, "a", 6) == {"", "aa", "aaaa"}
    starred = Repeat(Repeat(A, 0, None, S), 0, None, S)  # (a*)* stays finite to build
    assert language(starred, "ab", 3) == {"", "a", "aa", "aaa"}


@pytest.mark.parametrize(
    ("pattern", "accepted"),
    [
        ("a*", {"", "a", "aa", "aaa"}),
        ("a+", {"a", "aa", "aaa"}),
        ("a?", {"", "a"}),
        ("(ab)?b", {"b", "abb"}),
        ("(a|b){2}", {"aa", "ab", "ba", "bb"}),
        ("a{0}b", {"b"}),
        ("()", {""}),
        ("", {""}),
    ],
)
def test_parsed_operators(pattern: str, accepted: set[str]) -> None:
    assert language(parse(pattern), "ab", 3) == accepted


PATTERN_ALPHABET = st.sampled_from(["a", "b", "|", "*", "+", "?", "(", ")", "{1,2}", "{2}"])


@settings(max_examples=300, deadline=None)
@given(st.lists(PATTERN_ALPHABET, max_size=12).map("".join))
def test_thompson_shape_invariants(pattern: str) -> None:
    try:
        node = parse(pattern)
    except PatternError:  # invalid generated pattern: nothing to check
        return
    nfa = build_nfa(node, Budget())
    assert nfa.num_states == expected_states(node)
    # Single start with no incoming edges; single accept with no outgoing edges.
    incoming = {t for row in nfa.epsilon for t in row}
    incoming |= {t for edges in nfa.labeled for _, t in edges}
    assert nfa.start not in incoming
    assert nfa.epsilon[nfa.accept] == ()
    assert nfa.labeled[nfa.accept] == ()
    # Thompson: every state has at most one labeled edge, and then no epsilon edge.
    for state in range(nfa.num_states):
        assert len(nfa.labeled[state]) <= 1
        if nfa.labeled[state]:
            assert not nfa.epsilon[state]
    assert build_nfa(node, Budget()) == nfa  # deterministic


# ---------------------------------------------------------------- errors and models


def test_degenerate_hand_built_nodes() -> None:
    # validate() rejects these shapes; build_nfa still gives the algebraic meaning.
    assert language(Concat((), S)) == {""}  # empty product = epsilon
    assert language(Alternation((), S)) == set()  # empty union = empty language
    assert build_nfa(Concat((A,), S), Budget()) == build_nfa(A, Budget())


def test_unknown_node_type_rejected() -> None:
    with pytest.raises(TypeError, match="unsupported AST node"):
        build_nfa("a", Budget())  # type: ignore[arg-type]


def test_invalid_repeat_bounds_rejected() -> None:
    with pytest.raises(ValueError, match="invalid repeat bounds"):
        build_nfa(Repeat(A, 3, 2, S), Budget())
    with pytest.raises(ValueError, match="invalid repeat bounds"):
        build_nfa(Repeat(A, -1, None, S), Budget())


def test_depth_guard_prevents_unbounded_recursion() -> None:
    node: Node = A
    for _ in range(300):
        node = Group(node, S)
    with pytest.raises(ValueError, match="nested more than 256"):
        build_nfa(node, Budget())
    ok: Node = A
    for _ in range(255):
        ok = Group(ok, S)
    assert build_nfa(ok, Budget()).num_states == 2


def test_invalid_side_rejected() -> None:
    with pytest.raises(ValueError, match="side must be"):
        build_nfa(A, Budget(), "left")  # type: ignore[arg-type]


@pytest.mark.parametrize("text", [b"a", None, 1, "é", "aĀ"])
def test_nfa_accepts_rejects_non_ascii_or_non_str(text: object) -> None:
    nfa = build_nfa(A, Budget())
    with pytest.raises(ValueError, match="text must"):
        nfa_accepts(nfa, text)  # type: ignore[arg-type]


def test_nfa_accepts_handles_all_ascii_and_dead_ends() -> None:
    nfa = build_nfa(parse("\\x7f\\x00"), Budget())
    assert nfa_accepts(nfa, "\x7f\x00")
    assert not nfa_accepts(nfa, "\x7f\x01")
    assert not nfa_accepts(nfa, "")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"num_states": 0},
        {"num_states": True},
        {"start": 5},
        {"accept": -1},
        {"epsilon": ((),)},
        {"epsilon": ((9,), ())},
        {"labeled": (((frozenset({97}), 9),), ())},
        {"labeled": (((frozenset(), 1),), ())},
        {"labeled": ((({97}, 1),), ())},
        {"labeled": (((frozenset({128}), 1),), ())},
    ],
)
def test_nfa_model_validation(kwargs: dict[str, object]) -> None:
    fields: dict[str, object] = {
        "num_states": 2,
        "start": 0,
        "accept": 1,
        "epsilon": ((1,), ()),
        "labeled": ((), ()),
    }
    fields.update(kwargs)
    with pytest.raises(ValueError, match="NFA"):
        NFA(**fields)  # type: ignore[arg-type]


# ---------------------------------------------------------------- NFA budget (LIMIT-01 core)


def test_exactly_5000_states_allowed_by_default() -> None:
    budget = Budget()
    nfa = build_nfa(parse("(a{100}){25}"), budget, "old")
    assert nfa.num_states == 5000
    assert budget.used("nfa_states", "old") == 5000


def test_state_5001_attempt_raises() -> None:
    budget = Budget()
    with pytest.raises(BudgetExceeded) as info:
        build_nfa(parse("(a{100}){25}b"), budget, "new")
    assert (info.value.kind, info.value.limit, info.value.side) == ("nfa_states", 5000, "new")
    assert budget.used("nfa_states", "new") == 5000  # state 5001 was never admitted


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 5, 6, 7])
def test_lowered_limit_exact_boundary(limit: int) -> None:
    node = Concat((A, B, A), S)  # 6 states
    budget = Budget(nfa_state_limit=limit)
    if limit >= 6:
        assert build_nfa(node, budget).num_states == 6
    else:
        with pytest.raises(BudgetExceeded) as info:
            build_nfa(node, budget)
        assert info.value.kind == "nfa_states"
        assert budget.used("nfa_states") == limit


def _deep_nested_repeats() -> str:
    pattern = "a"
    for _ in range(10):
        pattern = f"({pattern}){{100}}"
    return "(" * 10 + pattern + ")" * 10  # 20 group levels, within the depth limit


DEEP_NESTED_REPEATS = _deep_nested_repeats()


@pytest.mark.parametrize(
    "pattern",
    [
        "((a{100}){100}){100}",
        "(((a{100}){100}){100}){100}",
        "((a{0,100}){100}){100}",
        "((a{100,}){100}){100}",
        DEEP_NESTED_REPEATS,
        "(.{100}|\\d{100}){100}",
    ],
)
def test_iss005_nested_repeats_abort_quickly(pattern: str) -> None:
    budget = Budget()
    started = time.perf_counter()
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern(pattern, budget, "old")
    elapsed = time.perf_counter() - started
    assert info.value.kind == "nfa_states"
    assert budget.used("nfa_states", "old") == 5000
    assert elapsed < 1.0


def test_deadline_already_passed_raises_before_any_state() -> None:
    now = [0.0]
    budget = Budget(clock=lambda: now[0])
    now[0] = 2.5
    with pytest.raises(BudgetExceeded) as info:
        build_nfa(A, budget, "old")
    assert info.value.kind == "deadline"
    assert budget.used("nfa_states", "old") == 0


def test_deadline_checked_during_expansion() -> None:
    reads = itertools.count()
    # Each clock read advances 0.05 s: construction 0.0, entry 0.05, admit#256 0.10 (ok),
    # admit#512 0.15 > 0.1 -> deadline in the middle of a 1000-state build.
    budget = Budget(deadline_seconds=0.1, clock=lambda: next(reads) * 0.05)
    with pytest.raises(BudgetExceeded) as info:
        build_nfa(parse("(a{100}){5}"), budget)
    assert info.value.kind == "deadline"
    assert budget.used("nfa_states") == 512


# ---------------------------------------------------------------- fix round: recursion, deadline


def _deep_repeats(levels: int) -> Node:
    node: Node = A
    for level in range(levels):  # starred/optional repeats cost 3 frames per level
        node = Repeat(node, 0, None if level % 2 else 1, S)
    return node


def test_recursion_error_never_escapes_build_nfa() -> None:
    node = _deep_repeats(255)  # 256 AST levels including the leaf
    old_limit = sys.getrecursionlimit()
    sys.setrecursionlimit(600)
    outcome = "success"
    try:
        build_nfa(node, Budget())
    except ValueError as error:
        outcome = str(error)
    except BudgetExceeded as error:
        outcome = error.kind  # also honest; only RecursionError is forbidden
    finally:
        sys.setrecursionlimit(old_limit)
    assert outcome in {"success", "AST too deep", "nfa_states"}


def test_recursion_error_converted_to_value_error() -> None:
    node = _deep_repeats(200)
    old_limit = sys.getrecursionlimit()
    sys.setrecursionlimit(300)
    try:
        with pytest.raises(ValueError, match="AST too deep"):
            build_nfa(node, Budget())
    finally:
        sys.setrecursionlimit(old_limit)


def test_deadline_checked_after_model_is_built() -> None:
    # Reads: construction, entry check, post-build check (2 admissions: no periodic read).
    readings = [0.0, 0.0, 5.0]
    budget = Budget(clock=lambda: readings.pop(0))
    with pytest.raises(BudgetExceeded) as info:
        build_nfa(A, budget)
    assert info.value.kind == "deadline"
    assert budget.used("nfa_states") == 2


def test_compile_pattern_checks_deadline_before_parsing() -> None:
    readings = [0.0, 9.0]
    budget = Budget(clock=lambda: readings.pop(0))
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern("(unclosed", budget, "old")
    assert (info.value.kind, info.value.side) == ("deadline", "old")
