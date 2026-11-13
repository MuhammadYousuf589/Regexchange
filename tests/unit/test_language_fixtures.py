"""LANG-01/LANG-02: hand-checked fixtures, robustness properties and a ``re`` cross-check.

Python ``re`` is used here ONLY as an independent test oracle (CLAUDE.md); production
code never imports it. The oracle is limited to single-character class/escape patterns
matched against single characters, so no backtracking blow-up is possible.
"""

from __future__ import annotations

import json
import re
import warnings
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from regex_change.language import (
    Alternation,
    CharSet,
    Code,
    Concat,
    Diagnostic,
    Empty,
    Group,
    Node,
    PatternError,
    Repeat,
    parse,
)

FIXTURES = Path(__file__).resolve().parents[2] / "docs" / "acceptance-cases.json"
DATA = json.loads(FIXTURES.read_text(encoding="utf-8"))

EXPECTED_INVALID = {
    "(?=a)": Code.UNSUPPORTED_SYNTAX,
    "(a)\\1": Code.UNSUPPORTED_SYNTAX,
    "(?i)a": Code.UNSUPPORTED_SYNTAX,
    "^a$": Code.UNSUPPORTED_SYNTAX,
    "[z-a]": Code.INVALID_RANGE,
    "a{4,2}": Code.INVALID_BOUND,
    "a*?": Code.UNSUPPORTED_SYNTAX,
    "[]": Code.SYNTAX_ERROR,
    "\u00e9": Code.NON_ASCII,
}


def test_fixture_dialect() -> None:
    assert DATA["dialect"] == "ascii-fullmatch-v1"


def test_every_fixture_invalid_entry_has_an_expected_code() -> None:
    assert set(DATA["invalid"]) == set(EXPECTED_INVALID)


@pytest.mark.parametrize("pattern", DATA["invalid"])
def test_fixture_invalid_patterns_are_rejected(pattern: str) -> None:
    with pytest.raises(PatternError) as info:
        parse(pattern)
    assert info.value.diagnostics[0].code is EXPECTED_INVALID[pattern]


@pytest.mark.parametrize(
    "pattern", sorted({p for case in DATA["cases"] for p in (case["old"], case["new"])})
)
def test_fixture_old_and_new_patterns_parse(pattern: str) -> None:
    parse(pattern)


# -- robustness properties -----------------------------------------------------------

DIALECT_ALPHABET = list("ab()[]{}|*+?^$\\-.,0129x^dDwsnt ")


def walk(node: Node) -> list[Node]:
    out: list[Node] = []
    stack = [node]
    while stack:
        current = stack.pop()
        out.append(current)
        if isinstance(current, Concat | Alternation):
            stack.extend(current.children)
        elif isinstance(current, Repeat | Group):
            stack.append(current.child)
    return out


def check_tree(node: Node, length: int) -> None:
    for current in walk(node):
        assert 0 <= current.span.start <= current.span.end <= length
        if isinstance(current, Concat | Alternation):
            assert len(current.children) >= 2
            starts = [c.span.start for c in current.children]
            assert starts == sorted(starts)
            assert current.span.start == current.children[0].span.start
            assert current.span.end == current.children[-1].span.end
        elif isinstance(current, Repeat | Group):
            child = current.child.span
            assert current.span.start <= child.start <= child.end <= current.span.end
        elif isinstance(current, CharSet):
            assert all(0 <= c < 128 for c in current.codes)
        else:
            assert isinstance(current, Empty)
            assert current.span.start == current.span.end


def attempt(pattern: str) -> Node | tuple[Diagnostic, ...]:
    try:
        return parse(pattern)
    except PatternError as exc:
        return exc.diagnostics


def check_outcome(pattern: str) -> None:
    """Parsing either succeeds with a well-formed tree or fails with in-range diagnostics."""
    outcome = attempt(pattern)
    if isinstance(outcome, tuple):
        assert outcome
        for diag in outcome:
            assert 0 <= diag.start <= diag.end <= len(pattern)
            assert diag.code is not Code.INVALID_AST
    else:
        check_tree(outcome, len(pattern))


@settings(max_examples=600, deadline=None)
@given(st.lists(st.sampled_from(DIALECT_ALPHABET), max_size=40).map("".join))
def test_parse_only_raises_pattern_error_and_spans_are_in_range(pattern: str) -> None:
    check_outcome(pattern)


@settings(max_examples=500, deadline=None)
@given(st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=60))
def test_printable_ascii_only_raises_pattern_error(pattern: str) -> None:
    check_outcome(pattern)


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=300))
def test_arbitrary_text_only_raises_pattern_error(pattern: str) -> None:
    check_outcome(pattern)


@settings(max_examples=200, deadline=None)
@given(st.lists(st.sampled_from(["(", ")", "a", "|", "*"]), min_size=200, max_size=256))
def test_long_group_heavy_inputs_are_bounded(tokens: list[str]) -> None:
    check_outcome("".join(tokens))


# -- independent oracle: class and escape contents vs Python re ----------------------

CLASS_MEMBERS = st.sampled_from(
    ["a", "z", "0", "9", "_", " ", "&", ".", "^", "*", "$", "|", "(", ")", "{", "}", "?"]
    + ["\\d", "\\D", "\\w", "\\W", "\\s", "\\S", "\\n", "\\t", "\\r", "\\-", "\\]", "\\["]
    + ["\\\\", "\\x41", "\\x7f", "\\x00", "a-f", "0-5", "\\x00-\\x1F", "\\t-\\r", "!-/"]
)


def oracle_codes(pattern: str) -> frozenset[int]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # re warns about possible future set syntax
        compiled = re.compile(pattern, re.ASCII)
    return frozenset(c for c in range(128) if compiled.fullmatch(chr(c)))


@settings(max_examples=400, deadline=None)
@given(st.booleans(), st.lists(CLASS_MEMBERS, min_size=1, max_size=5))
def test_class_contents_match_python_re(negated: bool, members: list[str]) -> None:
    body = "".join(members)
    if body.startswith("^"):
        body = "\\" + body  # a leading '^' member must stay literal
    pattern = "[" + ("^" if negated else "") + body + "]"
    node = parse(pattern)  # every generated class is valid in the dialect
    assert isinstance(node, CharSet)
    assert node.codes == oracle_codes(pattern)


@pytest.mark.parametrize(
    "pattern",
    [".", "\\d", "\\w", "\\s", "\\D", "\\W", "\\S", "\\n", "\\r", "\\t", "\\x41", "\\x7F"]
    + ["\\" + m for m in ".[](){}*+?|^$\\-"],
)
def test_single_atom_contents_match_python_re(pattern: str) -> None:
    node = parse(pattern)
    assert isinstance(node, CharSet)
    assert node.codes == oracle_codes(pattern)
