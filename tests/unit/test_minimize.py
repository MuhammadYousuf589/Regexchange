"""AUTO-03: minimization reduction and preservation, canonical identity, budget (FR-005).

Python ``re`` appears only as an independent bounded oracle (tests only, D-003).
"""

from __future__ import annotations

import itertools
import re
import time
from collections import deque
from collections.abc import Callable

import pytest
from hypothesis import given, reject, settings
from hypothesis import strategies as st

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.automata import (
    DFA,
    MinimizationResult,
    MinimizedDFA,
    accepts,
    compile_pattern,
    minimize,
)
from regex_change.automata.models import ALPHABET

CORPUS = [
    "",
    "()",
    "a",
    "ab",
    "a|b",
    "a|",
    "[ab]",
    "[^a]",
    "a*",
    "a+",
    "a?",
    "(ab)*",
    "(a|b)*abb",
    "(a*b*)*",
    "(a|ab)(c|bcd)?",
    "a{0}",
    "a{2,}",
    "(ab){0,2}c?",
    "((a|b){2}){1,2}",
    "(a?){3}a{3}",
    ".",
    ".*",
    ".+c",
    "\\d*",
    "\\w+",
    "[^\\w]",
    "[a-c]{2,3}",
    "[^\\x00-\\x7f]",
    "a[^\\x00-\\x7f]",
    "[\\x00-\\x7f]*",
    "\\x00|\\n|\\x7f",
    "(\\n|a)*\\x7f?",
    "(ab|a)*b?",
]


def words(alphabet: str, max_len: int) -> list[str]:
    return ["".join(p) for n in range(max_len + 1) for p in itertools.product(alphabet, repeat=n)]


ABC_WORDS = words("abc", 5)
CONTROL_WORDS = words("ab\n\x00\x7f", 4)
SAMPLE_WORDS = ABC_WORDS + CONTROL_WORDS


def dfa_of(pattern: str) -> DFA:
    return compile_pattern(pattern, Budget()).dfa


def minimal(pattern: str) -> MinimizedDFA:
    return minimize(dfa_of(pattern), Budget()).minimized


def run(automaton: DFA | MinimizedDFA, text: str) -> bool:
    """Acceptance by repeated ``step`` (independent of ``accepts`` and of ``trace``)."""
    state = automaton.start
    for char in text:
        state = automaton.step(state, ord(char))
    return automaton.is_accepting(state)


def equivalent_state_pairs(automaton: MinimizedDFA) -> list[tuple[int, int]]:
    """Brute-force indistinguishable pairs: pair BFS over all 128 codes, not classes."""
    n = automaton.num_states
    rows = automaton.transitions
    found = []
    for p in range(n):
        for q in range(p + 1, n):
            seen = {(p, q)}
            queue = deque([(p, q)])
            distinguishable = False
            while queue and not distinguishable:
                x, y = queue.popleft()
                if automaton.is_accepting(x) != automaton.is_accepting(y):
                    distinguishable = True
                    break
                for code in ALPHABET:
                    pair = (rows[x][code], rows[y][code])
                    if pair not in seen:
                        seen.add(pair)
                        queue.append(pair)
            if not distinguishable:
                found.append((p, q))
    return found


def reachable(automaton: MinimizedDFA) -> set[int]:
    seen = {0}
    queue = deque([0])
    while queue:
        for target in automaton.table[queue.popleft()]:
            if target not in seen:
                seen.add(target)
                queue.append(target)
    return seen


def dead_states(automaton: MinimizedDFA) -> list[int]:
    result = []
    for state in range(automaton.num_states):
        seen = {state}
        queue = deque([state])
        alive = False
        while queue:
            current = queue.popleft()
            if automaton.is_accepting(current):
                alive = True
                break
            for target in automaton.table[current]:
                if target not in seen:
                    seen.add(target)
                    queue.append(target)
        if not alive:
            result.append(state)
    return result


def per_code_bfs_numbering(automaton: MinimizedDFA) -> list[int]:
    order, seen, queue = [0], {0}, deque([0])
    while queue:
        state = queue.popleft()
        for code in ALPHABET:
            target = automaton.step(state, code)
            if target not in seen:
                seen.add(target)
                order.append(target)
                queue.append(target)
    return order


def check_minimization(pattern: str, strings: list[str]) -> MinimizationResult:
    dfa = dfa_of(pattern)
    result = minimize(dfa, Budget())
    m = result.minimized
    oracle = re.compile(pattern, re.ASCII)
    # Preservation (AUTO-03): same acceptance as the source DFA and the re oracle.
    for text in strings:
        expected = run(dfa, text)
        assert run(m, text) is expected, (pattern, text)
        assert accepts(m, text) is expected
        assert (oracle.fullmatch(text) is not None) is expected, (pattern, text)
    # Reduction and minimality.
    assert result.before == dfa.num_states
    assert result.after == m.num_states == m.dfa_states == m.minimized_states
    assert result.after <= result.before
    assert equivalent_state_pairs(m) == []
    assert reachable(m) == set(range(m.num_states))
    # Canonical numbering equals a per-code ascending BFS.
    assert per_code_bfs_numbering(m) == list(range(m.num_states))
    # Unique dead state, exposed as sink.
    dead = dead_states(m)
    assert len(dead) <= 1
    assert m.sink == (dead[0] if dead else None)
    # Classes are the coarsest: no two classes have identical columns.
    columns = [tuple(row[i] for row in m.table) for i in range(len(m.classes))]
    assert len(set(columns)) == len(columns)
    # Blocks partition the original states (all reachable for build_dfa output).
    merged = sorted(s for block in result.blocks for s in block)
    assert merged == list(range(dfa.num_states))
    assert len(result.blocks) == result.after
    for index, block in enumerate(result.blocks):
        assert list(block) == sorted(block)
        assert all((s in dfa.accepting) == m.is_accepting(index) for s in block)
    return result


@pytest.mark.parametrize("pattern", CORPUS)
def test_corpus_minimization_preserves_language_and_is_minimal(pattern: str) -> None:
    check_minimization(pattern, SAMPLE_WORDS)


def _patterns() -> st.SearchStrategy[str]:
    atoms = st.sampled_from(["a", "b", "()", "[ab]", ".", "\\n", "[^b]"])
    quantifiers = st.sampled_from(["", "", "*", "+", "?", "{2}", "{0,2}", "{1,}"])

    def extend(inner: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
        group = inner.map(lambda s: f"({s})")
        repetition = st.tuples(st.one_of(atoms, group), quantifiers).map("".join)
        concat = st.lists(repetition, min_size=1, max_size=3).map("".join)
        return st.lists(concat, min_size=1, max_size=3).map("|".join)

    return st.recursive(atoms, extend, max_leaves=6)


@settings(max_examples=150, deadline=None)
@given(_patterns())
def test_generated_patterns_minimization_preserves_language(pattern: str) -> None:
    try:
        dfa_of(pattern)
    except BudgetExceeded:
        reject()  # over-budget patterns are honest INCONCLUSIVE input, tested elsewhere
    check_minimization(pattern, CONTROL_WORDS)


#: Found by Hypothesis (2026-11-14): needs more than the 2000-state DFA budget.
OVER_BUDGET_GENERATED = "a((ab*[^b]{0,2}){2}|()a(.{2}.{1,}|[^b]|a)+){2}"


def test_generated_over_budget_pattern_raises_dfa_budget() -> None:
    # Constant clock: the deadline never trips, so the DFA state budget is what stops it.
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern(OVER_BUDGET_GENERATED, Budget(clock=lambda: 0.0))
    assert info.value.kind == "dfa_states"
    assert info.value.limit == 2000


@settings(max_examples=150, deadline=None)
@given(
    _patterns(),
    st.sampled_from(
        ["({})", "({})|({})", "({}){{1}}", "()({})", "({})|[^\\x00-\\x7f]", "({})?|({})"]
    ),
)
def test_equal_language_rewrites_minimize_identically(pattern: str, template: str) -> None:
    rewritten = template.format(pattern, pattern)
    try:
        if template == "({})?|({})" and run(dfa_of(pattern), "") is False:
            rewritten = f"({pattern})"  # p?|p adds "" only when p rejects it
        expected = minimal(pattern)
        actual = minimal(rewritten)
    except BudgetExceeded:
        reject()  # over-budget patterns are honest INCONCLUSIVE input, tested elsewhere
    assert actual == expected


# ---------------------------------------------------------------- canonical identity

EQUAL_LANGUAGE_GROUPS = [
    ["a|b", "[ab]", "[ba]", "b|a"],
    ["aa", "a{2}", "(a){2}"],
    ["a*", "(a*)*", "(a|)*", "a{0,}", "(a+)?"],
    ["(a|b)*", "[ab]*", "(a*b*)*"],
    ["", "()", "(())", "a{0}"],
    ["a+", "aa*", "a*a", "a{1,}"],
    ["[^\\x00-\\x7f]", "a[^\\x00-\\x7f]", "[^\\x00-\\x7f]b", "([^\\x00-\\x7f]|a)*[^\\x00-\\x7f]"],
    ["\\d", "[0-9]", "[0123456789]"],
    [".", "[^\\n]"],
]


@pytest.mark.parametrize("group", EQUAL_LANGUAGE_GROUPS, ids=lambda g: g[0] or "empty")
def test_equal_languages_give_identical_minimized_dfas(group: list[str]) -> None:
    first = minimal(group[0])
    for pattern in group[1:]:
        other = minimal(pattern)
        assert other == first, pattern
        assert other.table == first.table
        assert other.classes == first.classes
        assert other.class_of == first.class_of
        assert other.accepting == first.accepting
        assert other.sink == first.sink


def test_different_languages_give_different_minimized_dfas() -> None:
    representatives = [minimal(group[0]) for group in EQUAL_LANGUAGE_GROUPS]
    extra = [minimal(p) for p in ["a", "b", "ab", "ba", "a?", "aaa", "(a|b)*abb"]]
    everything = representatives + extra
    for x, y in itertools.combinations(range(len(everything)), 2):
        assert everything[x] != everything[y], (x, y)


def test_textbook_abb_counts() -> None:
    result = check_minimization("(a|b)*abb", ABC_WORDS)
    # Classic 4-state minimal DFA over {a,b} plus one sink for every other ASCII code.
    assert result.after == 5
    assert result.before == 6
    m = result.minimized
    assert m.sink is not None
    assert len(m.classes) == 3  # {a}, {b}, everything else
    assert m.accepting == frozenset({m.step(m.step(m.step(0, 97), 98), 98)})


@pytest.mark.parametrize(
    ("pattern", "after", "has_sink"),
    [
        ("", 2, True),
        ("[\\x00-\\x7f]*", 1, False),
        ("[^\\x00-\\x7f]", 1, True),
        ("a*", 2, True),
        ("abc", 5, True),
        ("a{2,4}", 6, True),
        ("(a|b)*a(a|b){2}", 9, True),
    ],
)
def test_known_minimal_counts(pattern: str, after: int, has_sink: bool) -> None:
    m = check_minimization(pattern, ABC_WORDS).minimized
    assert m.num_states == after
    assert (m.sink is not None) is has_sink


def test_empty_language_is_single_rejecting_sink() -> None:
    m = minimal("[^\\x00-\\x7f]")
    assert m.num_states == 1
    assert m.accepting == frozenset()
    assert m.sink == 0
    assert m.classes == (frozenset(ALPHABET),)
    assert m.table == ((0,),)


def test_dead_states_are_merged_into_one_sink() -> None:
    dfa = dfa_of("a[^\\x00-\\x7f]")
    # Unminimized: start, a non-empty dead subset after "a", and the empty-subset sink.
    assert dfa.num_states == 3
    assert dfa.sink is not None
    result = minimize(dfa, Budget())
    assert result.after == 1
    assert result.minimized.sink == 0
    assert result.blocks == ((0, 1, 2),)

    dfa = dfa_of("b|a[^\\x00-\\x7f]")
    result = minimize(dfa, Budget())
    m = result.minimized
    assert result.after == 3  # start, accept after "b", one merged dead state
    assert m.sink is not None
    assert len(result.blocks[m.sink]) >= 2


def test_idempotent() -> None:
    for pattern in CORPUS:
        first = minimize(dfa_of(pattern), Budget())
        second = minimize(first.minimized, Budget())
        assert second.minimized == first.minimized
        assert second.before == second.after == first.after
        assert second.blocks == tuple((i,) for i in range(first.after))
        assert second.dfa is first.minimized


def test_source_metadata_is_separate_from_state_identity() -> None:
    a = minimize(dfa_of("a|b"), Budget())
    b = minimize(dfa_of("[ab]"), Budget())
    assert a.minimized == b.minimized
    assert hash(a.minimized) == hash(b.minimized)
    assert a.blocks != b.blocks  # different source DFAs, same minimal automaton
    assert not hasattr(a.minimized, "subsets")


def test_deterministic_repeat() -> None:
    first = [minimize(dfa_of(p), Budget()) for p in CORPUS]
    second = [minimize(dfa_of(p), Budget()) for p in CORPUS]
    assert [(r.minimized, r.blocks) for r in first] == [(r.minimized, r.blocks) for r in second]


def test_unreachable_states_are_dropped() -> None:
    # State 2 is unreachable; state 1 and 3 are equivalent accepting states.
    dfa = DFA(
        num_states=4,
        accepting=frozenset({1, 3}),
        classes=(frozenset(set(ALPHABET) - {97}), frozenset({97})),
        class_of=tuple(1 if c == 97 else 0 for c in ALPHABET),
        table=((3, 1), (1, 1), (0, 0), (3, 3)),
        sink=None,
        subsets=(frozenset({0}), frozenset({1}), frozenset({2}), frozenset({3})),
    )
    result = minimize(dfa, Budget())
    assert result.before == 4
    assert result.after == 2
    assert result.blocks == ((0,), (1, 3))
    m = result.minimized
    assert m.sink is None
    assert m.classes == (frozenset(ALPHABET),)
    assert m.table == ((1,), (1,))
    assert m.accepting == frozenset({1})


def test_rejects_non_dfa_and_bad_side() -> None:
    with pytest.raises(TypeError):
        minimize("a", Budget())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="side"):
        minimize(dfa_of("a"), Budget(), "both")  # type: ignore[arg-type]


# ---------------------------------------------------------------- budget


def test_deadline_on_entry_reports_side() -> None:
    dfa = dfa_of("(a|b)*abb")
    now = [0.0]
    budget = Budget(clock=lambda: now[0])
    now[0] = 9.0
    with pytest.raises(BudgetExceeded) as info:
        minimize(dfa, budget, "old")
    assert (info.value.kind, info.value.side) == ("deadline", "old")


def jumping_clock(late_from: int) -> Callable[[], float]:
    """Fake clock: reads 0.0 for the first ``late_from`` reads, then 5.0 (past deadline)."""
    ticks = itertools.count()
    return lambda: 0.0 if next(ticks) < late_from else 5.0


def test_deadline_trips_during_refinement_of_large_dfa() -> None:
    dfa = dfa_of("(a|b)*a(a|b){9}")
    assert dfa.num_states == 1026
    reads = itertools.count()

    def counting() -> float:
        next(reads)
        return 0.0

    minimize(dfa, Budget(clock=counting))
    total = next(reads)
    assert total > 100  # periodic checks during refinement, not just entry and exit

    # The clock jumps past the deadline at read k; each k must trip inside minimize.
    for k in (3, 10, total // 2, total - 2):
        with pytest.raises(BudgetExceeded) as info:
            minimize(dfa, Budget(clock=jumping_clock(k)), "new")
        assert (info.value.kind, info.value.side) == ("deadline", "new")


def test_deadline_checked_after_model_is_built() -> None:
    dfa = dfa_of("a")
    reads = itertools.count()

    def counting() -> float:
        next(reads)
        return 0.0

    minimize(dfa, Budget(clock=counting))
    total = next(reads)
    readings = [0.0] * (total - 1) + [5.0]  # only the final read is late
    with pytest.raises(BudgetExceeded):
        minimize(dfa, Budget(clock=lambda: readings.pop(0)))


def test_near_budget_dfa_minimizes_within_load_tolerant_limit() -> None:
    # AUDIT-9: the compile also runs under a constant clock (it flaked on the 2 s deadline
    # under CPU load, BudgetExceeded kind "deadline").
    dfa = compile_pattern("(.{0,100}){19}", Budget(clock=lambda: 0.0)).dfa
    assert 1800 < dfa.num_states <= 2000
    # AUDIT-9: constant clock so load cannot trip the 2 s budget deadline; the wall-clock guard
    # is a load-tolerant 20 s (measured ~0.5 s idle on the dev machine, best of 3).
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        result = minimize(dfa, Budget(clock=lambda: 0.0))
        best = min(best, time.perf_counter() - started)
    assert result.after <= result.before
    assert best < 20.0, best
    m = result.minimized
    # Language: strings without LF of length 0..1900.
    assert m.num_states == 1902
    assert run(m, "x" * 1900)
    assert not run(m, "x" * 1901)
    assert not run(m, "x\n")


def test_blowup_dfa_reduces() -> None:
    result = minimize(dfa_of("(a|b)*a(a|b){9}"), Budget())
    assert result.before == 1026
    assert result.after == 1025  # 2**10 suffix states + sink


# ---------------------------------------------------------------- model validation


def _valid_kwargs() -> dict[str, object]:
    return {
        "num_states": 2,
        "accepting": frozenset({0}),
        "classes": (frozenset(ALPHABET),),
        "class_of": (0,) * 128,
        "table": ((1,), (1,)),
        "sink": 1,
    }


def test_minimized_model_accepts_valid_and_queries() -> None:
    m = MinimizedDFA(**_valid_kwargs())  # type: ignore[arg-type]
    assert m.step(0, 0) == 1
    assert m.row(0) == (1,) * 128
    assert m.transitions == ((1,) * 128, (1,) * 128)
    assert m.is_accepting(0)
    assert not m.is_accepting(1)


@pytest.mark.parametrize(
    "change",
    [
        {"num_states": 0},
        {"num_states": True},
        {"start": 1},
        {"accepting": {0}},
        {"accepting": frozenset({2})},
        {"class_of": (0,) * 127},
        {"class_of": (1,) * 128},
        {"classes": (frozenset(range(64)), frozenset(range(64, 128)))},
        {"classes": (frozenset(),), "class_of": (0,) * 128},
        {
            "classes": (frozenset(range(64, 128)), frozenset(range(64))),
            "class_of": tuple(1 if c < 64 else 0 for c in range(128)),
        },
        {"classes": (frozenset(range(127)),), "class_of": (0,) * 128},
        {
            "classes": (frozenset(range(64)), frozenset(range(32, 128))),
            "class_of": tuple(0 if c < 64 else 1 for c in range(128)),
        },
        {"table": ((1,),)},
        {"table": ((1,), (2,))},
        {"table": ((1, 1), (1, 1))},
        {"sink": 0},
        {"sink": 5},
        {"sink": 1, "table": ((1,), (0,))},
        # SEC-2/3: exact types; start must be the plain int 0.
        {"start": 0.0},
        {"start": False},
        {"start": "0"},
        {"table": [(1,), (1,)]},
        {"table": ((1,), [1])},
        {"table": ((True,), (1,))},
        {"classes": [frozenset(ALPHABET)]},
        {"classes": (set(ALPHABET),)},
        {"class_of": [0] * 128},
        {"class_of": (False,) * 128},
        {"accepting": frozenset({True})},
    ],
)
def test_minimized_model_rejects_invalid(change: dict[str, object]) -> None:
    kwargs = _valid_kwargs() | change
    with pytest.raises(ValueError, match="minimized DFA"):
        MinimizedDFA(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(("state", "code"), [(-1, 0), (2, 0), (0, -1), (0, 128), (True, 0)])
def test_minimized_model_query_ranges(state: int, code: int) -> None:
    m = MinimizedDFA(**_valid_kwargs())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="out of range|ASCII code"):
        m.step(state, code)
    if not 0 <= code < 128:
        return
    with pytest.raises(ValueError, match="out of range"):
        m.row(state)
    with pytest.raises(ValueError, match="out of range"):
        m.is_accepting(state)


def _dfa_kwargs() -> dict[str, object]:
    return {
        "num_states": 2,
        "accepting": frozenset({1}),
        "classes": (frozenset(ALPHABET),),
        "class_of": (0,) * 128,
        "table": ((1,), (1,)),
        "sink": None,
        "subsets": (frozenset({0}), frozenset({1})),
    }


@pytest.mark.parametrize(
    "change",
    [
        {"start": 0.0},
        {"start": False},
        {"table": [(1,), (1,)]},
        {"table": ((1,), [1])},
        {"classes": [frozenset(ALPHABET)]},
        {"classes": (set(ALPHABET),)},
        {"class_of": [0] * 128},
        {"subsets": [frozenset({0}), frozenset({1})]},
        {"subsets": ({0}, frozenset({1}))},
    ],
)
def test_dfa_model_rejects_inexact_types(change: dict[str, object]) -> None:
    DFA(**_dfa_kwargs())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="DFA"):
        DFA(**(_dfa_kwargs() | change))  # type: ignore[arg-type]


def chain_dfa(n: int, split: bool) -> DFA:
    """Hand-built ``n``-state chain: every code moves ``i -> i + 1``; only the end accepts.

    Each Hopcroft split peels one state off a large block, the worst case for a split cost
    proportional to block size (CR-1).
    """
    classes = (frozenset(range(64)), frozenset(range(64, 128))) if split else (frozenset(ALPHABET),)
    class_of = tuple(1 if split and c >= 64 else 0 for c in ALPHABET)
    width = len(classes)
    return DFA(
        num_states=n,
        accepting=frozenset({n - 1}),
        classes=classes,
        class_of=class_of,
        table=tuple((min(i + 1, n - 1),) * width for i in range(n)),
        sink=None,
        subsets=tuple(frozenset({i}) for i in range(n)),
    )


@pytest.mark.parametrize("split", [False, True])
def test_chain_worst_case_minimizes_quickly(split: bool) -> None:
    dfa = chain_dfa(2000, split)
    # AUDIT-9: measured ~0.01 s idle; 10 s is a load-tolerant gross-regression guard only.
    started = time.perf_counter()
    result = minimize(dfa, Budget(clock=lambda: 0.0))
    elapsed = time.perf_counter() - started
    assert elapsed < 10.0, elapsed
    m = result.minimized
    assert result.after == 2000  # every chain position is distinguishable
    assert len(m.classes) == 1  # split classes coarsen back to one
    assert m.sink is None
    assert run(m, "x" * 1999)
    assert not run(m, "x" * 1998)


def _permuted_finer_copy(dfa: DFA) -> DFA:
    """Same language: states renumbered (start kept at 0), singleton classes, plus one
    unreachable state."""
    n = dfa.num_states
    perm = [0] + list(range(n - 1, 0, -1))  # old id -> new id
    inverse = [0] * n
    for old, new in enumerate(perm):
        inverse[new] = old
    rows = dfa.transitions
    table = tuple(tuple(perm[rows[inverse[s]][c]] for c in ALPHABET) for s in range(n))
    table += (table[0],)  # unreachable duplicate of the start state
    subsets = tuple(dfa.subsets[inverse[s]] for s in range(n)) + (frozenset({10**6}),)
    return DFA(
        num_states=n + 1,
        accepting=frozenset(perm[s] for s in dfa.accepting),
        classes=tuple(frozenset({c}) for c in ALPHABET),
        class_of=tuple(ALPHABET),
        table=table,
        sink=None if dfa.sink is None else perm[dfa.sink],
        subsets=subsets,
    )


@pytest.mark.parametrize(
    "pattern", ["(a|b)*abb", "\\w+@\\w+\\.com", "a[^\\x00-\\x7f]|b*", "(ab|a)*b?"]
)
def test_permuted_finer_hand_built_dfa_minimizes_identically(pattern: str) -> None:
    dfa = dfa_of(pattern)
    copy = _permuted_finer_copy(dfa)
    assert copy.table != dfa.table
    for text in SAMPLE_WORDS[:2000]:
        assert run(copy, text) is run(dfa, text)
    expected = minimize(dfa, Budget()).minimized
    result = minimize(copy, Budget())
    assert result.minimized == expected
    assert result.before == dfa.num_states + 1
    assert sum(len(b) for b in result.blocks) == dfa.num_states  # unreachable state dropped
