"""Independent QA acceptance tests for T03 (FR-003 AUTO-01, FR-004 AUTO-02, FR-013 core
LIMIT-01, NFR-002, NFR-003).

Derived from docs/LANGUAGE_SPEC.md (Analysis semantics, Hard initial budgets),
docs/DECISIONS.md (D-007, D-009, D-020, D-023, D-027..D-034), docs/TESTING_STRATEGY.md,
docs/acceptance-cases.json and the public docstrings of regex_change.automata and
regex_change.analysis.budget. Written without reading the developer's T03 unit tests.

Oracles:
- Python ``re.fullmatch(p, s, re.ASCII)`` run ONLY as a bounded test oracle inside a
  time-limited subprocess (list argv, data passed as JSON on stdin, never interpolated into
  a command line), on fixed or seeded tiny patterns and enumerated short inputs.
- An independent subset-construction check (epsilon closure + move over the public NFA
  tables) and an independent per-code ascending BFS over ``DFA.step``.
Finite enumeration checks the implementation; it is not a universal equivalence proof.
Sample patterns are data; nothing here is evaluated or passed to a shell.
"""

from __future__ import annotations

import functools
import itertools
import json
import math
import os
import random
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, cast

import pytest

from regex_change.analysis.budget import (
    DEADLINE_SECONDS,
    DFA_STATE_LIMIT,
    NFA_STATE_LIMIT,
    PRODUCT_PAIR_LIMIT,
    Budget,
    BudgetExceeded,
)
from regex_change.automata import (
    DFA,
    NFA,
    accepts,
    build_dfa,
    build_nfa,
    compile_pattern,
    epsilon_closure,
    joint_classes,
    nfa_accepts,
    symbol_classes,
)
from regex_change.language import PatternError, parse

ROOT = Path(__file__).resolve().parents[2]
EXTRAS = "\n\x00\x7f"  # LF, NUL, DEL
ORACLE_TIMEOUT = 120

# --------------------------------------------------------------------------- oracle

# Fixed oracle program. Patterns and inputs arrive as JSON on stdin (data only).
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
    alpha = "".join(sorted(set(alphabet)))
    base_len = 5 if len(alpha) <= 3 else 4
    found = set(_strings(alpha, base_len))
    found.update(_strings(alpha + EXTRAS, 2))
    for s in _strings(alpha, 2):
        for e in EXTRAS:
            found.add(s + e)
            found.add(e + s)
            found.add(s[:1] + e + s[1:])
    return sorted(found)


# --------------------------------------------------------------------------- corpus

# (pattern, alphabet of interesting input characters). LF, NUL and DEL are always added.
CORPUS: list[tuple[str, str]] = [
    # epsilon forms
    ("", "ab"),
    ("()", "ab"),
    ("(|a)", "ab"),
    ("a|", "ab"),
    ("|", "a"),
    ("(())", "a"),
    ("(a|)(|b)", "ab"),
    # empty character class (D-020)
    (r"[^\x00-\x7F]", "ab"),
    (r"a[^\x00-\x7F]*b", "ab"),
    (r"[^\x00-\x7F]*", "ab"),
    (r"a|[^\x00-\x7F]", "ab"),
    (r"a[^\x00-\x7F]", "ab"),
    # bounded / unbounded repeats
    ("a{0}", "ab"),
    ("(ab){0}c", "abc"),
    ("a{2}", "ab"),
    ("a{2,3}", "ab"),
    ("a{2,}", "ab"),
    ("a{0,}", "ab"),
    ("a{1,}", "ab"),
    ("a{0,1}", "ab"),
    ("a{1}", "ab"),
    ("a{007}", "a"),
    ("(a|b){1,3}", "ab"),
    ("(ab|a){2,}", "ab"),
    # nested repeats
    ("((a|b)*c)+", "abc"),
    ("((a*)*)*", "ab"),
    ("(a?){3}", "ab"),
    ("(a*b*)*", "ab"),
    ("(a+|b){2}", "ab"),
    ("((a{1,2}){2}){0,2}", "a"),
    ("((a|b)?){2,3}c", "abc"),
    ("(()*)*", "a"),
    # overlapping classes, dot
    ("[a-c]|[b-d]|.", "ade"),
    ("[a-c][b-d]", "abde"),
    ("[a-c]*[b-d]", "abd"),
    (".", "a"),
    (".*", "a"),
    ("a.b", "ab"),
    (".+a", "ab"),
    # escapes, LF
    (r"\n", "a"),
    (r"[\n]", "a"),
    (r"[^\n]", "a"),
    (r"\n*", "a"),
    (r"\.", "a."),
    (r"\*", "a*"),
    ("\\\\", "a\\"),
    (r"\-", "a-"),
    (r"[\-a]", "a-b"),
    (r"\x41", "aA"),
    (r"\x0a", "a"),
    (r"\x7f", "a"),
    (r"\t", "a\t"),
    (r"[\x00-\x09]", "a\t"),
    (r"[\]\[]", "a[]"),
    (r"\d+", "a5"),
    (r"\w\W", "a_ !"),
    (r"\s", "a \t\r\x0b\x0c"),
    (r"\S*", "a "),
    (r"\D", "a5"),
    (r"[\d\s]", "a5 "),
    (r"[^\w]", "a_ "),
    # classes and literal metacharacters
    ("[^ab]", "abc"),
    ("[^a-c]*", "ad"),
    ("a b", "ab "),
    ("[.*+?]", "a.*"),
    ("[|]", "a|"),
    ("[(){}]", "(a{"),
    ("[$^]", "a$^"),
    # classic shapes
    ("(a|ab)(c|bcd)(d*)", "abcd"),
    ("a|b|c", "abcd"),
    ("[ab]*a[ab]{2}", "ab"),
    ("(a|b)*abb", "ab"),
]
CORPUS_IDS = [f"c{i:02d}" for i in range(len(CORPUS))]


@pytest.fixture(scope="module")
def corpus_oracle() -> dict[str, tuple[list[str], list[bool]]]:
    items = [(p, _inputs_for(alpha)) for p, alpha in CORPUS]
    results = _run_oracle(items)
    table: dict[str, tuple[list[str], list[bool]]] = {}
    for (p, inputs), res in zip(items, results, strict=True):
        assert res is not None, f"oracle rejected corpus pattern {p!r}"
        table[p] = (inputs, res)
    return table


def _compile(pattern: str, budget: Budget | None = None) -> tuple[NFA, DFA]:
    compiled = compile_pattern(pattern, budget if budget is not None else Budget())
    return compiled.nfa, compiled.dfa


# --------------------------------------------------------------- AUTO-01/02 language


def test_oracle_subprocess_sanity() -> None:
    res = _run_oracle([("a|b", ["", "a", "b", "ab"]), ("(", ["x"])])
    assert res == [[False, True, True, False], None]


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_dfa_and_nfa_match_re_oracle(
    pattern: str, alphabet: str, corpus_oracle: dict[str, tuple[list[str], list[bool]]]
) -> None:
    inputs, expected = corpus_oracle[pattern]
    nfa, dfa = _compile(pattern)
    bad: list[tuple[str, bool, bool, bool]] = []
    for s, want in zip(inputs, expected, strict=True):
        d = accepts(dfa, s)
        n = nfa_accepts(nfa, s)
        if d != want or n != want:
            bad.append((s, want, d, n))
    assert not bad, f"{pattern!r}: (input, oracle, dfa, nfa) mismatches {bad[:10]}"


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_empty_string_matches_start_closure(pattern: str, alphabet: str) -> None:
    nfa, dfa = _compile(pattern)
    closure = epsilon_closure(nfa, [nfa.start])
    assert (nfa.accept in closure) == accepts(dfa, "") == nfa_accepts(nfa, "")
    assert nfa.start in closure


def test_empty_class_adds_no_edge_and_matches_nothing() -> None:
    nfa, dfa = _compile(r"[^\x00-\x7F]")
    assert all(not edges for edges in nfa.labeled)
    assert not dfa.accepting
    for c in range(128):
        assert not accepts(dfa, chr(c))
        assert not nfa_accepts(nfa, chr(c))
    assert not accepts(dfa, "")


def test_dot_excludes_only_lf() -> None:
    nfa, dfa = _compile(".")
    for c in range(128):
        assert accepts(dfa, chr(c)) == (c != 10)
        assert nfa_accepts(nfa, chr(c)) == (c != 10)


def test_accepts_rejects_non_ascii_and_non_str() -> None:
    _, dfa = _compile(".*")
    with pytest.raises(ValueError, match="."):
        accepts(dfa, chr(0xE9))
    with pytest.raises(ValueError, match="."):
        accepts(dfa, cast(Any, b"a"))


def test_epsilon_closure_rejects_bad_state() -> None:
    nfa, _ = _compile("a")
    with pytest.raises(ValueError, match="."):
        epsilon_closure(nfa, [nfa.num_states])
    with pytest.raises(ValueError, match="."):
        epsilon_closure(nfa, [cast(Any, True)])


# ------------------------------------------------------------ DFA structural invariants


def _move(nfa: NFA, states: Iterable[int], code: int) -> set[int]:
    out: set[int] = set()
    for q in states:
        for codes, target in nfa.labeled[q]:
            if code in codes:
                out.add(target)
    return out


def _canonical_bfs(dfa: DFA) -> dict[int, int]:
    order = {dfa.start: 0}
    queue = [dfa.start]
    for state in queue:
        for code in range(128):
            target = dfa.step(state, code)
            if target not in order:
                order[target] = len(order)
                queue.append(target)
    return order


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_dfa_structure(pattern: str, alphabet: str) -> None:
    nfa, dfa = _compile(pattern)
    n = dfa.num_states
    assert dfa.start == 0
    assert dfa.dfa_states == n
    full = dfa.transitions
    assert len(full) == n
    for s in range(n):
        row = dfa.row(s)
        assert len(row) == 128
        assert full[s] == row
        for c in range(128):
            t = dfa.step(s, c)
            assert 0 <= t < n
            assert row[c] == t
    # sink: rejecting, absorbing, the empty subset; None iff no empty subset exists
    empties = [s for s in range(n) if not dfa.subsets[s]]
    if dfa.sink is None:
        assert empties == []
    else:
        assert empties == [dfa.sink]
        assert dfa.sink not in dfa.accepting
        assert all(dfa.step(dfa.sink, c) == dfa.sink for c in range(128))
    # reachability and canonical ids = per-code ascending BFS discovery order
    order = _canonical_bfs(dfa)
    assert len(order) == n, "unreachable DFA states"
    assert all(order[s] == s for s in range(n)), "ids differ from ascending BFS order"
    # independent subset construction check
    assert dfa.subsets[0] == epsilon_closure(nfa, [nfa.start])
    for s in range(n):
        assert (s in dfa.accepting) == (nfa.accept in dfa.subsets[s])
        for c in range(128):
            expected = epsilon_closure(nfa, _move(nfa, dfa.subsets[s], c))
            assert dfa.subsets[dfa.step(s, c)] == expected
    # subsets are distinct (one DFA state per reachable subset)
    assert len(set(dfa.subsets)) == n


@pytest.mark.parametrize(("pattern", "alphabet"), CORPUS, ids=CORPUS_IDS)
def test_symbol_classes_coarsest_partition(pattern: str, alphabet: str) -> None:
    nfa, dfa = _compile(pattern)
    classes = symbol_classes(nfa)
    assert dfa.classes == classes
    union: set[int] = set()
    mins = [min(c) for c in classes]
    assert mins == sorted(mins)
    assert len(set(mins)) == len(mins)
    for cls in classes:
        assert not union & cls
        union |= cls
    assert union == set(range(128))
    labels = {codes for edges in nfa.labeled for codes, _ in edges}
    signatures = set()
    for cls in classes:
        sig = tuple(sorted(id(lbl) for lbl in labels if cls <= lbl))
        for lbl in labels:  # no label splits a class
            assert cls <= lbl or not (cls & lbl)
        signatures.add(sig)
    assert len(signatures) == len(classes), "partition is not the coarsest"


def test_joint_classes_refine_both() -> None:
    _, d1 = _compile("[a-c]x")
    _, d2 = _compile(r"[b-d]|\d")
    joint = joint_classes(d1, d2)
    mins = [min(c) for c in joint]
    assert mins == sorted(mins)
    assert set().union(*joint) == set(range(128))
    assert sum(len(c) for c in joint) == 128
    for cls in joint:
        assert len({d1.class_of[c] for c in cls}) == 1
        assert len({d2.class_of[c] for c in cls}) == 1


def test_canonical_determinism_in_process() -> None:
    for pattern, _ in CORPUS:
        _, a = _compile(pattern)
        _, b = _compile(pattern)
        assert a == b
        c = build_dfa(build_nfa(parse(pattern), Budget()), Budget())
        assert c == a


_DUMP_SCRIPT = """
import json, sys
from regex_change.analysis.budget import Budget
from regex_change.automata import compile_pattern
out = []
for p in json.load(sys.stdin):
    d = compile_pattern(p, Budget()).dfa
    out.append([d.num_states, sorted(d.accepting), d.sink, [list(r) for r in d.transitions]])
json.dump(out, sys.stdout)
"""


def _dump(dfa: DFA) -> list[Any]:
    return [dfa.num_states, sorted(dfa.accepting), dfa.sink, [list(r) for r in dfa.transitions]]


@pytest.mark.parametrize("seed", ["0", "4242"])
def test_canonical_determinism_across_hash_seeds(seed: str) -> None:
    patterns = [p for p, _ in CORPUS]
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
    remote = json.loads(proc.stdout)
    local = [_dump(_compile(p)[1]) for p in patterns]
    assert remote == local


def test_equal_asts_give_identical_tables() -> None:
    # Same structure written with different but equivalent spelling of literal codes.
    pairs = [("a", r"\x61"), ("[ab]", "[ba]"), ("[a-c]", "[abc]"), (r"\d", "[0-9]")]
    for left, right in pairs:
        dl, dr = _compile(left)[1], _compile(right)[1]
        assert (dl.num_states, dl.accepting, dl.sink, dl.transitions) == (
            dr.num_states,
            dr.accepting,
            dr.sink,
            dr.transitions,
        ), (left, right)


# ------------------------------------------------------------------------ metamorphic

META_BASES = [
    "a",
    "ab",
    "a|b",
    "a*",
    "(a|b)c",
    "[ab]",
    ".",
    "",
    "a?b",
    "(ab)*",
    r"[^\x00-\x7F]",
    "a{2}",
    r"\d",
    "a|",
]
META_INPUTS = sorted(set(_strings("abc1", 4)) | set(_strings("ab\n", 3)))


def _meta_pairs(r: str) -> list[tuple[str, str]]:
    g = f"({r})"
    return [
        (f"{g}|{g}", r),
        (g, r),
        (f"{g}{{2}}", g + g),
        (f"{g}{{0,}}", g + "*"),
        (f"{g}{{1,}}", g + "+"),
        (f"{g}{{0,1}}", g + "?"),
        (f"{g}{{0}}", ""),
        (f"{g}{{1}}", r),
        (f"{g}{{2,3}}", f"{g}{g}{g}?"),
        (f"{g}{{2,}}", f"{g}{g}{g}*"),
    ]


@pytest.mark.parametrize("base", META_BASES)
def test_metamorphic_identities(base: str) -> None:
    for left, right in _meta_pairs(base):
        nl, dl = _compile(left)
        nr, dr = _compile(right)
        diff = [s for s in META_INPUTS if accepts(dl, s) != accepts(dr, s)]
        assert not diff, f"{left!r} vs {right!r} differ on {diff[:5]}"
        ndiff = [s for s in META_INPUTS[:200] if nfa_accepts(nl, s) != nfa_accepts(nr, s)]
        assert not ndiff, f"NFA {left!r} vs {right!r} differ on {ndiff[:5]}"


# ---------------------------------------------------------------- LIMIT-01 budgets

BOUNDARY_PATTERNS = [
    "a",
    "ab",
    "a|b",
    "a*",
    "(a|b)*abb",
    "a{3,5}",
    "[ab]*a[ab]{3}",
    "((a|b)?){2,3}c",
    r"[^\x00-\x7F]",
    "",
]


@pytest.mark.parametrize("pattern", BOUNDARY_PATTERNS)
@pytest.mark.parametrize("side", ["old", "new", None])
def test_nfa_limit_exact_boundary(pattern: str, side: Any) -> None:
    k = _compile(pattern)[0].num_states
    ok = Budget(nfa_state_limit=k)
    nfa = compile_pattern(pattern, ok, side).nfa
    assert nfa.num_states == k
    assert ok.used("nfa_states", side) == k
    if k - 1 >= 1:
        tight = Budget(nfa_state_limit=k - 1)
        with pytest.raises(BudgetExceeded) as info:
            compile_pattern(pattern, tight, side)
        assert info.value.kind == "nfa_states"
        assert info.value.limit == k - 1
        assert info.value.side == side
        assert tight.used("nfa_states", side) <= k - 1


@pytest.mark.parametrize("pattern", BOUNDARY_PATTERNS)
@pytest.mark.parametrize("side", ["old", "new", None])
def test_dfa_limit_exact_boundary(pattern: str, side: Any) -> None:
    k = _compile(pattern)[1].num_states
    ok = Budget(dfa_state_limit=k)
    dfa = compile_pattern(pattern, ok, side).dfa
    assert dfa.num_states == k
    assert ok.used("dfa_states", side) == k
    if k - 1 >= 1:
        tight = Budget(dfa_state_limit=k - 1)
        with pytest.raises(BudgetExceeded) as info:
            compile_pattern(pattern, tight, side)
        assert info.value.kind == "dfa_states"
        assert info.value.limit == k - 1
        assert info.value.side == side
        assert tight.used("dfa_states", side) <= k - 1


def test_dfa_limit_counts_sink() -> None:
    # "a" needs start, accept and the materialized sink (D-009).
    _, dfa = _compile("a")
    assert dfa.sink is not None
    assert dfa.num_states == 3
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern("a", Budget(dfa_state_limit=2))
    assert info.value.kind == "dfa_states"


def test_default_nfa_limit_boundary() -> None:
    assert NFA_STATE_LIMIT == 5000
    found: str | None = None
    for r in range(0, 101):
        pattern = f"(a{{100}}){{24}}a{{{r}}}"
        try:
            count = build_nfa(parse(pattern), Budget()).num_states
        except BudgetExceeded:
            break
        if count == NFA_STATE_LIMIT:
            found = pattern
            break
    assert found is not None, "no pattern in the family reached exactly 5000 NFA states"
    # exactly N states is allowed with default budgets...
    b = Budget()
    nfa = build_nfa(parse(found), b, "old")
    assert nfa.num_states == 5000
    assert b.used("nfa_states", "old") == 5000
    # ...and one fewer allowed state trips (N+1 rule at the default scale)
    with pytest.raises(BudgetExceeded) as info:
        build_nfa(parse(found), Budget(nfa_state_limit=4999), "old")
    assert info.value.kind == "nfa_states"
    assert info.value.limit == 4999
    # one more literal exceeds the default limit
    b2 = Budget()
    with pytest.raises(BudgetExceeded) as info2:
        compile_pattern(found + "a", b2, "new")
    assert info2.value.kind == "nfa_states"
    assert info2.value.limit == 5000
    assert info2.value.side == "new"
    assert b2.used("nfa_states", "new") <= 5000


def test_default_dfa_limit_boundary() -> None:
    assert DFA_STATE_LIMIT == 2000
    found: str | None = None
    for r in range(0, 101):
        pattern = f"(a{{100}}){{19}}a{{{r}}}"
        try:
            count = compile_pattern(pattern, Budget()).dfa.num_states
        except BudgetExceeded:
            break
        if count == DFA_STATE_LIMIT:
            found = pattern
            break
    assert found is not None, "no pattern in the family reached exactly 2000 DFA states"
    b = Budget()
    assert compile_pattern(found, b, "old").dfa.num_states == 2000
    assert b.used("dfa_states", "old") == 2000
    b2 = Budget()
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern(found + "a", b2, "old")
    assert info.value.kind == "dfa_states"
    assert info.value.limit == 2000
    assert info.value.side == "old"
    assert b2.used("dfa_states", "old") <= 2000


def test_product_pair_admission_boundary() -> None:
    assert PRODUCT_PAIR_LIMIT == 100000
    b = Budget()
    b.admit("product_pairs", 100000)
    with pytest.raises(BudgetExceeded) as info:
        b.admit("product_pairs", 100001)
    assert info.value.kind == "product_pairs"
    assert info.value.limit == 100000
    assert info.value.side is None
    assert b.used("product_pairs") == 100000
    small = Budget(product_pair_limit=7)
    small.admit("product_pairs", 7, "new")
    with pytest.raises(BudgetExceeded):
        small.admit("product_pairs", 8, "new")
    with pytest.raises(ValueError, match="."):
        small.admit(cast(Any, "deadline"), 1)


@pytest.mark.parametrize(
    "pattern",
    [
        "((a{100}){100}){100}",  # ISS-005
        "((a{0,100}){0,100}){0,100}",
        "((a{1,}){100}){100}",
        "(((.{100}){100}){100}){100}",
        "((([a-z]{0,99}){99}){99}){99}",
        "(a{100}){100}",
    ],
)
def test_nested_repeat_bombs_stop_at_nfa_limit_within_one_second_guard(pattern: str) -> None:
    b = Budget()
    t0 = time.perf_counter()
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern(pattern, b, "new")
    elapsed = time.perf_counter() - t0
    assert info.value.kind == "nfa_states"
    assert info.value.limit == NFA_STATE_LIMIT
    assert info.value.side == "new"
    assert elapsed < 1.0, f"took {elapsed:.3f}s"
    assert b.used("nfa_states", "new") <= NFA_STATE_LIMIT


@pytest.mark.parametrize(
    "pattern",
    ["[ab]*a[ab]{11}", "(a|b)*a(a|b){12}", ".*a.{11}", "(.*){60}[ab]*a[ab]{10}"],
)
def test_dfa_blowup_stops_with_dfa_states(pattern: str) -> None:
    # AUDIT-9: constant clock so a loaded machine cannot trip the 2 s deadline before the DFA
    # state limit (which is what this test proves). Measured <= 0.12 s idle; the wall-clock
    # guard is 10 s, a gross-regression check only.
    b = Budget(clock=lambda: 0.0)
    t0 = time.perf_counter()
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern(pattern, b, "old")
    elapsed = time.perf_counter() - t0
    assert info.value.kind == "dfa_states"
    assert info.value.limit == DFA_STATE_LIMIT
    assert info.value.side == "old"
    assert elapsed < 10.0, f"took {elapsed:.3f}s"
    assert b.used("dfa_states", "old") <= DFA_STATE_LIMIT


class SeqClock:
    """Returns the given readings in order, then ``then`` forever; counts reads."""

    def __init__(self, readings: list[float], then: float) -> None:
        self.readings = list(readings)
        self.then = then
        self.reads = 0

    def __call__(self) -> float:
        self.reads += 1
        return self.readings.pop(0) if self.readings else self.then


def test_deadline_exactly_at_limit_is_allowed() -> None:
    clock = SeqClock([0.0], 2.0)
    b = Budget(clock=clock)
    compile_pattern("(a|b)*abb", b, "old")
    b.check_deadline()
    assert clock.reads >= 2


def test_deadline_just_over_limit_trips_in_compile() -> None:
    b = Budget(clock=SeqClock([0.0], 2.0000001))
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern("a", b, "old")
    assert info.value.kind == "deadline"
    assert info.value.limit == 2.0
    assert info.value.side == "old"


def test_deadline_checked_during_nfa_expansion() -> None:
    # Construction reads 0; every later reading is far past the deadline.
    b = Budget(clock=SeqClock([0.0], 100.0))
    with pytest.raises(BudgetExceeded) as info:
        build_nfa(parse("(a{100}){10}"), b, "new")
    assert info.value.kind == "deadline"
    assert info.value.side == "new"


def test_deadline_checked_during_dfa_expansion() -> None:
    nfa = build_nfa(parse("(a{100}){10}"), Budget())
    clock = SeqClock([0.0, 0.0], 100.0)  # construction + first check pass
    b = Budget(clock=clock)
    with pytest.raises(BudgetExceeded) as info:
        build_dfa(nfa, b, "old")
    assert info.value.kind == "deadline"
    assert clock.reads >= 3


def test_constant_fake_clock_never_trips() -> None:
    b = Budget(clock=lambda: 5.0)
    compile_pattern("(a{100}){10}", b)
    b.check_deadline()


@pytest.mark.parametrize("later", [-1.0, math.nan, math.inf, cast(float, "x")])
def test_bad_or_backwards_clock_fails_closed(later: float) -> None:
    b = Budget(clock=SeqClock([0.0], later))
    with pytest.raises(BudgetExceeded) as info:
        b.check_deadline("old")
    assert info.value.kind == "deadline"


@pytest.mark.parametrize("first", [math.nan, math.inf, cast(float, None), cast(float, True)])
def test_bad_initial_clock_reading_rejected(first: float) -> None:
    with pytest.raises(ValueError, match="."):
        Budget(clock=SeqClock([first], 0.0))


def test_lowered_deadline_boundary() -> None:
    Budget(deadline_seconds=0.5, clock=SeqClock([0.0], 0.5)).check_deadline()
    with pytest.raises(BudgetExceeded) as info:
        Budget(deadline_seconds=0.5, clock=SeqClock([0.0], 0.5001)).check_deadline()
    assert info.value.limit == 0.5


@pytest.mark.parametrize(
    "kwargs",
    [
        {"nfa_state_limit": NFA_STATE_LIMIT + 1},
        {"dfa_state_limit": DFA_STATE_LIMIT + 1},
        {"product_pair_limit": PRODUCT_PAIR_LIMIT + 1},
        {"deadline_seconds": DEADLINE_SECONDS + 1e-9},
        {"deadline_seconds": 10},
        {"nfa_state_limit": 0},
        {"dfa_state_limit": -5},
        {"nfa_state_limit": True},
        {"dfa_state_limit": 10.0},
        {"deadline_seconds": 0},
        {"deadline_seconds": math.nan},
        {"deadline_seconds": math.inf},
        {"deadline_seconds": True},
        {"clock": 3},
    ],
)
def test_limits_cannot_be_raised_or_invalid(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="."):
        Budget(**kwargs)


def test_defaults_and_limits_mapping() -> None:
    b = Budget()
    assert dict(b.limits) == {
        "nfa_states": 5000,
        "dfa_states": 2000,
        "product_pairs": 100000,
    }
    assert b.deadline_seconds == 2.0


def test_budget_cannot_be_mutated() -> None:
    b = Budget(nfa_state_limit=10)
    with pytest.raises(TypeError):
        cast(Any, b.limits)["nfa_states"] = 5000
    for name, value in [
        ("deadline_seconds", 99.0),
        ("limits", {"nfa_states": 10**9}),
        ("start", -1e9),
        ("_limits", {"nfa_states": 10**9}),
        ("_deadline", 99.0),
        ("_start", -1e9),
        ("_usage", {}),
        ("_clock", time.monotonic),
        ("brand_new", 1),
    ]:
        with pytest.raises(AttributeError):
            setattr(b, name, value)
    for name in ["_limits", "_deadline", "_ops"]:
        with pytest.raises(AttributeError):
            delattr(b, name)
    assert b.limits["nfa_states"] == 10
    assert b.deadline_seconds == 2.0
    with pytest.raises(BudgetExceeded):
        compile_pattern("a{10}", b)


def test_per_build_counters_not_cumulative() -> None:
    k = _compile("(a|b)*abb")[0].num_states
    b = Budget(nfa_state_limit=k)
    compile_pattern("(a|b)*abb", b, "old")
    compile_pattern("(a|b)*abb", b, "new")
    compile_pattern("(a|b)*abb", b, "old")
    assert b.used("nfa_states", "old") == k
    assert b.used("nfa_states", "new") == k


@pytest.mark.parametrize(
    ("pattern", "marker"),
    [
        ("((qz{100}){100}){100}", "qz"),
        ("[qz]*q[qz]{11}", "qz"),
        ("(<script>a{100}){60}", "script"),
    ],
)
def test_budget_messages_do_not_echo_pattern(pattern: str, marker: str) -> None:
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern(pattern, Budget(), "old")
    exc = info.value
    text = str(exc)
    assert text == exc.message
    assert marker not in text
    assert "{" not in text
    assert "[" not in text
    assert text.isascii()
    assert "old" in text
    assert str(exc.limit) in text


def _invalid_patterns() -> list[str]:
    data = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
    extra = ["a" * 257, "a{101}", "(" * 33 + "a" + ")" * 33, "a{3}{2}", "\\q", "a\x00"]
    return [*data["invalid"], *extra]


@pytest.mark.parametrize("pattern", _invalid_patterns())
def test_invalid_pattern_is_pattern_error_not_budget(pattern: str) -> None:
    b = Budget()
    with pytest.raises(PatternError):
        compile_pattern(pattern, b, "new")
    assert b.used("nfa_states", "new") == 0
    assert b.used("dfa_states", "new") == 0


def test_validation_limits_are_not_budgets() -> None:
    # D-007: max pattern length, depth and repeat bound are accepted at the boundary.
    compile_pattern("a" * 256, Budget())
    compile_pattern("(" * 32 + "a" + ")" * 32, Budget())
    compile_pattern("a{100}", Budget())


def test_deadline_checked_before_parsing() -> None:
    # D-033: an expired request reports the deadline even for an invalid pattern.
    b = Budget(clock=SeqClock([0.0], 50.0))
    with pytest.raises(BudgetExceeded) as info:
        compile_pattern("a{4,2}", b, "old")
    assert info.value.kind == "deadline"


def test_bad_side_rejected() -> None:
    with pytest.raises(ValueError, match="side"):
        compile_pattern("a", Budget(), cast(Any, "left"))


# ----------------------------------------------------------------- robustness fuzz

_FRAGMENTS = [
    "a", "b", "0", " ", ".", "|", "(", ")", "[", "]", "[^", "-", "{", "}", ",",
    "{2}", "{0,2}", "{1,}", "{0}", "*", "+", "?", "^", "$", "\\", "\\d", "\\w",
    "\\s", "\\W", "\\n", "\\x41", "\\x0a", "\\.", "\\-", "a-b", "(?:", "\\1",
    "{100}", "{101}", chr(0xE9), "\x00", "\t",
]  # fmt: skip


def _fuzz_patterns(count: int, seed: int) -> list[str]:
    rng = random.Random(seed)  # noqa: S311 - deterministic test data, not crypto
    return [
        "".join(rng.choice(_FRAGMENTS) for _ in range(rng.randint(0, 14))) for _ in range(count)
    ]


FUZZ_INPUTS = _strings("ab0 \n", 3)


def test_fuzz_compile_only_documented_exceptions() -> None:
    valid: list[tuple[str, NFA, DFA]] = []
    outcomes = {"ok": 0, "pattern": 0, "budget": 0}
    t0 = time.perf_counter()
    for pattern in _fuzz_patterns(2000, 20261114):
        try:
            nfa, dfa = _compile(pattern)
        except PatternError:
            outcomes["pattern"] += 1
            continue
        except BudgetExceeded:
            outcomes["budget"] += 1
            continue
        outcomes["ok"] += 1
        valid.append((pattern, nfa, dfa))
    assert time.perf_counter() - t0 < 120
    assert outcomes["ok"] > 50, outcomes
    assert outcomes["pattern"] > 50, outcomes
    # differential: DFA vs NFA vs re oracle on tiny inputs for compiled patterns
    results = _run_oracle([(p, FUZZ_INPUTS) for p, _, _ in valid])
    bad: list[tuple[str, str, bool | None, bool, bool]] = []
    for (pattern, nfa, dfa), res in zip(valid, results, strict=True):
        for i, s in enumerate(FUZZ_INPUTS):
            d = accepts(dfa, s)
            n = nfa_accepts(nfa, s)
            want = None if res is None else res[i]
            if d != n or (want is not None and want != d):
                bad.append((pattern, s, want, d, n))
    assert not bad, f"(pattern, input, oracle, dfa, nfa): {bad[:10]}"


def _shape(fn: Callable[[], object]) -> str:
    try:
        fn()
    except PatternError:
        return "pattern"
    except BudgetExceeded:
        return "budget"
    return "ok"


def test_fuzz_with_tight_budgets_only_documented_exceptions() -> None:
    for i, pattern in enumerate(_fuzz_patterns(500, 7)):
        b = Budget(nfa_state_limit=1 + i % 20, dfa_state_limit=1 + i % 7)
        outcome = _shape(functools.partial(compile_pattern, pattern, b, "old"))
        assert outcome in {"pattern", "budget", "ok"}


# ------------------------------------------------- grammar-generated differential

_ATOMS = ["a", "b", ".", "[ab]", "[^a]", "[a-b]", r"\n", r"[^\x00-\x7F]", r"\w", r"[\n-b]"]
_QUANTS = ["", "", "", "*", "+", "?", "{0}", "{2}", "{1,2}", "{0,1}", "{2,}", "{0,}"]


def _gen(rng: random.Random, depth: int) -> str:
    roll = rng.random()
    if depth <= 0 or roll < 0.35:
        return rng.choice(_ATOMS) + rng.choice(_QUANTS)
    if roll < 0.6:
        return "".join(_gen(rng, depth - 1) for _ in range(rng.randint(0, 3)))
    if roll < 0.8:
        return "|".join(_gen(rng, depth - 1) for _ in range(rng.randint(2, 3)))
    return "(" + _gen(rng, depth - 1) + ")" + rng.choice(_QUANTS)


GRAMMAR_INPUTS = _strings("ab\n", 4) + ["\x00", "\x7f", "a\x7fb", "_"]


def test_grammar_generated_differential() -> None:
    rng = random.Random(31337)  # noqa: S311 - deterministic test data, not crypto
    patterns = sorted({_gen(rng, 4) for _ in range(800)})
    compiled: list[tuple[str, NFA, DFA]] = []
    for pattern in patterns:
        nfa, dfa = _compile(pattern)  # all generated patterns are valid and small
        compiled.append((pattern, nfa, dfa))
    results = _run_oracle([(p, GRAMMAR_INPUTS) for p in patterns])
    bad: list[tuple[str, str, bool, bool, bool]] = []
    accepted = 0
    for (pattern, nfa, dfa), res in zip(compiled, results, strict=True):
        assert res is not None, pattern
        for s, want in zip(GRAMMAR_INPUTS, res, strict=True):
            d = accepts(dfa, s)
            n = nfa_accepts(nfa, s)
            accepted += want
            if d != want or n != want:
                bad.append((pattern, s, want, d, n))
    assert len(patterns) > 400
    assert accepted > 1000
    assert not bad, f"(pattern, input, oracle, dfa, nfa): {bad[:10]}"
