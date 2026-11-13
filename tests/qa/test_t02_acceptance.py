"""Independent QA acceptance tests for T02 (FR-001 LANG-01, FR-002 LANG-02).

Derived from docs/LANGUAGE_SPEC.md, docs/DECISIONS.md (D-007, D-008, D-013, D-016..D-026),
docs/architecture/API.md and the public API docstring of regex_change.language. Written
without reading the developer's tests.

Oracles:
- ``_ends``: an independent bounded matcher over the public AST node types (set of end
  positions; repeats iterate to a fixpoint), used on tiny inputs only.
- Python ``re.fullmatch(..., re.ASCII)`` used in-process ONLY as a test oracle, on fixed or
  seeded tiny patterns from the common subset and inputs of length 0..4 over fixed alphabets.
Sample patterns are data; nothing here is evaluated or passed to a shell.
"""

from __future__ import annotations

import itertools
import json
import random
import re
import warnings
from pathlib import Path
from typing import Any

import pytest

from regex_change.language import (
    MAX_GROUP_DEPTH,
    MAX_PATTERN_LENGTH,
    MAX_REPEAT_BOUND,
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
    validate,
)

ROOT = Path(__file__).resolve().parents[2]
ASCII = range(128)

# Independent expected sets (deliberately not imported from the package).
DIGITS = frozenset(range(48, 58))
WORDS = DIGITS | frozenset(range(65, 91)) | frozenset(range(97, 123)) | {95}
SPACES = frozenset({32, 9, 10, 13, 12, 11})
ALL = frozenset(ASCII)
DOTSET = ALL - {10}
METACHARS = ".[](){}*+?|^$\\"


# ---------------------------------------------------------------- helpers


_Memo = dict[tuple[int, int], frozenset[int]]


def _ends(node: Node, s: str, i: int, memo: _Memo | None = None) -> frozenset[int]:
    """Independent matcher: set of positions where ``node`` can end when started at ``i``.

    Memoised per (node identity, start) so deeply nested repeats stay polynomial.
    """
    if memo is None:
        memo = {}
    key = (id(node), i)
    hit = memo.get(key)
    if hit is None:
        hit = _ends_raw(node, s, i, memo)
        memo[key] = hit
    return hit


def _ends_raw(node: Node, s: str, i: int, memo: _Memo) -> frozenset[int]:
    if isinstance(node, Empty):
        return frozenset({i})
    if isinstance(node, CharSet):
        if i < len(s) and ord(s[i]) in node.codes:
            return frozenset({i + 1})
        return frozenset()
    if isinstance(node, Group):
        return _ends(node.child, s, i, memo)
    if isinstance(node, Alternation):
        out: set[int] = set()
        for child in node.children:
            out |= _ends(child, s, i, memo)
        return frozenset(out)
    if isinstance(node, Concat):
        cur = frozenset({i})
        for child in node.children:
            nxt: set[int] = set()
            for j in cur:
                nxt |= _ends(child, s, j, memo)
            cur = frozenset(nxt)
        return cur
    assert isinstance(node, Repeat)
    result: set[int] = set()
    cur = frozenset({i})
    if node.min == 0:
        result |= cur
    k = 0
    seen_after_min: set[int] = set(cur) if node.min == 0 else set()
    while True:
        if node.max is not None and k >= node.max:
            break
        nxt2: set[int] = set()
        for j in cur:
            nxt2 |= _ends(node.child, s, j, memo)
        k += 1
        if not nxt2:
            break
        if k >= node.min:
            if node.max is None:
                fresh = nxt2 - seen_after_min
                if not fresh and k > node.min:
                    break
                seen_after_min |= nxt2
            result |= nxt2
        cur = frozenset(nxt2)
    return frozenset(result)


def matches(node: Node, s: str) -> bool:
    return len(s) in _ends(node, s, 0)


def members(pattern: str) -> frozenset[int]:
    """Codes c such that the pattern fully matches the one-character string chr(c)."""
    node = parse(pattern)
    return frozenset(c for c in ASCII if matches(node, chr(c)))


def strings(alphabet: str, max_len: int) -> list[str]:
    out: list[str] = []
    for n in range(max_len + 1):
        out.extend("".join(t) for t in itertools.product(alphabet, repeat=n))
    return out


def reject(pattern: str) -> tuple[Diagnostic, ...]:
    with pytest.raises(PatternError) as info:
        parse(pattern)
    diags = info.value.diagnostics
    assert diags, "PatternError must carry diagnostics"
    return diags


def _printable_ascii(text: str) -> bool:
    return all(32 <= ord(ch) <= 126 for ch in text)


def _walk(node: Node) -> list[Node]:
    out: list[Node] = [node]
    if isinstance(node, Concat | Alternation):
        for c in node.children:
            out.extend(_walk(c))
    elif isinstance(node, Repeat | Group):
        out.extend(_walk(node.child))
    return out


def _children(node: Node) -> tuple[Node, ...]:
    if isinstance(node, Concat | Alternation):
        return node.children
    if isinstance(node, Repeat | Group):
        return (node.child,)
    return ()


# ---------------------------------------------------------------- limits / constants


def test_published_limits_match_spec() -> None:
    assert MAX_PATTERN_LENGTH == 256
    assert MAX_GROUP_DEPTH == 32
    assert MAX_REPEAT_BOUND == 100


# ---------------------------------------------------------------- rejection table
# (pattern, expected code, region) -- region (lo, hi): the diagnostic span must overlap
# [lo, hi) (or, for an empty span, lie within [lo, hi]). Exact spans tested separately.

REJECT_TABLE: list[tuple[str, Code, tuple[int, int]]] = [
    # acceptance-cases.json invalid list
    ("(?=a)", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("(a)\\1", Code.UNSUPPORTED_SYNTAX, (3, 5)),
    ("(?i)a", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("^a$", Code.UNSUPPORTED_SYNTAX, (0, 1)),
    ("[z-a]", Code.INVALID_RANGE, (1, 4)),
    ("a{4,2}", Code.INVALID_BOUND, (1, 6)),
    ("a*?", Code.UNSUPPORTED_SYNTAX, (2, 3)),
    ("[]", Code.SYNTAX_ERROR, (0, 2)),
    # anchors and (?...) constructs
    ("^", Code.UNSUPPORTED_SYNTAX, (0, 1)),
    ("$", Code.UNSUPPORTED_SYNTAX, (0, 1)),
    ("a$", Code.UNSUPPORTED_SYNTAX, (1, 2)),
    ("a^b", Code.UNSUPPORTED_SYNTAX, (1, 2)),
    ("(?:a)", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("(?!a)", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("(?<=a)b", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("(?P<n>a)", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    # anchor escapes (D-016), backreferences
    ("\\b", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("\\B", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("\\A", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("\\z", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("\\Z", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("\\G", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("a\\bb", Code.UNSUPPORTED_SYNTAX, (1, 3)),
    ("[\\b]", Code.UNSUPPORTED_SYNTAX, (1, 3)),
    ("\\0", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("\\9", Code.UNSUPPORTED_SYNTAX, (0, 2)),
    ("(a)(b)\\2", Code.UNSUPPORTED_SYNTAX, (6, 8)),
    # stacked / lazy / possessive quantifiers (D-017)
    ("a**", Code.UNSUPPORTED_SYNTAX, (2, 3)),
    ("a++", Code.UNSUPPORTED_SYNTAX, (2, 3)),
    ("a+?", Code.UNSUPPORTED_SYNTAX, (2, 3)),
    ("a??", Code.UNSUPPORTED_SYNTAX, (2, 3)),
    ("a?*", Code.UNSUPPORTED_SYNTAX, (2, 3)),
    ("a*+", Code.UNSUPPORTED_SYNTAX, (2, 3)),
    ("a{2}{3}", Code.UNSUPPORTED_SYNTAX, (4, 7)),
    ("a{2}?", Code.UNSUPPORTED_SYNTAX, (4, 5)),
    ("a{2,}+", Code.UNSUPPORTED_SYNTAX, (5, 6)),
    ("(ab)*?", Code.UNSUPPORTED_SYNTAX, (5, 6)),
    # quantifier with nothing to repeat (D-017)
    ("*", Code.SYNTAX_ERROR, (0, 1)),
    ("+a", Code.SYNTAX_ERROR, (0, 1)),
    ("?", Code.SYNTAX_ERROR, (0, 1)),
    ("a|*", Code.SYNTAX_ERROR, (2, 3)),
    ("(*)", Code.SYNTAX_ERROR, (1, 2)),
    ("(+a)", Code.SYNTAX_ERROR, (1, 2)),
    ("{2}", Code.SYNTAX_ERROR, (0, 3)),
    # malformed structure
    ("(", Code.SYNTAX_ERROR, (0, 1)),
    ("(a", Code.SYNTAX_ERROR, (0, 2)),
    ("((a)", Code.SYNTAX_ERROR, (0, 4)),
    (")", Code.SYNTAX_ERROR, (0, 1)),
    ("a)", Code.SYNTAX_ERROR, (1, 2)),
    ("(a))", Code.SYNTAX_ERROR, (3, 4)),
    ("]", Code.SYNTAX_ERROR, (0, 1)),
    ("a]", Code.SYNTAX_ERROR, (1, 2)),
    ("}", Code.SYNTAX_ERROR, (0, 1)),
    ("a}", Code.SYNTAX_ERROR, (1, 2)),
    ("\\", Code.SYNTAX_ERROR, (0, 1)),
    ("ab\\", Code.SYNTAX_ERROR, (2, 3)),
    ("[^]", Code.SYNTAX_ERROR, (0, 3)),
    ("[", Code.SYNTAX_ERROR, (0, 1)),
    ("[a", Code.SYNTAX_ERROR, (0, 2)),
    ("[^a", Code.SYNTAX_ERROR, (0, 3)),
    ("[a[b]", Code.SYNTAX_ERROR, (2, 3)),
    ("[[]", Code.SYNTAX_ERROR, (1, 2)),
    ("[]a]", Code.SYNTAX_ERROR, (0, 2)),
    ("[a\\", Code.SYNTAX_ERROR, (2, 3)),
    # unknown escapes (D-016, D-019)
    ("\\q", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\f", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\v", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\a", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\e", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\u0041", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\p", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\N", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\ ", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\/", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("\\&", Code.UNKNOWN_ESCAPE, (0, 2)),
    ("[\\q]", Code.UNKNOWN_ESCAPE, (1, 3)),
    ("[\\f]", Code.UNKNOWN_ESCAPE, (1, 3)),
    ("x\\y", Code.UNKNOWN_ESCAPE, (1, 3)),
    # malformed \x (D-013)
    ("\\x", Code.INVALID_ESCAPE, (0, 2)),
    ("\\x4", Code.INVALID_ESCAPE, (0, 3)),
    ("\\xG1", Code.INVALID_ESCAPE, (0, 4)),
    ("\\x80", Code.INVALID_ESCAPE, (0, 4)),
    ("\\xff", Code.INVALID_ESCAPE, (0, 4)),
    ("\\xFF", Code.INVALID_ESCAPE, (0, 4)),
    ("[\\x80]", Code.INVALID_ESCAPE, (1, 5)),
    ("[\\x7]", Code.INVALID_ESCAPE, (1, 4)),
    # ranges (D-013, D-021)
    ("[b-a]", Code.INVALID_RANGE, (1, 4)),
    ("[9-0]", Code.INVALID_RANGE, (1, 4)),
    ("[\\x43-\\x41]", Code.INVALID_RANGE, (1, 10)),
    ("[\\d-a]", Code.INVALID_RANGE, (1, 5)),
    ("[a-\\d]", Code.INVALID_RANGE, (1, 5)),
    ("[\\w-z]", Code.INVALID_RANGE, (1, 5)),
    ("[a-\\S]", Code.INVALID_RANGE, (1, 5)),
    ("[a-]", Code.INVALID_RANGE, (1, 3)),
    ("[-a]", Code.INVALID_RANGE, (1, 3)),
    ("[a-b-c]", Code.INVALID_RANGE, (1, 6)),
    ("[^-a]", Code.INVALID_RANGE, (2, 4)),
    ("[-]", Code.INVALID_RANGE, (1, 2)),
    # bounds (D-018)
    ("a{", Code.INVALID_BOUND, (1, 2)),
    ("a{,3}", Code.INVALID_BOUND, (1, 5)),
    ("a{x}", Code.INVALID_BOUND, (1, 4)),
    ("a{1", Code.INVALID_BOUND, (1, 3)),
    ("a{1,", Code.INVALID_BOUND, (1, 4)),
    ("a{1,2", Code.INVALID_BOUND, (1, 5)),
    ("a{}", Code.INVALID_BOUND, (1, 3)),
    ("a{-1}", Code.INVALID_BOUND, (1, 5)),
    ("a{ 1}", Code.INVALID_BOUND, (1, 5)),
    ("a{1 }", Code.INVALID_BOUND, (1, 5)),
    ("a{1,2,3}", Code.INVALID_BOUND, (1, 8)),
    ("a{3,2}", Code.INVALID_BOUND, (1, 6)),
    ("a{1,0}", Code.INVALID_BOUND, (1, 6)),
    ("a{100,99}", Code.INVALID_BOUND, (1, 9)),
    ("a{+1}", Code.INVALID_BOUND, (1, 5)),
    # repeat too large
    ("a{101}", Code.REPEAT_TOO_LARGE, (1, 6)),
    ("a{0,101}", Code.REPEAT_TOO_LARGE, (1, 8)),
    ("a{101,}", Code.REPEAT_TOO_LARGE, (1, 7)),
    ("a{101,102}", Code.REPEAT_TOO_LARGE, (1, 10)),
    ("a{0101}", Code.REPEAT_TOO_LARGE, (1, 7)),
    ("a{1000}", Code.REPEAT_TOO_LARGE, (1, 7)),
]


def _overlaps(d: Diagnostic, region: tuple[int, int]) -> bool:
    lo, hi = region
    if d.start == d.end:
        return lo <= d.start <= hi
    return d.start < hi and d.end > lo


@pytest.mark.parametrize(("pattern", "code", "region"), REJECT_TABLE)
def test_rejection_table(pattern: str, code: Code, region: tuple[int, int]) -> None:
    diags = reject(pattern)
    # D-024: one syntax diagnostic per pattern (first by position).
    assert len(diags) == 1, diags
    d = diags[0]
    assert d.code == code, (pattern, d)
    assert 0 <= d.start <= d.end <= len(pattern), (pattern, d)
    assert _overlaps(d, region), (pattern, d, region)
    assert d.side is None
    assert d.message
    assert _printable_ascii(d.message)


def test_rejection_table_codes_are_stable_strings() -> None:
    d = reject("^a$")[0]
    assert str(d.code) == "unsupported_syntax"
    assert d.to_dict() == {
        "code": "unsupported_syntax",
        "message": d.message,
        "side": None,
        "start": d.start,
        "end": d.end,
    }
    assert d.with_side("old").side == "old"


def test_acceptance_fixture_invalid_patterns_all_rejected() -> None:
    data = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
    expected = {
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
    assert set(data["invalid"]) == set(expected)
    for pattern in data["invalid"]:
        assert reject(pattern)[0].code == expected[pattern], pattern
    assert reject("\u00e9")[0].start == 0
    assert reject("\u00e9")[0].end == 1


def test_first_problem_by_position_wins() -> None:
    d = reject("a**|b{")[0]
    assert d.code == Code.UNSUPPORTED_SYNTAX
    assert d.start <= 2 < d.end
    d = reject("[z-a]^")[0]
    assert d.code == Code.INVALID_RANGE
    d = reject("x)\\q")[0]
    assert d.code == Code.SYNTAX_ERROR
    assert d.start == 1


# ---------------------------------------------------------------- source scan: exact spans


@pytest.mark.parametrize("code_point", [*range(32), 127])
def test_raw_control_characters_rejected_with_exact_span(code_point: int) -> None:
    pattern = "ab" + chr(code_point) + "c"
    diags = reject(pattern)
    assert len(diags) == 1
    d = diags[0]
    assert d.code == Code.CONTROL_CHAR
    assert (d.start, d.end) == (2, 3)
    assert _printable_ascii(d.message)


@pytest.mark.parametrize(
    "ch", ["\u0080", "\u00e9", "\u00ff", "\u0100", "\u20ac", "\ufeff", "\U0001f600"]
)
def test_non_ascii_rejected_with_exact_code_point_span(ch: str) -> None:
    pattern = "a" + ch + "b"
    diags = reject(pattern)
    assert len(diags) == 1
    d = diags[0]
    assert d.code == Code.NON_ASCII
    assert (d.start, d.end) == (1, 2)  # D-022: code points
    assert _printable_ascii(d.message)
    assert ch not in d.message


def test_non_ascii_inside_class_and_escape_positions() -> None:
    d = reject("[a\u00e9]")[0]
    assert (d.code, d.start, d.end) == (Code.NON_ASCII, 2, 3)
    d = reject("\\\u00e9")[0]
    assert (d.code, d.start, d.end) == (Code.NON_ASCII, 1, 2)


def test_all_invalid_characters_reported_together_in_order() -> None:
    pattern = "a\u00e9b\x01c\x7f\U0001f600"
    diags = reject(pattern)
    got = [(d.code, d.start, d.end) for d in diags]
    assert got == [
        (Code.NON_ASCII, 1, 2),
        (Code.CONTROL_CHAR, 3, 4),
        (Code.CONTROL_CHAR, 5, 6),
        (Code.NON_ASCII, 6, 7),
    ]


def test_character_scan_precedes_syntax_checks() -> None:
    # A syntax error before the bad character must not hide the character diagnostic.
    diags = reject("(((\u00e9")
    assert [d.code for d in diags] == [Code.NON_ASCII]


def test_character_diagnostics_capped_at_20_plus_summary() -> None:
    pattern = "\u00e9" * 25
    diags = reject(pattern)
    assert len(diags) == 21
    for i, d in enumerate(diags[:20]):
        assert (d.code, d.start, d.end) == (Code.NON_ASCII, i, i + 1)
    for d in diags:
        assert _printable_ascii(d.message)
        assert 0 <= d.start <= d.end <= len(pattern)


def test_exactly_20_bad_characters_has_no_summary() -> None:
    diags = reject("\x01" * 20)
    assert len(diags) == 20


# ---------------------------------------------------------------- pattern length 256/257


def test_length_256_accepted() -> None:
    node = parse("a" * 256)
    assert matches(node, "a" * 256)
    assert not matches(node, "a" * 255)


def test_length_256_complex_accepted() -> None:
    pattern = "(a|b)" * 51 + "c"
    assert len(pattern) == 256
    node = parse(pattern)
    assert matches(node, "ab" * 25 + "a" + "c")


def test_length_257_rejected_with_fixed_span() -> None:
    diags = reject("a" * 257)
    assert len(diags) == 1
    assert (diags[0].code, diags[0].start, diags[0].end) == (Code.PATTERN_TOO_LONG, 256, 257)


def test_length_check_precedes_character_scan() -> None:
    pattern = "\u00e9" * 300
    diags = reject(pattern)
    assert diags[0].code == Code.PATTERN_TOO_LONG
    assert (diags[0].start, diags[0].end) == (256, 257)


def test_long_pattern_message_does_not_echo_input() -> None:
    d = reject("<script>" * 40)[0]
    assert d.code == Code.PATTERN_TOO_LONG
    assert "<script>" not in d.message


def test_length_256_with_error_at_end_is_syntax_not_length() -> None:
    d = reject("a" * 255 + "(")[0]
    assert d.code == Code.SYNTAX_ERROR


# ---------------------------------------------------------------- group depth 32/33 (D-008)


def test_depth_32_accepted() -> None:
    node = parse("(" * 32 + "a" + ")" * 32)
    assert matches(node, "a")
    groups = sum(1 for n in _walk(node) if isinstance(n, Group))
    assert groups == 32


def test_depth_32_empty_accepted() -> None:
    assert matches(parse("(" * 32 + ")" * 32), "")


def test_depth_33_rejected() -> None:
    pattern = "(" * 33 + "a" + ")" * 33
    diags = reject(pattern)
    assert len(diags) == 1
    d = diags[0]
    assert d.code == Code.NESTING_TOO_DEEP
    assert 0 <= d.start < d.end <= len(pattern)


def test_depth_33_unbalanced_still_reports_depth_or_syntax() -> None:
    d = reject("(" * 40)[0]
    assert d.code in {Code.NESTING_TOO_DEEP, Code.SYNTAX_ERROR}


def test_depth_counts_nesting_not_siblings() -> None:
    assert matches(parse("()" * 100), "")
    assert matches(parse("(a)" * 50), "a" * 50)


def test_depth_32_with_quantifiers_and_alternation() -> None:
    pattern = "(" * 32 + "a" + ")*" * 32
    node = parse(pattern)
    assert matches(node, "")
    assert matches(node, "aaa")
    pattern = "(a|" * 32 + "b" + ")" * 32
    node = parse(pattern)
    assert matches(node, "a")
    assert matches(node, "b")
    reject("(a|" * 33 + "b" + ")" * 33)


def test_classes_do_not_count_toward_group_depth() -> None:
    assert matches(parse("(" * 32 + "[(]" + ")" * 32), "(")


# ---------------------------------------------------------------- repeat bounds 100/101


@pytest.mark.parametrize(
    ("pattern", "accepted", "rejected"),
    [
        ("a{100}", ["a" * 100], ["a" * 99, "a" * 101]),
        ("a{0,100}", ["", "a" * 100], ["a" * 101]),
        ("a{100,}", ["a" * 100, "a" * 103], ["a" * 99]),
        ("a{100,100}", ["a" * 100], ["a" * 99]),
        ("a{0}", [""], ["a"]),
        ("a{0,0}", [""], ["a"]),
        ("a{0,}", ["", "aaaa"], ["b"]),
        ("a{2,3}", ["aa", "aaa"], ["a", "aaaa"]),
        ("a{007}", ["a" * 7], ["a" * 6, "a" * 8]),
        ("a{00,02}", ["", "aa"], ["aaa"]),
        ("a{0100}", ["a" * 100], ["a" * 101]),
        ("(ab){2}", ["abab"], ["ab", "ababab"]),
        ("[ab]{1,2}", ["a", "ba"], ["", "aba"]),
    ],
)
def test_bound_semantics(pattern: str, accepted: list[str], rejected: list[str]) -> None:
    node = parse(pattern)
    for s in accepted:
        assert matches(node, s), (pattern, s)
    for s in rejected:
        assert not matches(node, s), (pattern, s)


def test_nested_maximal_bounds_accepted_by_front_end() -> None:
    parse("(a{100}){100}")
    parse("((a{100,}){100}){100}")


def test_huge_bound_digits_not_echoed() -> None:
    digits = "9" * 40
    d = reject("a{" + digits + "}")[0]
    assert d.code == Code.REPEAT_TOO_LARGE
    assert digits not in d.message
    d = reject("a{1," + digits + "}")[0]
    assert d.code == Code.REPEAT_TOO_LARGE
    assert digits not in d.message


def test_huge_inverted_bounds_are_rejected() -> None:
    d = reject("a{" + "9" * 30 + "," + "1" + "}")[0]
    assert d.code in {Code.INVALID_BOUND, Code.REPEAT_TOO_LARGE}


# ---------------------------------------------------------------- empty forms / whitespace


@pytest.mark.parametrize(
    ("pattern", "language"),
    [
        ("", {""}),
        ("()", {""}),
        ("(())", {""}),
        ("|", {""}),
        ("a|", {"", "a"}),
        ("|a", {"", "a"}),
        ("a||b", {"", "a", "b"}),
        ("(|)", {""}),
        ("(a|)b", {"b", "ab"}),
        ("()*", {""}),
        ("()+", {""}),
        ("(){5}", {""}),
        ("(|a)+", {"", "a", "aa", "aaa"}),
        ("a()b", {"ab"}),
    ],
)
def test_empty_forms(pattern: str, language: set[str]) -> None:
    node = parse(pattern)
    validate(node)
    got = {s for s in strings("ab", 3) if matches(node, s)}
    assert got == language


def test_whitespace_is_literal() -> None:
    assert members(" ") == {32}
    node = parse("a b")
    assert matches(node, "a b")
    assert not matches(node, "ab")
    assert matches(parse("  "), "  ")
    assert not matches(parse("  "), " ")
    assert members("[ ]") == {32}
    node = parse("a | b")
    assert matches(node, "a ")
    assert matches(node, " b")
    assert not matches(node, "a")


def test_hyphen_comma_and_others_literal_outside_class() -> None:
    for ch in "-,:;=!@#%&'\"<>/~`_":
        assert members(ch) == {ord(ch)}, ch


# ---------------------------------------------------------------- character-set semantics


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        (".", DOTSET),
        ("\\d", DIGITS),
        ("\\w", WORDS),
        ("\\s", SPACES),
        ("\\D", ALL - DIGITS),
        ("\\W", ALL - WORDS),
        ("\\S", ALL - SPACES),
        ("[\\d]", DIGITS),
        ("[\\w]", WORDS),
        ("[\\s]", SPACES),
        ("[\\D]", ALL - DIGITS),
        ("[\\W]", ALL - WORDS),
        ("[\\S]", ALL - SPACES),
        ("[^\\d]", ALL - DIGITS),
        ("[^\\D]", DIGITS),
        ("[^\\s]", ALL - SPACES),
        ("[^\\S]", SPACES),
        ("[\\d\\s]", DIGITS | SPACES),
        ("[\\da-f]", DIGITS | frozenset(range(97, 103))),
        ("[\\W\\d]", (ALL - WORDS) | DIGITS),
        ("[abc]", frozenset(map(ord, "abc"))),
        ("[cba]", frozenset(map(ord, "abc"))),
        ("[aaa]", frozenset({97})),
        ("[a-z]", frozenset(range(97, 123))),
        ("[a-a]", frozenset({97})),
        ("[A-Za-z0-9_]", WORDS),
        ("[^a-z]", ALL - frozenset(range(97, 123))),
        ("[^abc]", ALL - frozenset(map(ord, "abc"))),
        ("[^\\n]", ALL - {10}),
        ("[^^]", ALL - {94}),
        ("[a^]", frozenset({97, 94})),
        ("[\\^]", frozenset({94})),
        ("[ -~]", frozenset(range(32, 127))),
        ("[\\x00-\\x7F]", ALL),
        ("[\\x00-\\x7f]", ALL),
        ("[^\\x00-\\x7F]", frozenset()),  # D-020: empty language
        ("[\\x41-\\x43]", frozenset({65, 66, 67})),
        ("[\\n-\\r]", frozenset({10, 11, 12, 13})),
        ("[\\t]", frozenset({9})),
        ("[\\--0]", frozenset({45, 46, 47, 48})),
        ("[\\[-\\]]", frozenset({91, 92, 93})),
        ("[!-\\-]", frozenset(range(33, 46))),
        ("[\\.-\\.]", frozenset({46})),
        ("[a&&b]", frozenset(map(ord, "a&b"))),
        ("[.*+?(){}|$]", frozenset(map(ord, ".*+?(){}|$"))),
        ("[\\-]", frozenset({45})),
        ("[\\]]", frozenset({93})),
        ("[\\[]", frozenset({91})),
        ("[\\\\]", frozenset({92})),
        ("[,]", frozenset({44})),
        ("\\n", frozenset({10})),
        ("\\r", frozenset({13})),
        ("\\t", frozenset({9})),
        ("\\x41", frozenset({65})),
        ("\\x7f", frozenset({127})),
        ("\\x7F", frozenset({127})),
        ("\\x00", frozenset({0})),
        ("\\x0a", frozenset({10})),
        ("\\x20", frozenset({32})),
        ("\\-", frozenset({45})),
    ],
)
def test_charset_membership_over_all_ascii(pattern: str, expected: frozenset[int]) -> None:
    assert members(pattern) == expected


@pytest.mark.parametrize("ch", METACHARS)
def test_every_metachar_escaped_outside_class(ch: str) -> None:
    assert members("\\" + ch) == {ord(ch)}
    node = parse("a\\" + ch + "b")
    assert matches(node, "a" + ch + "b")


@pytest.mark.parametrize("ch", METACHARS + "-")
def test_every_metachar_escaped_inside_class(ch: str) -> None:
    assert members("[\\" + ch + "]") == {ord(ch)}
    assert members("[^\\" + ch + "]") == ALL - {ord(ch)}


@pytest.mark.parametrize("ch", ".(){}*+?|$")
def test_ordinary_metachars_literal_inside_class(ch: str) -> None:
    assert members("[" + ch + "]") == {ord(ch)}


@pytest.mark.parametrize("ch", METACHARS)
def test_every_unescaped_metachar_alone_rejected(ch: str) -> None:
    if ch in ".|":
        parse(ch)  # dot is an atom; "|" alone is empty|empty (epsilon)
        return
    reject(ch)


def test_case_sensitive() -> None:
    assert members("a") == {97}
    assert members("A") == {65}
    assert members("[a-c]") == {97, 98, 99}


def test_charset_matches_python_re_oracle_over_all_ascii() -> None:
    patterns = [
        ".",
        "\\d",
        "\\w",
        "\\s",
        "\\D",
        "\\W",
        "\\S",
        "[^a-z]",
        "[\\d\\s]",
        "[^\\w]",
        "[a&&b]",
        "[\\x00-\\x1f]",
        "[.*+?(){}|$]",
    ]
    for pattern in patterns:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)  # "[a&&b]" set-intersection hint
            compiled = re.compile(pattern, re.ASCII)
        want = frozenset(c for c in ASCII if compiled.fullmatch(chr(c)))
        assert members(pattern) == want, pattern


# ---------------------------------------------------------------- structure / precedence

ORACLE_PATTERNS = [
    "ab|c",
    "a|bc",
    "ab*",
    "(ab)*",
    "a|b*",
    "ab+",
    "ab?",
    "ab{2}",
    "(ab){2}",
    "(a|b){2}",
    "a|bc*|",
    "(a|)b",
    "a(b|c)*a",
    "[ab]+c?",
    ".b",
    "a{1,}",
    "a{0,2}b",
    "(a*)*",
    "(a*)+b",
    "(|a)+",
    "((a))",
    "a{2,}|b",
    "(a|b)*c(a|b)*",
    "a*b*c*",
    "(ab|a)(bc|c)",
    "[^a]b",
    "[a-c]{2,3}",
    "a?b?c?",
    "(a+|b)+",
    "abc|ab|a",
    "(a|b|c)",
    "((a|b)c)*",
    "a(b)?c",
    "\\w\\d?",
    "a.c",
    "(a{0,1}){2}",
]


@pytest.mark.parametrize("pattern", ORACLE_PATTERNS)
def test_structure_matches_python_re_oracle(pattern: str) -> None:
    node = parse(pattern)
    compiled = re.compile(pattern, re.ASCII)
    for s in strings("abc", 4):
        assert matches(node, s) == (compiled.fullmatch(s) is not None), (pattern, s)


def test_precedence_quantifier_over_concat_over_alternation() -> None:
    node = parse("ab*|c")
    assert matches(node, "a")
    assert matches(node, "abbb")
    assert matches(node, "c")
    assert not matches(node, "abab")
    assert not matches(node, "ac")
    assert not matches(node, "abc")
    root = node
    assert isinstance(root, Alternation)
    assert len(root.children) == 2


def test_alternation_is_flat_or_semantically_associative() -> None:
    node = parse("a|b|c")
    assert {s for s in strings("abc", 2) if matches(node, s)} == {"a", "b", "c"}


def test_metamorphic_identities() -> None:
    domain = strings("ab", 4)
    pairs = [
        ("a|a", "a"),
        ("(ab)", "ab"),
        ("a{2}", "aa"),
        ("a{2,3}", "aa|aaa"),
        ("a+", "aa*"),
        ("a?", "a|"),
        ("a|b", "[ab]"),
        ("(a|b)*", "[ab]*"),
        ("a{0,}", "a*"),
        ("a{1,}", "a+"),
        ("", "()"),
    ]
    for left, right in pairs:
        ln, rn = parse(left), parse(right)
        for s in domain:
            assert matches(ln, s) == matches(rn, s), (left, right, s)


def test_acceptance_fixture_pairs_semantics_on_bounded_domain() -> None:
    data = json.loads((ROOT / "docs" / "acceptance-cases.json").read_text(encoding="utf-8"))
    domain = strings("abc", 4)
    for case in data["cases"]:
        old, new = parse(case["old"]), parse(case["new"])
        added = [s for s in domain if matches(new, s) and not matches(old, s)]
        removed = [s for s in domain if matches(old, s) and not matches(new, s)]
        if case["added"] is None:
            assert added == [], case
        else:
            assert added, case
            assert added[0] == case["added"], case
        if case["removed"] is None:
            assert removed == [], case
        else:
            assert removed, case
            assert removed[0] == case["removed"], case


# ---------------------------------------------------------------- AST spans (LANG-02)

SPAN_PATTERNS = [
    "",
    "a",
    "ab",
    "a|b",
    "a|",
    "|a",
    "(a)",
    "a*",
    "a{2,3}",
    "[a-z]+",
    "(a|b)*c",
    "\\x41\\d",
    "((a))|",
    "a()b",
]


@pytest.mark.parametrize("pattern", SPAN_PATTERNS)
def test_ast_spans_nest_and_cover_pattern(pattern: str) -> None:
    node = parse(pattern)
    assert (node.span.start, node.span.end) == (0, len(pattern))
    for n in _walk(node):
        assert 0 <= n.span.start <= n.span.end <= len(pattern)
        for c in _children(n):
            assert n.span.start <= c.span.start <= c.span.end <= n.span.end


def test_leaf_spans_exact() -> None:
    node = parse("a\\x41[bc]")
    assert isinstance(node, Concat)
    spans = [(c.span.start, c.span.end) for c in node.children]
    assert spans == [(0, 1), (1, 5), (5, 9)]
    node = parse("(a)")
    assert isinstance(node, Group)
    assert (node.child.span.start, node.child.span.end) == (1, 2)


def test_parse_output_passes_validate() -> None:
    for pattern in ORACLE_PATTERNS + SPAN_PATTERNS + ["(" * 32 + ")" * 32, "a" * 256]:
        node = parse(pattern)
        validate(node)  # raises PatternError on failure
        validate(node, len(pattern))


# ---------------------------------------------------------------- type checks


class _StrSub(str):
    __slots__ = ()


@pytest.mark.parametrize("value", [None, 1, 1.5, b"a", bytearray(b"a"), ["a"], ("a",), object()])
def test_non_str_type_error(value: Any) -> None:
    with pytest.raises(TypeError):
        parse(value)


def test_str_subclass_type_error() -> None:
    with pytest.raises(TypeError):
        parse(_StrSub("a"))


def test_type_error_is_not_pattern_error() -> None:
    try:
        parse(_StrSub("a"))
    except PatternError:  # pragma: no cover - would be a defect
        pytest.fail("str subclass must raise TypeError, not PatternError")
    except TypeError:
        pass


# ---------------------------------------------------------------- seeded robustness fuzz

FUZZ_ALPHABET = "ab()|*+?{}[]^-.\\,0129dwsxDWS$ n"
ORACLE_INPUTS = strings("ab0-_ \n.", 2)
ALL_CODES = set(Code)


def test_seeded_fuzz_robustness_and_python_re_agreement() -> None:
    rng = random.Random(20261114)  # noqa: S311 - deterministic test data, not crypto
    accepted = 0
    disagreements: list[tuple[str, str]] = []
    python_rejects: list[str] = []
    for _ in range(6000):
        n = rng.randint(0, 8)
        pattern = "".join(rng.choice(FUZZ_ALPHABET) for _ in range(n))
        diags: tuple[Diagnostic, ...]
        try:
            node = parse(pattern)
        except PatternError as exc:
            diags = exc.diagnostics
        else:
            diags = ()
        if diags:
            for d in diags:
                assert d.code in ALL_CODES
                assert d.code != Code.INVALID_AST
                assert 0 <= d.start <= d.end <= len(pattern), (pattern, d)
                assert d.side is None
                assert _printable_ascii(d.message)
            continue
        accepted += 1
        validate(node, len(pattern))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                compiled = re.compile(pattern, re.ASCII)
            except re.error:
                python_rejects.append(pattern)
                continue
        for s in ORACLE_INPUTS:
            if matches(node, s) != (compiled.fullmatch(s) is not None):
                disagreements.append((pattern, s))
                break
    assert accepted > 300  # the fuzz must exercise the accepting path meaningfully
    assert disagreements == []
    assert python_rejects == []
