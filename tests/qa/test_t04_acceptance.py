"""Independent QA acceptance tests for T04 (FR-005 AUTO-03 reduction and preservation,
FR-008 TRACE-01 prefix sequences / empty input, NFR-003 determinism).

Derived from docs/LANGUAGE_SPEC.md (Analysis semantics, Hard initial budgets),
docs/architecture/API.md (trace, metrics minimized_states), docs/DECISIONS.md (D-031,
D-034..D-040) and the public docstrings of regex_change.automata. Written without reading
the developer's T04 unit tests.

Independent oracles used here:
- Python ``re.fullmatch(p, s, re.ASCII)`` run ONLY as a bounded test oracle inside a
  time-limited subprocess (list argv, ``-I``, data passed as JSON on stdin, never
  interpolated into a command line), on fixed or seeded small patterns and enumerated
  short inputs.
- An exhaustive product-BFS language-equality check over all 128 codes (written here).
- A Moore-style partition refinement over all 128 codes and a brute-force pairwise
  distinguishing-suffix BFS (written here) for minimality.
- Hand-derived minimal DFAs (reasoning in comments) and hand-built DFAs via public models.
Finite enumeration checks the implementation; it is not a universal proof.
Sample patterns are data; nothing here is evaluated or passed to a shell.
"""

from __future__ import annotations

import itertools
import json
import os
import random
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

import pytest

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.automata import (
    DFA,
    MAX_TRACE_LENGTH,
    Automaton,
    MinimizationResult,
    MinimizedDFA,
    Trace,
    TraceInputError,
    accepts,
    check_trace_input,
    compile_pattern,
    minimize,
    trace,
    trace_pair,
)

ROOT = Path(__file__).resolve().parents[2]
EXTRAS = "\x00\n\x7f"  # NUL, LF, DEL
ORACLE_TIMEOUT = 120
ALL = frozenset(range(128))

# --------------------------------------------------------------------------- oracle

_ORACLE_SCRIPT = """
import json, re, sys, warnings
warnings.simplefilter("ignore")
data = json.load(sys.stdin)
out = []
for item in data:
    try:
        rx = re.compile(item["p"], re.ASCII)
    except re.error:
        out.append(None)
        continue
    out.append([rx.fullmatch(s) is not None for s in item["s"]])
json.dump(out, sys.stdout)
"""


def _run_oracle(items: list[tuple[str, list[str]]]) -> list[list[bool] | None]:
    payload = json.dumps([{"p": p, "s": s} for p, s in items], ensure_ascii=True)
    proc = subprocess.run(
        [sys.executable, "-I", "-c", _ORACLE_SCRIPT],
        input=payload,
        capture_output=True,
        text=True,
        timeout=ORACLE_TIMEOUT,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    result = json.loads(proc.stdout)
    assert isinstance(result, list)
    assert len(result) == len(items)
    return cast(list[list[bool] | None], result)


def _strings(alphabet: str, max_len: int) -> list[str]:
    out: list[str] = []
    for n in range(max_len + 1):
        out.extend("".join(t) for t in itertools.product(alphabet, repeat=n))
    return out


def _inputs_for(alphabet: str) -> list[str]:
    alpha = "".join(sorted(set(alphabet) - set(EXTRAS)))
    base = 5 if len(alpha) <= 2 else 4
    found = set(_strings(alpha, base))
    found.update(_strings(alpha + EXTRAS, 2))
    for s in _strings(alpha, 2):
        for e in EXTRAS:
            found.update({s + e, e + s, s[:1] + e + s[1:]})
    return sorted(found)


# --------------------------------------------------------------- independent helpers


def _budget() -> Budget:
    return Budget()


def _dfa(pattern: str) -> DFA:
    return compile_pattern(pattern, _budget()).dfa


def _min(pattern: str) -> MinimizationResult:
    return minimize(_dfa(pattern), _budget())


def _full(a: Automaton) -> list[tuple[int, ...]]:
    return [a.row(s) for s in range(a.num_states)]


def _equivalent(x: Automaton, y: Automaton) -> str | None:
    """Exhaustive reachable product BFS over all 128 codes. Returns None when the languages
    are equal, else a shortest distinguishing string."""
    fx, fy = _full(x), _full(y)
    start = (x.start, y.start)
    parent: dict[tuple[int, int], tuple[tuple[int, int], int] | None] = {start: None}
    queue = deque([start])
    while queue:
        p, q = pair = queue.popleft()
        if (p in x.accepting) != (q in y.accepting):
            chars: list[str] = []
            cur = pair
            while (link := parent[cur]) is not None:
                cur, code = link
                chars.append(chr(code))
            return "".join(reversed(chars))
        for code in range(128):
            nxt = (fx[p][code], fy[q][code])
            if nxt not in parent:
                parent[nxt] = (pair, code)
                queue.append(nxt)
    return None


def _reachable(a: Automaton) -> set[int]:
    full = _full(a)
    seen = {a.start}
    stack = [a.start]
    while stack:
        for t in full[stack.pop()]:
            if t not in seen:
                seen.add(t)
                stack.append(t)
    return seen


def _moore_classes(a: Automaton, states: set[int] | None = None) -> int:
    """Number of Myhill-Nerode classes among ``states`` (default: reachable) by Moore
    refinement over all 128 codes."""
    full = _full(a)
    keep = sorted(states if states is not None else _reachable(a))
    part = {s: int(s in a.accepting) for s in keep}
    count = len(set(part.values()))
    while True:
        sigs = {s: (part[s], tuple(part[t] for t in full[s])) for s in keep}
        ids: dict[tuple[int, tuple[int, ...]], int] = {}
        new = {s: ids.setdefault(sigs[s], len(ids)) for s in keep}
        if len(ids) == count:
            return count
        part, count = new, len(ids)


def _distinguishing_suffix(a: Automaton, p: int, q: int) -> str | None:
    """Brute-force shortest suffix telling ``p`` and ``q`` apart (BFS on state pairs)."""
    full = _full(a)
    parent: dict[tuple[int, int], tuple[tuple[int, int], int] | None] = {(p, q): None}
    queue = deque([(p, q)])
    while queue:
        x, y = pair = queue.popleft()
        if (x in a.accepting) != (y in a.accepting):
            chars: list[str] = []
            cur = pair
            while (link := parent[cur]) is not None:
                cur, code = link
                chars.append(chr(code))
            return "".join(reversed(chars))
        for code in range(128):
            nxt = (full[x][code], full[y][code])
            if nxt not in parent:
                parent[nxt] = (pair, code)
                queue.append(nxt)
    return None


def _run_from(a: Automaton, state: int, text: str) -> int:
    for ch in text:
        state = a.step(state, ord(ch))
    return state


def _dead_states(a: Automaton) -> set[int]:
    full = _full(a)
    reverse: dict[int, set[int]] = {s: set() for s in range(a.num_states)}
    for s in range(a.num_states):
        for t in full[s]:
            reverse[t].add(s)
    alive = set(a.accepting)
    stack = list(alive)
    while stack:
        for src in reverse[stack.pop()]:
            if src not in alive:
                alive.add(src)
                stack.append(src)
    return set(range(a.num_states)) - alive


def _canonical_bfs_is_identity(a: Automaton) -> bool:
    order = {a.start: 0}
    queue = [a.start]
    full = _full(a)
    for s in queue:
        for code in range(128):
            t = full[s][code]
            if t not in order:
                order[t] = len(order)
                queue.append(t)
    return all(k == v for k, v in order.items()) and len(order) == a.num_states


def _coarsest_classes(a: Automaton) -> list[frozenset[int]]:
    full = _full(a)
    groups: dict[tuple[int, ...], set[int]] = {}
    for code in range(128):
        groups.setdefault(tuple(full[s][code] for s in range(a.num_states)), set()).add(code)
    return sorted((frozenset(g) for g in groups.values()), key=min)


def _check_minimal(res: MinimizationResult, original: Automaton) -> None:
    """All AUTO-03 structural claims checked independently."""
    m = res.minimized
    assert isinstance(m, MinimizedDFA)
    assert res.before == original.num_states
    assert res.after == m.num_states == m.minimized_states == m.dfa_states
    assert res.after <= res.before
    # preservation: exhaustive product proof over 128 codes
    assert _equivalent(original, m) is None
    # minimality: every state reachable and pairwise distinguishable
    assert _reachable(m) == set(range(m.num_states))
    assert _moore_classes(m) == m.num_states
    # the minimal size equals the number of Myhill-Nerode classes of the original
    assert _moore_classes(original) == m.num_states
    # dead state: at most one, and equal to ``sink`` (None if none)
    dead = _dead_states(m)
    assert len(dead) <= 1
    assert m.sink == (next(iter(dead)) if dead else None)
    if m.sink is not None:
        assert m.sink not in m.accepting
        assert set(m.row(m.sink)) == {m.sink}
    # canonical numbering and coarsest classes (D-036)
    assert m.start == 0
    assert _canonical_bfs_is_identity(m)
    assert list(m.classes) == _coarsest_classes(m)
    # blocks: partition of reachable original states, consistent with transitions
    reach = _reachable(original)
    flat = [s for block in res.blocks for s in block]
    assert len(res.blocks) == m.num_states
    assert sorted(flat) == sorted(reach)
    assert all(list(b) == sorted(b) and b for b in res.blocks)
    block_of = {s: i for i, b in enumerate(res.blocks) for s in b}
    ofull, mfull = _full(original), _full(m)
    for s in reach:
        i = block_of[s]
        assert (s in original.accepting) == (i in m.accepting)
        for code in range(128):
            assert block_of[ofull[s][code]] == mfull[i][code]


def _classes_tuple(
    parts: Sequence[frozenset[int]],
) -> tuple[tuple[frozenset[int], ...], tuple[int, ...]]:
    classes = tuple(sorted(parts, key=min))
    class_of = [0] * 128
    for i, c in enumerate(classes):
        for code in c:
            class_of[code] = i
    return classes, tuple(class_of)


def _hand_dfa(
    num: int, accepting: set[int], parts: Sequence[frozenset[int]], delta: Callable[[int, int], int]
) -> DFA:
    """Hand-built DFA via the public model. ``delta(state, code)`` must be constant per part."""
    classes, class_of = _classes_tuple(parts)
    table = tuple(tuple(delta(s, min(c)) for c in classes) for s in range(num))
    for s in range(num):
        for c in classes:
            assert len({delta(s, code) for code in c}) == 1
    return DFA(
        num_states=num,
        accepting=frozenset(accepting),
        classes=classes,
        class_of=class_of,
        table=table,
        sink=None,
        subsets=tuple(frozenset({i}) for i in range(num)),
    )


def _hand_min(
    accepting: set[int], parts: Sequence[frozenset[int]], rows: list[list[int]], sink: int | None
) -> MinimizedDFA:
    classes, class_of = _classes_tuple(parts)
    assert [min(c) for c in classes] == [min(c) for c in parts], "give parts in order"
    return MinimizedDFA(
        num_states=len(rows),
        accepting=frozenset(accepting),
        classes=classes,
        class_of=class_of,
        table=tuple(tuple(r) for r in rows),
        sink=sink,
    )


A, B = ord("a"), ord("b")

# --------------------------------------------------------------------------- corpus

CORPUS: list[tuple[str, str]] = [
    # epsilon forms
    ("", "ab"),
    ("()", "ab"),
    ("(|a)", "ab"),
    ("a|", "ab"),
    ("(())*", "a"),
    ("(|)(|)", "a"),
    # empty language / empty class (D-020)
    (r"[^\x00-\x7F]", "ab"),
    (r"a[^\x00-\x7F]b", "ab"),
    (r"[^\x00-\x7F]*", "a"),
    (r"a|b[^\x00-\x7F]", "ab"),
    (r"(a[^\x00-\x7F])*b", "ab"),
    (r"a[^\x00-\x7F]*", "ab"),
    # classes, overlapping alternatives
    ("[a-c]", "abcd"),
    ("[^a-c]", "ad"),
    ("[a-c]|[b-d]", "abde"),
    ("[ab]*a[ab]", "ab"),
    ("a|ab|abc", "abc"),
    ("(a|ab)(c|bcd)(d*)", "abcd"),
    ("ab|ac|ad", "abcd"),
    ("(a|b)*abb", "ab"),
    ("(a|b)*a(a|b)(a|b)", "ab"),
    # nested repeats
    ("((a|b)*c)+", "abc"),
    ("((a*)*b)*", "ab"),
    ("(a{1,2}){2,3}", "a"),
    ("((ab)?){2}", "ab"),
    ("(a|b){2,}", "ab"),
    ("(a+b+)+", "ab"),
    ("a{3}", "a"),
    ("(a*b*)*", "ab"),
    ("(a?){3}a{0,2}", "a"),
    # dot vs LF
    (".", "a"),
    (".*", "a"),
    (".a.", "ab"),
    ("[^\\n]*\\n", "a"),
    ("(.|\\n)*", "a"),
    ("\\n+", "a"),
    # escapes
    (r"\.\*", "a.*"),
    (r"\x41\x7f", "A"),
    (r"\t|\r", "a\t\r"),
    (r"\d\D", "a1"),
    (r"\w+", "a_ "),
    (r"\s*x", "x \t"),
    (r"\S\s", "a "),
    (r"[\]\-]", "a]-"),
    ("\\\\", "\\a"),
    (r"[\x00-\x09]+", "a\t"),
    ("a b", "a "),
    ("[.]", "a."),
]
CORPUS_IDS = [f"m{i:02d}" for i in range(len(CORPUS))]


@pytest.fixture(scope="module")
def corpus_oracle() -> dict[str, tuple[list[str], list[bool]]]:
    items = [(p, _inputs_for(alpha)) for p, alpha in CORPUS]
    results = _run_oracle(items)
    table: dict[str, tuple[list[str], list[bool]]] = {}
    for (p, inputs), res in zip(items, results, strict=True):
        assert res is not None, f"oracle rejected corpus pattern {p!r}"
        table[p] = (inputs, res)
    return table


# ------------------------------------------------------------ AUTO-03 preservation


def test_oracle_sanity() -> None:
    assert _run_oracle([("a|b", ["", "a", "b", "ab"]), ("(", ["x"])]) == [
        [False, True, True, False],
        None,
    ]


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_minimized_preserves_language_vs_oracle(
    pattern: str, alphabet: str, corpus_oracle: dict[str, tuple[list[str], list[bool]]]
) -> None:
    inputs, expected = corpus_oracle[pattern]
    dfa = _dfa(pattern)
    m = minimize(dfa, _budget()).minimized
    bad = []
    for s, want in zip(inputs, expected, strict=True):
        d, mm = accepts(dfa, s), accepts(m, s)
        t = trace(m, s).accepted
        if not (d == mm == t == want):
            bad.append((s, want, d, mm, t))
    assert not bad, f"{pattern!r}: (input, oracle, dfa, min, trace) {bad[:10]}"


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_minimized_structure_and_minimality(pattern: str, alphabet: str) -> None:
    dfa = _dfa(pattern)
    res = minimize(dfa, _budget())
    assert res.dfa is dfa
    _check_minimal(res, dfa)


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_pairwise_distinguishing_suffix_bruteforce(pattern: str, alphabet: str) -> None:
    m = _min(pattern).minimized
    for p, q in itertools.combinations(range(m.num_states), 2):
        suffix = _distinguishing_suffix(m, p, q)
        assert suffix is not None, f"{pattern!r}: states {p} and {q} are equivalent"
        assert (_run_from(m, p, suffix) in m.accepting) != (_run_from(m, q, suffix) in m.accepting)


_ATOMS = ["a", "b", "c", ".", "[ab]", "[^b]", "[a-c]", r"\n", r"[^\x00-\x7F]", r"\x61", "[b\\n]"]
_QUANTS = ["", "", "", "*", "+", "?", "{0}", "{2}", "{0,2}", "{1,}", "{1,3}"]


def _gen(rng: random.Random, depth: int) -> str:
    roll = rng.random()
    if depth <= 0 or roll < 0.3:
        if rng.random() < 0.05:
            return ""
        return rng.choice(_ATOMS) + rng.choice(_QUANTS)
    if roll < 0.55:
        return "".join(_gen(rng, depth - 1) for _ in range(rng.randint(1, 3)))
    if roll < 0.75:
        return "|".join(_gen(rng, depth - 1) for _ in range(rng.randint(2, 3)))
    return "(" + _gen(rng, depth - 1) + ")" + rng.choice(_QUANTS)


def test_grammar_generated_minimization_preserves_language() -> None:
    rng = random.Random(20261114)  # noqa: S311 - deterministic test data, not crypto
    patterns = sorted({_gen(rng, 4) for _ in range(300)})
    patterns = [p for p in patterns if len(p) <= 256]
    inputs = _strings("abc", 4) + ["\x00", "\n", "\x7f", "a\n", "\na", "b\x7f", "d"]
    results = _run_oracle([(p, inputs) for p in patterns])
    bad = []
    accepted = 0
    for pattern, res in zip(patterns, results, strict=True):
        assert res is not None, pattern
        dfa = _dfa(pattern)
        mres = minimize(dfa, _budget())
        m = mres.minimized
        assert mres.after <= mres.before
        assert _equivalent(dfa, m) is None, pattern
        assert _moore_classes(m) == m.num_states, pattern
        assert len(_dead_states(m)) <= 1
        for s, want in zip(inputs, res, strict=True):
            accepted += want
            if not (accepts(dfa, s) == accepts(m, s) == want):
                bad.append((pattern, s, want))
    assert len(patterns) > 150
    assert accepted > 500
    assert not bad, bad[:10]


def _random_dfa(rng: random.Random, num: int) -> DFA:
    cuts = sorted(rng.sample(range(1, 128), rng.randint(0, 3)))
    bounds = [0, *cuts, 128]
    parts = [frozenset(range(bounds[i], bounds[i + 1])) for i in range(len(bounds) - 1)]
    k = len(parts)
    table = [[rng.randrange(num) for _ in range(k)] for _ in range(num)]
    acc = {s for s in range(num) if rng.random() < 0.35}
    index = {code: i for i, p in enumerate(parts) for code in p}
    return _hand_dfa(num, acc, parts, lambda s, code: table[s][index[code]])


def _renumber(dfa: DFA, rng: random.Random) -> DFA:
    """Same automaton with states permuted (start stays 0) and classes split further."""
    n = dfa.num_states
    rest = list(range(1, n))
    rng.shuffle(rest)
    perm = [0, *rest]  # old -> new
    inv = {new: old for old, new in enumerate(perm)}
    parts: list[frozenset[int]] = []
    for cls in dfa.classes:
        codes = sorted(cls)
        if len(codes) > 1 and rng.random() < 0.7:
            cut = rng.randint(1, len(codes) - 1)
            parts.extend([frozenset(codes[:cut]), frozenset(codes[cut:])])
        else:
            parts.append(frozenset(codes))
    acc = {perm[s] for s in dfa.accepting}
    return _hand_dfa(n, acc, parts, lambda s, code: perm[dfa.step(inv[s], code)])


def test_random_hand_built_dfas_minimize_correctly_and_canonically() -> None:
    rng = random.Random(4004)  # noqa: S311 - deterministic test data, not crypto
    unreachable_seen = 0
    for _ in range(250):
        dfa = _random_dfa(rng, rng.randint(1, 12))
        res = minimize(dfa, _budget())
        _check_minimal(res, dfa)
        unreachable_seen += len(_reachable(dfa)) < dfa.num_states
        other = _renumber(dfa, rng)
        assert minimize(other, _budget()).minimized == res.minimized
    assert unreachable_seen > 10


# -------------------------------------------------- reduction: hand-derived examples


def _rest(*codes: int) -> frozenset[int]:
    return ALL - set(codes)


def test_textbook_abb_exact_minimal_dfa() -> None:
    # (a|b)*abb: Myhill-Nerode classes over {a,b} are "no progress" (start), "a", "ab",
    # "abb" (accepting) -> 4 live states, plus one dead state for any other code: 5.
    # Canonical BFS from start expanding classes by smallest code (rest=0, a=97, b=98):
    # 0 start: rest->dead(new id 1), a->"a"(new id 2), b->0
    # 1 dead: all->1
    # 2 "a": rest->1, a->2, b->"ab"(new id 3)
    # 3 "ab": rest->1, a->2, b->"abb"(new id 4)
    # 4 "abb": rest->1, a->2, b->0
    expected = _hand_min(
        {4},
        [_rest(A, B), frozenset({A}), frozenset({B})],
        [[1, 2, 0], [1, 1, 1], [1, 2, 3], [1, 2, 4], [1, 2, 0]],
        1,
    )
    dfa = _dfa("(a|b)*abb")
    res = minimize(dfa, _budget())
    assert res.minimized == expected
    assert res.after == 5
    assert res.before == dfa.num_states >= 5
    # Textbook subset construction from a Thompson NFA gives A..E with A == C (Dragon book
    # fig. 3.36) plus the materialized sink: 6 before, 5 after (A and C merge). Observed 6.
    assert res.before == 6
    assert sorted(len(b) for b in res.blocks) == [1, 1, 1, 1, 2]


@pytest.mark.parametrize(
    ("pattern", "accepting", "parts", "rows", "sink"),
    [
        # "a": start -rest-> dead(1), -a-> accept(2); dead and accept go to dead.
        ("a", {2}, [_rest(A), frozenset({A})], [[1, 2], [1, 1], [1, 1]], 1),
        # ".": start -[^LF] (smallest 0)-> accept(1), -LF-> dead(2).
        (".", {1}, [_rest(10), frozenset({10})], [[1, 2], [2, 2], [2, 2]], 2),
        # ".*": dot excludes LF, so: 0 accepting loops on [^LF] (smallest code 0), LF goes to
        # dead (new id 1). (A first QA draft wrongly said one state; corrected by hand.)
        (".*", {0}, [_rest(10), frozenset({10})], [[0, 1], [1, 1]], 1),
        # "(.|\n)*": all ASCII strings: one accepting state, no dead state.
        ("(.|\\n)*", {0}, [ALL], [[0]], None),
        # empty language: a single rejecting absorbing state which is the sink.
        (r"[^\x00-\x7F]", set(), [ALL], [[0]], 0),
        # "": start accepting, every code goes to dead(1).
        ("", {0}, [ALL], [[1], [1]], 1),
        # "a*": start accepting loops on a; rest -> dead(1).
        ("a*", {0}, [_rest(A), frozenset({A})], [[1, 0], [1, 1]], 1),
        # "a(ba)*": the residual after "ab" is again a(ba)*, i.e. equal to the start state.
        # So: 0 -rest-> dead (new id 1), -a-> 2 (accepting), -b-> 1; 2 -b-> 0, else dead.
        # (A first QA draft listed 4 states, missing that "ab" returns to start.)
        (
            "a(ba)*",
            {2},
            [_rest(A, B), frozenset({A}), frozenset({B})],
            [[1, 2, 1], [1, 1, 1], [1, 1, 0]],
            1,
        ),
        # "a{3}": chain 0 -a-> 2 -a-> 3 -a-> 4 (acc), dead discovered first as id 1.
        (
            "a{3}",
            {4},
            [_rest(A), frozenset({A})],
            [[1, 2], [1, 1], [1, 3], [1, 4], [1, 1]],
            1,
        ),
    ],
    ids=["a", "dot", "dotstar", "anystar", "empty_lang", "epsilon", "astar", "aba", "a3"],
)
def test_hand_derived_exact_minimal_dfas(
    pattern: str,
    accepting: set[int],
    parts: list[frozenset[int]],
    rows: list[list[int]],
    sink: int | None,
) -> None:
    res = _min(pattern)
    assert res.minimized == _hand_min(accepting, parts, rows, sink)
    assert res.after == len(rows)


@pytest.mark.parametrize(("k", "expected"), [(1, 3), (2, 5), (3, 9), (5, 33), (9, 513), (10, 1025)])
def test_kth_from_last_minimal_size(k: int, expected: int) -> None:
    # (a|b)*a(a|b){k-1}: the k-th symbol from the end is 'a'. The Myhill-Nerode classes over
    # {a,b} are the 2^k windows of the last k symbols (shorter strings padded with 'b'),
    # pairwise distinguishable, plus one dead state for any other code: 2^k + 1.
    pattern = "(a|b)*a" + (f"(a|b){{{k - 1}}}" if k > 1 else "")
    dfa = _dfa(pattern)
    res = minimize(dfa, _budget())
    assert res.after == expected
    assert res.before == dfa.num_states >= expected
    assert res.minimized.sink is not None


def test_hand_built_redundant_dfa_exact_counts() -> None:
    # 6 states over classes rest/{a}: language "a*" with duplicates.
    # 0 start acc -a-> 1 (acc, duplicate of 0) -a-> 0; rest -> 2 or 3 (two dead copies);
    # 2,3 dead loop to each other; 4,5 unreachable (5 accepting).
    # Minimal: {0,1} accepting loop, {2,3} dead -> 2 states; 4,5 dropped; before = 6.
    def delta(s: int, code: int) -> int:
        if s in (0, 1):
            return 1 - s if code == A else 2 + s
        if s in (2, 3):
            return 5 - s
        return 4

    dfa = _hand_dfa(6, {0, 1, 5}, [_rest(A), frozenset({A})], delta)
    res = minimize(dfa, _budget())
    assert (res.before, res.after) == (6, 2)
    assert res.blocks == ((0, 1), (2, 3))
    assert res.minimized == _min("a*").minimized
    _check_minimal(res, dfa)


def test_hand_built_abb_any_numbering_equals_compiled() -> None:
    # Hand-built (a|b)*abb with a duplicated start state, two dead copies and
    # rest split into two classes; then many renumberings. All minimize identically.
    # states: 0 start, 1 "a", 2 "ab", 3 "abb", 4 start-copy, 5 dead, 6 dead-copy
    def delta(s: int, code: int) -> int:
        if s in (5, 6):
            return 11 - s
        if code == A:
            return 1
        if code == B:
            return {0: 4, 4: 0, 1: 2, 2: 3, 3: 4}[s]
        return 5 if code < 50 else 6

    parts = [
        frozenset(range(50)),
        frozenset(range(50, 128)) - {A, B},
        frozenset({A}),
        frozenset({B}),
    ]
    dfa = _hand_dfa(7, {3}, parts, delta)
    target = _min("(a|b)*abb").minimized
    res = minimize(dfa, _budget())
    assert res.minimized == target
    assert (res.before, res.after) == (7, 5)
    rng = random.Random(77)  # noqa: S311 - deterministic test data, not crypto
    for _ in range(20):
        assert minimize(_renumber(dfa, rng), _budget()).minimized == target


# ------------------------------------------------------------- canonical identity

EQUAL_PAIRS: list[tuple[str, str]] = [
    ("a|a", "a"),  # idempotent alternation
    ("(a)", "a"),  # grouping
    ("a{2}", "aa"),  # bounded repeat expansion
    ("a{0,}", "a*"),
    ("a{1,}", "aa*"),
    ("a+", "a*a"),
    ("a?", "a|"),
    ("a{0,1}", "(|a)"),
    ("a{2,3}", "aaa?"),
    ("a{0}", ""),
    ("(ab){0}c", "c"),
    ("a(ba)*", "(ab)*a"),  # shifting identity
    ("[a-c]", "a|b|c"),
    ("[ab]", "b|a"),  # commutativity
    (r"\w", "[A-Za-z0-9_]"),
    (r"\d", "[0-9]"),
    (r"\D", "[^0-9]"),
    (r"\s", "[ \\t\\n\\r\\x0b\\x0c]"),
    (r"\S", "[^ \\t\\n\\r\\x0b\\x0c]"),
    ("[^\\n]", "."),
    (".|\\n", r"[\x00-\x7F]"),
    ("(.|\\n)*", r"[\x00-\x7F]*"),
    ("(a|b)*", "(a*b*)*"),
    ("(a|b)*", "[ab]*"),
    ("(a*)*", "a*"),
    ("", "()"),
    ("", r"[^\x00-\x7F]*"),  # star of the empty language is epsilon
    (r"[^\x00-\x7F]", r"a[^\x00-\x7F]"),  # concatenation with empty language
    (r"y|x[^\x00-\x7F]", "y"),
    ("(a|b)c", "ac|bc"),  # distributivity
    ("(a|ab)(c|bcd)", "ac|abcd|abc|abbcd"),
    ("(a|b){1,3}", "[ab][ab]?[ab]?"),
    (r"\x41", "A"),
    (r"[\-a]", "\\-|a"),
    ("(a|b)*abb", "[ab]*abb"),
    ("(a+)+", "a+"),
]

UNEQUAL_PAIRS: list[tuple[str, str]] = [
    ("a", "b"),
    ("a*", "a+"),
    (".", r"[\x00-\x7F]"),
    ("", r"[^\x00-\x7F]"),
    ("a{2}", "a{3}"),
    ("(a|b)*abb", "(a|b)*ab"),
    (r"\w", "[A-Za-z0-9]"),
    ("a?", "a"),
    ("ab", "ba"),
    ("[^a]", "[^b]"),
]


@pytest.mark.parametrize(("left", "right"), EQUAL_PAIRS)
def test_equal_languages_give_identical_minimized(left: str, right: str) -> None:
    lm, rm = _min(left).minimized, _min(right).minimized
    assert _equivalent(_dfa(left), _dfa(right)) is None  # sanity of the algebra
    assert lm == rm
    assert hash(lm) == hash(rm)
    assert (lm.num_states, lm.accepting, lm.classes, lm.class_of, lm.table, lm.sink) == (
        rm.num_states,
        rm.accepting,
        rm.classes,
        rm.class_of,
        rm.table,
        rm.sink,
    )


@pytest.mark.parametrize(("left", "right"), UNEQUAL_PAIRS)
def test_unequal_languages_give_different_minimized(left: str, right: str) -> None:
    assert _equivalent(_dfa(left), _dfa(right)) is not None
    assert _min(left).minimized != _min(right).minimized


def test_all_corpus_minimized_distinct_iff_languages_differ() -> None:
    patterns = sorted({p for p, _ in CORPUS} | {p for pair in EQUAL_PAIRS for p in pair})
    mins = {p: _min(p).minimized for p in patterns}
    dfas = {p: _dfa(p) for p in patterns}
    for x, y in itertools.combinations(patterns, 2):
        same = _equivalent(dfas[x], dfas[y]) is None
        assert (mins[x] == mins[y]) == same, (x, y)


# ----------------------------------------------------- idempotence and metadata


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_idempotent(pattern: str, alphabet: str) -> None:
    first = _min(pattern).minimized
    again = minimize(first, _budget())
    assert again.dfa is first
    assert again.minimized == first
    assert again.before == again.after == first.num_states
    assert again.blocks == tuple((i,) for i in range(first.num_states))


def test_blocks_are_metadata_not_identity() -> None:
    # "a*" compiled vs a hand-built redundant 6-state DFA for a*: equal minimized automata,
    # different source metadata.
    r1 = _min("a*")

    def delta(s: int, code: int) -> int:
        if s in (0, 1):
            return 1 - s if code == A else 2 + s
        return 5 - s if s in (2, 3) else 4

    r2 = minimize(_hand_dfa(6, {0, 1, 5}, [_rest(A), frozenset({A})], delta), _budget())
    assert r1.minimized == r2.minimized
    assert r1.before != r2.before or r1.blocks != r2.blocks
    assert not hasattr(r1.minimized, "subsets")
    assert not hasattr(r1.minimized, "blocks")
    assert r1 != r2  # results differ (source), automata equal


def test_minimize_rejects_non_dfa() -> None:
    nfa = compile_pattern("a", _budget()).nfa
    for bad in (nfa, "a", None, 3):
        with pytest.raises(TypeError):
            minimize(cast(Any, bad), _budget())
    with pytest.raises(ValueError, match="side"):
        minimize(_dfa("a"), _budget(), cast(Any, "both"))


# ------------------------------------------------------- determinism (NFR-003)

_DUMP_SCRIPT = """
import json, sys
from regex_change.analysis.budget import Budget
from regex_change.automata import compile_pattern, minimize
out = []
for p in json.load(sys.stdin):
    r = minimize(compile_pattern(p, Budget()).dfa, Budget())
    m = r.minimized
    out.append([m.num_states, sorted(m.accepting), m.sink,
                [sorted(c) for c in m.classes], [list(t) for t in m.table],
                [list(b) for b in r.blocks], r.before, r.after])
json.dump(out, sys.stdout)
"""


def _dump(pattern: str) -> list[Any]:
    r = _min(pattern)
    m = r.minimized
    return [
        m.num_states,
        sorted(m.accepting),
        m.sink,
        [sorted(c) for c in m.classes],
        [list(t) for t in m.table],
        [list(b) for b in r.blocks],
        r.before,
        r.after,
    ]


@pytest.mark.parametrize("seed", ["0", "1", "987654"])
def test_minimized_tables_identical_across_hash_seeds(seed: str) -> None:
    patterns = [p for p, _ in CORPUS] + [p for pair in EQUAL_PAIRS for p in pair]
    # Not -I/-E: those would ignore PYTHONHASHSEED, which is exactly what is varied here.
    env = dict(os.environ, PYTHONHASHSEED=seed)
    proc = subprocess.run(
        [sys.executable, "-c", _DUMP_SCRIPT],
        input=json.dumps(patterns),
        capture_output=True,
        text=True,
        timeout=ORACLE_TIMEOUT,
        check=False,
        env=env,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert json.loads(proc.stdout) == [_dump(p) for p in patterns]


def test_repeated_minimization_identical_in_process() -> None:
    for p, _ in CORPUS:
        assert _dump(p) == _dump(p)


# ------------------------------------------------------------------ deadline


class _StepClock:
    """Returns 0.0 for the first ``ok`` reads, then a huge time; counts reads."""

    def __init__(self, ok: int) -> None:
        self.ok = ok
        self.reads = 0

    def __call__(self) -> float:
        self.reads += 1
        return 0.0 if self.reads <= self.ok else 1.0e9


@pytest.fixture(scope="module")
def big_dfa() -> DFA:
    return _dfa("(a|b)*a(a|b){9}")  # 1025 DFA states, minimal 1025 too


def test_constant_clock_never_trips_and_counts_reads(big_dfa: DFA) -> None:
    clock = _StepClock(10**9)
    res = minimize(big_dfa, Budget(clock=clock), "old")
    assert res.after == 1025
    assert clock.reads > 3  # construction + entry + refinement + exit checks


@pytest.mark.parametrize("side", ["old", "new", None])
def test_fake_clock_trips_minimize_at_every_check(big_dfa: DFA, side: Any) -> None:
    total = _StepClock(10**9)
    minimize(big_dfa, Budget(clock=total), side)
    reads = total.reads  # includes the construction read
    points = sorted({1, 2, 3, reads - 1, *range(1, reads, max(1, reads // 15))})
    for ok in points:
        clock = _StepClock(ok)
        with pytest.raises(BudgetExceeded) as info:
            minimize(big_dfa, Budget(clock=clock), side)
        assert info.value.kind == "deadline"
        assert info.value.side == side
        assert info.value.message.isascii()


def test_deadline_trips_mid_refinement_not_only_at_entry(big_dfa: DFA) -> None:
    total = _StepClock(10**9)
    minimize(big_dfa, Budget(clock=total))
    assert total.reads > 10, "minimize of 1025 states should read the clock repeatedly"


def _big_hand_dfa(cycle: int = 1990) -> DFA:
    # cycle + 10 states (2000 by default): 0..cycle-1 form an 'a'-cycle (accepting iff
    # i % 10 == 0; ``cycle`` must be a multiple of 10 so the cycle is consistent mod 10); every
    # other code from cycle state i goes to dead copy cycle + i % 10; the 10 dead copies cycle
    # among themselves on every code. Minimal: 10 cycle classes (i mod 10) + 1 dead state = 11.
    assert cycle % 10 == 0

    def delta(s: int, code: int) -> int:
        if s >= cycle:
            return cycle + (s - cycle + 1) % 10
        if code == A:
            return (s + 1) % cycle
        return cycle + s % 10

    acc = {s for s in range(cycle) if s % 10 == 0}
    return _hand_dfa(cycle + 10, acc, [_rest(A), frozenset({A})], delta)


#: AUDIT-9: wall-clock limits below are load-tolerant guards against a gross (accidentally
#: quadratic-or-worse) regression, not performance claims. The minimizer's own 2 s budget
#: deadline is neutralised with a constant clock so a loaded machine cannot turn a slow-but-
#: correct run into BudgetExceeded; correctness (state counts, equivalence) is asserted exactly.
#: Measured on the dev machine (Windows 11, Python 3.15.2, idle): 2000-state hand DFA ~0.05 s,
#: random 2000-state DFA ~0.05 s, 2000 x 128-class random table ~0.5 s per run. Limit 10 s,
#: best of 3 (>= 20x measured).
LOAD_TOLERANT_LIMIT_SECONDS = 10.0


def _perf_budget() -> Budget:
    return Budget(clock=lambda: 0.0)


def _best_of(runs: int, fn: Callable[[], Any]) -> tuple[Any, float]:
    best = float("inf")
    result = None
    for _ in range(runs):
        t0 = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - t0)
    return result, best


def test_2000_state_dfa_minimizes_within_load_tolerant_limit() -> None:
    # Name matches the guard: a 10 s gross-regression bound, not a one-second claim.
    dfa = _big_hand_dfa()
    res, best = _best_of(3, lambda: minimize(dfa, _perf_budget()))
    assert (res.before, res.after) == (2000, 11)
    assert res.minimized.sink is not None
    assert best < LOAD_TOLERANT_LIMIT_SECONDS, best
    rng = random.Random(2000)  # noqa: S311 - deterministic test data, not crypto
    rnd = _random_dfa(rng, 2000)
    rres, rbest = _best_of(3, lambda: minimize(rnd, _perf_budget()))
    assert rbest < LOAD_TOLERANT_LIMIT_SECONDS, rbest
    assert _equivalent(rnd, rres.minimized) is None


def test_minimize_time_scales_subquadratically_from_n_to_4n() -> None:
    """Scaling guard (AUDIT-9 follow-up): 4x the states must cost far less than 16x the time.

    A quadratic minimizer would take about 16x as long at 4n; the bound 12 leaves room for timer
    noise and load while still failing a quadratic regression. Best of 3 per size, constant
    clock so the budget deadline cannot interfere. Correctness is asserted at both sizes.
    Measured idle: about 1.8 ms at 2000 states, 6 ms at 8000 (ratio about 3.5).
    """
    small, big = _big_hand_dfa(1990), _big_hand_dfa(7990)
    res_small, t_small = _best_of(5, lambda: minimize(small, _perf_budget()))
    res_big, t_big = _best_of(5, lambda: minimize(big, _perf_budget()))
    assert (res_small.before, res_small.after) == (2000, 11)
    assert (res_big.before, res_big.after) == (8000, 11)
    ratio = t_big / max(t_small, 1e-4)
    assert ratio < 12.0, f"4x states took {ratio:.1f}x as long ({t_small:.4f}s -> {t_big:.4f}s)"


def test_2000_state_128_class_dfa_minimizes_within_load_tolerant_limit() -> None:
    # Worst-ish case for the class count: 2000 states x 128 singleton classes, random table.
    rng = random.Random(5)  # noqa: S311 - deterministic test data, not crypto
    n = 2000
    tab = [[rng.randrange(n) for _ in range(128)] for _ in range(n)]
    acc = {s for s in range(n) if rng.random() < 0.5}
    dfa = _hand_dfa(n, acc, [frozenset({c}) for c in range(128)], lambda s, c: tab[s][c])
    res, best = _best_of(3, lambda: minimize(dfa, _perf_budget()))
    assert best < LOAD_TOLERANT_LIMIT_SECONDS, best  # AUDIT-9: see note above
    assert _equivalent(dfa, res.minimized) is None
    assert _moore_classes(res.minimized) == res.after


def test_2000_state_cycle_all_distinct() -> None:
    # 'a'-cycle of 2000 states with one accepting state: residuals differ by the number of
    # a's still needed (0..1999), other codes self-loop (so no dead state): 2000 after.
    n = 2000
    dfa = _hand_dfa(
        n, {n - 1}, [_rest(A), frozenset({A})], lambda s, c: (s + 1) % n if c == A else s
    )
    res = minimize(dfa, _budget())
    assert (res.before, res.after) == (2000, 2000)
    assert res.minimized.sink is None


def test_big_hand_dfa_minimal_structure() -> None:
    dfa = _big_hand_dfa()
    res = minimize(dfa, _budget())
    _check_minimal(res, dfa)


# ------------------------------------------------------------------- TRACE-01


@pytest.mark.parametrize("pattern", ["", "a", "a*", r"[^\x00-\x7F]", ".*", "(a|b)*abb"])
def test_trace_empty_input(pattern: str) -> None:
    dfa = _dfa(pattern)
    m = minimize(dfa, _budget()).minimized
    for auto in (dfa, m):
        t = trace(auto, "")
        assert isinstance(t, Trace)
        assert t.states == (auto.start,) == (0,)
        assert t.accepted is (auto.start in auto.accepting)
    assert trace(dfa, "").accepted == (pattern in ("", "a*", ".*"))


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_trace_prefix_sequence_and_agreement(pattern: str, alphabet: str) -> None:
    dfa = _dfa(pattern)
    res = minimize(dfa, _budget())
    m = res.minimized
    block_of = {s: i for i, b in enumerate(res.blocks) for s in b}
    for s in _inputs_for(alphabet):
        td, tm = trace(dfa, s), trace(m, s)
        for auto, t in ((dfa, td), (m, tm)):
            assert len(t.states) == len(s) + 1
            assert t.states[0] == 0
            for i, ch in enumerate(s):
                assert t.states[i + 1] == auto.step(t.states[i], ord(ch))
            assert t.accepted is (t.states[-1] in auto.accepting)
            if auto.sink is not None and auto.sink in t.states:
                first = t.states.index(auto.sink)
                assert set(t.states[first:]) == {auto.sink}
        assert td.accepted == tm.accepted == accepts(dfa, s)
        # every prefix: DFA state belongs to the block of the minimized state
        assert [block_of[x] for x in td.states] == list(tm.states)
        assert trace_pair(dfa, m, s) == (td, tm)


def test_trace_accepts_all_128_ascii_codes() -> None:
    text = "".join(chr(c) for c in range(128))
    for pattern in ("(.|\\n)*", r"[\x00-\x7F]*"):
        dfa = _dfa(pattern)
        t = trace(dfa, text)
        assert t.accepted is True
        assert len(t.states) == 129
    dot = _dfa(".")
    for c in range(128):
        assert trace(dot, chr(c)).accepted is (c != 10)


def test_trace_length_cap() -> None:
    dfa = _dfa("a*")
    ok = trace(dfa, "a" * MAX_TRACE_LENGTH)
    assert MAX_TRACE_LENGTH == 4096
    assert len(ok.states) == 4097
    assert ok.accepted
    for n in (4097, 5000, 100000):
        with pytest.raises(TraceInputError) as info:
            trace(dfa, "a" * n)
        err = info.value
        assert err.code == "trace_input_too_long"
        assert (err.start, err.end) == err.span == (4096, 4097)
        assert err.message.isascii()
        assert isinstance(err, ValueError)
    # length checked before non-ASCII content
    with pytest.raises(TraceInputError) as info:
        trace(dfa, "\u00e9" * 4097)
    assert info.value.code == "trace_input_too_long"
    assert check_trace_input("a" * 4096) == "a" * 4096


@pytest.mark.parametrize(
    ("text", "index", "code"),
    [
        ("\u00e9", 0, 0xE9),
        ("ab\u0080c", 2, 0x80),
        ("a\U0001f600b\u00e9", 1, 0x1F600),  # astral: one code point, exact span
        ("xy\ud800", 2, 0xD800),  # lone surrogate
        ("\x7f\udfff", 1, 0xDFFF),
        ("a" * 4095 + "\u20ac", 4095, 0x20AC),
    ],
)
def test_trace_first_non_ascii_span(text: str, index: int, code: int) -> None:
    dfa = _dfa(".*")
    for call in (
        lambda: trace(dfa, text),
        lambda: check_trace_input(text),
        lambda: trace_pair(dfa, dfa, text),
    ):
        with pytest.raises(TraceInputError) as info:
            call()
        err = info.value
        assert err.code == "non_ascii_input"
        assert err.span == (index, index + 1)
        assert err.message.isascii()
        assert str(err).isascii()
        assert chr(code) not in err.message
        assert f"{code:04X}" in err.message


class _Str(str):
    __slots__ = ()


@pytest.mark.parametrize("bad", [b"a", None, 1, ["a"], bytearray(b"a"), _Str("a"), _Str("")])
def test_trace_rejects_non_str(bad: object) -> None:
    dfa = _dfa("a")
    with pytest.raises(TypeError):
        trace(dfa, cast(Any, bad))
    with pytest.raises(TypeError):
        check_trace_input(bad)
    with pytest.raises(TypeError):
        trace_pair(dfa, dfa, cast(Any, bad))


def test_trace_max_length_rules() -> None:
    dfa = _dfa("a*")
    assert trace(dfa, "aaa", max_length=3).accepted
    with pytest.raises(TraceInputError) as info:
        trace(dfa, "aaaa", max_length=3)
    assert info.value.span == (3, 4)
    assert trace(dfa, "", max_length=0).states == (0,)
    with pytest.raises(TraceInputError) as info:
        trace(dfa, "a", max_length=0)
    assert info.value.span == (0, 1)
    with pytest.raises(TraceInputError) as info:
        trace_pair(dfa, dfa, "aa", max_length=1)
    assert info.value.span == (1, 2)
    assert len(trace(dfa, "a" * 4096, max_length=4096).states) == 4097
    for bad in (4097, 10**6, -1):
        with pytest.raises(ValueError, match="max_length") as vinfo:
            trace(dfa, "a", max_length=bad)
        assert not isinstance(vinfo.value, TraceInputError)
        with pytest.raises(ValueError, match="max_length"):
            check_trace_input("a", max_length=bad)
    for wrong in (True, False, 3.0, "3", None):
        with pytest.raises(TypeError):
            trace(dfa, "a", max_length=cast(Any, wrong))
        with pytest.raises(TypeError):
            trace_pair(dfa, dfa, "a", max_length=cast(Any, wrong))


def test_trace_check_order() -> None:
    dfa = _dfa("a")
    nfa = compile_pattern("a", _budget()).nfa
    # automaton first
    for bad_auto in (nfa, None, "a"):
        with pytest.raises(TypeError):
            trace(cast(Any, bad_auto), "a" * 5000, max_length=-1)
        with pytest.raises(TypeError):
            trace_pair(dfa, cast(Any, bad_auto), "a")
        with pytest.raises(TypeError):
            trace_pair(cast(Any, bad_auto), dfa, "a")
    # then max_length, before text type
    with pytest.raises(ValueError, match="max_length"):
        trace(dfa, cast(Any, 123), max_length=-1)
    with pytest.raises(TypeError):
        trace(dfa, cast(Any, 123), max_length=cast(Any, True))
    # then text type, before length
    with pytest.raises(TypeError):
        trace(dfa, cast(Any, b"a" * 5000))


def test_trace_pair_validates_once_and_returns_both(monkeypatch: pytest.MonkeyPatch) -> None:
    # the package re-exports the function under the submodule name, so use sys.modules
    trace_mod = sys.modules["regex_change.automata.trace"]

    calls: list[str] = []
    real: Callable[..., str] = check_trace_input
    original: object = trace_mod.check_trace_input
    assert original is check_trace_input

    def counting(text: object, *, max_length: int = MAX_TRACE_LENGTH) -> str:
        calls.append("x")
        return real(text, max_length=max_length)

    monkeypatch.setattr(trace_mod, "check_trace_input", counting)
    old, new = _dfa("a*b"), minimize(_dfa("a+b"), _budget()).minimized
    pair = trace_pair(old, new, "aab")
    assert len(calls) == 1
    assert isinstance(pair, tuple)
    assert len(pair) == 2
    assert pair[0] == trace(old, "aab")
    assert pair[1] == trace(new, "aab")
    assert pair[0].accepted
    assert pair[1].accepted
    assert trace_pair(old, new, "b")[0].accepted is True
    assert trace_pair(old, new, "b")[1].accepted is False


def test_trace_sink_absorbing_on_dead_prefix() -> None:
    m = _min("ab").minimized
    t = trace(m, "xabab")
    assert m.sink is not None
    assert t.states[1:] == (m.sink,) * 5
    assert t.accepted is False
    dfa = _dfa("ab")
    td = trace(dfa, "xabab")
    assert dfa.sink is not None
    assert td.states[1:] == (dfa.sink,) * 5


def test_trace_result_immutable() -> None:
    t = trace(_dfa("a"), "a")
    with pytest.raises(AttributeError):
        t.accepted = False  # type: ignore[misc]
