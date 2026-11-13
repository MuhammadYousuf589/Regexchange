"""Oracle cross-checks: DFA vs NFA simulation vs Python ``re`` (tests only, D-003).

Python ``re`` is used here only as an independent bounded oracle; production code never
imports it. Every string over the test alphabet up to length 5 is compared.
"""

from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pytest
from hypothesis import given, reject, settings
from hypothesis import strategies as st

from regex_change.analysis.budget import Budget, BudgetExceeded
from regex_change.automata import accepts, compile_pattern, nfa_accepts
from regex_change.language import PatternError

ROOT = Path(__file__).resolve().parents[2]
MAX_LEN = 5


def words(alphabet: str, max_len: int = MAX_LEN) -> list[str]:
    return ["".join(p) for n in range(max_len + 1) for p in itertools.product(alphabet, repeat=n)]


ABC_WORDS = words("abc")
MIXED_WORDS = words("a1 \nZ_", 3)

CORPUS = [
    "",
    "()",
    "a",
    "ab",
    "a|b",
    "a|",
    "|",
    "(|a)b",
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
    "a{2}",
    "a{1,3}",
    "a{2,}",
    "(ab){0,2}c?",
    "((a|b){2}){1,2}",
    "(a?){3}a{3}",
    ".",
    ".*",
    ".+c",
    "\\d*",
    "\\w+",
    "\\s?\\S",
    "[\\d\\s]+",
    "[^\\w]",
    "\\D\\W?",
    "[a-c]{2,3}",
    "[^\\x00-\\x7f]",
    "[\\x00-\\x7f]*",
    "\\.\\*\\-",
]


def check(pattern: str, strings: list[str]) -> None:
    compiled = compile_pattern(pattern, Budget())
    oracle = re.compile(pattern, re.ASCII)
    for text in strings:
        expected = oracle.fullmatch(text) is not None
        assert accepts(compiled.dfa, text) is expected, (pattern, text)
        assert nfa_accepts(compiled.nfa, text) is expected, (pattern, text)


@pytest.mark.parametrize("pattern", CORPUS)
def test_corpus_matches_re_oracle(pattern: str) -> None:
    check(pattern, ABC_WORDS + MIXED_WORDS)


def _patterns() -> st.SearchStrategy[str]:
    atoms = st.sampled_from(["a", "b", "()", "[ab]", "."])
    quantifiers = st.sampled_from(["", "", "*", "+", "?", "{2}", "{0,2}", "{1,}"])

    def extend(inner: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
        group = inner.map(lambda s: f"({s})")
        repetition = st.tuples(st.one_of(atoms, group), quantifiers).map("".join)
        concat = st.lists(repetition, min_size=1, max_size=3).map("".join)
        return st.lists(concat, min_size=1, max_size=3).map("|".join)

    return st.recursive(atoms, extend, max_leaves=6)


@settings(max_examples=250, deadline=None)
@given(_patterns())
def test_generated_patterns_match_re_oracle(pattern: str) -> None:
    try:
        compile_pattern(pattern, Budget())
    except BudgetExceeded:
        reject()  # over-budget patterns are honest INCONCLUSIVE input, tested elsewhere
    check(pattern, ABC_WORDS)


def _fixture() -> dict[str, list[object]]:
    data = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


FIXTURE = _fixture()


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: f"{c['old']!r}->{c['new']!r}")
def test_acceptance_case_languages(case: dict[str, object]) -> None:
    old, new = str(case["old"]), str(case["new"])
    old_dfa = compile_pattern(old, Budget(), "old").dfa
    new_dfa = compile_pattern(new, Budget(), "new").dfa
    alphabet = "".join(sorted(set(old + new) - set("()[]|*+?{},0123456789"))) + "z"
    differing = [w for w in words(alphabet, 4) if accepts(old_dfa, w) != accepts(new_dfa, w)]
    added, removed = case["added"], case["removed"]
    if case["relation"] == "equivalent":
        assert differing == []
    if isinstance(added, str):
        assert accepts(new_dfa, added)
        assert not accepts(old_dfa, added)
    else:
        assert all(accepts(old_dfa, w) for w in differing if accepts(new_dfa, w))
    if isinstance(removed, str):
        assert accepts(old_dfa, removed)
        assert not accepts(new_dfa, removed)
    else:
        assert all(accepts(new_dfa, w) for w in differing if accepts(old_dfa, w))


@pytest.mark.parametrize("pattern", FIXTURE["invalid"])
def test_acceptance_invalid_patterns_never_compile(pattern: str) -> None:
    with pytest.raises(PatternError):
        compile_pattern(pattern, Budget())
