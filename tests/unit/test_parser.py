"""LANG-01/LANG-02: parser structure, character sets, spans and syntax rejections."""

from __future__ import annotations

import pytest

from regex_change.language import (
    ALL_ASCII,
    DIGIT,
    DOT,
    SPACE,
    WORD,
    Alternation,
    CharSet,
    Code,
    Concat,
    Empty,
    Group,
    Node,
    PatternError,
    Repeat,
    Span,
    parse,
)


def cs(chars: str, start: int, end: int | None = None) -> CharSet:
    return CharSet(frozenset(ord(c) for c in chars), Span(start, start + 1 if end is None else end))


def codes_of(pattern: str) -> frozenset[int]:
    node = parse(pattern)
    assert isinstance(node, CharSet)
    return node.codes


def chars(text: str) -> frozenset[int]:
    return frozenset(ord(c) for c in text)


def rejected(pattern: str) -> tuple[Code, int, int]:
    with pytest.raises(PatternError) as info:
        parse(pattern)
    diag = info.value.diagnostics[0]
    assert diag.side is None
    return diag.code, diag.start, diag.end


# -- character sets -----------------------------------------------------------------


def test_predefined_sets_have_exact_contents() -> None:
    assert frozenset(range(128)) == ALL_ASCII
    assert ALL_ASCII - {10} == DOT
    assert chars("0123456789") == DIGIT
    letters = "abcdefghijklmnopqrstuvwxyz"
    assert chars(letters + letters.upper() + "0123456789_") == WORD
    assert frozenset({32, 9, 10, 13, 12, 11}) == SPACE


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        (".", DOT),
        ("\\d", DIGIT),
        ("\\w", WORD),
        ("\\s", SPACE),
        ("\\D", ALL_ASCII - DIGIT),
        ("\\W", ALL_ASCII - WORD),
        ("\\S", ALL_ASCII - SPACE),
        ("a", chars("a")),
        (" ", chars(" ")),
        ("~", chars("~")),
        ("\\n", frozenset({10})),
        ("\\x61", chars("a")),
        ("\\x4A", chars("J")),
        ("\\x4a", chars("J")),
        ("[abc]", chars("abc")),
        ("[a-e]", chars("abcde")),
        ("[a-a]", chars("a")),
        ("[a-cx-z]", chars("abcxyz")),
        ("[^a-z]", ALL_ASCII - chars("abcdefghijklmnopqrstuvwxyz")),
        ("[^\\n]", DOT),
        ("[\\d_]", DIGIT | chars("_")),
        ("[^\\D]", DIGIT),
        ("[\\s\\S]", ALL_ASCII),
        ("[a&&b]", chars("a&b")),
        ("[.]", chars(".")),
        ("[*+?(){}|$^]", chars("*+?(){}|$^")),
        ("[\\]\\[\\-\\\\]", chars("][-\\")),
        ("[\\x00-\\x1F]", frozenset(range(32))),
        ("[\\t-\\r]", frozenset(range(9, 14))),
        ("[\\(-\\+]", chars("()*+")),
        ("[ -~]", frozenset(range(32, 127))),
        ("[aa]", chars("a")),
        ("[^\\x00-\\x7F]", frozenset()),
    ],
)
def test_char_set_contents(pattern: str, expected: frozenset[int]) -> None:
    assert codes_of(pattern) == expected


def test_negated_class_complement_includes_controls_and_del() -> None:
    codes = codes_of("[^a]")
    assert {0, 10, 127} <= codes
    assert ord("a") not in codes
    assert len(codes) == 127


@pytest.mark.parametrize("meta", list(".[](){}*+?|^$\\-"))
def test_escaped_metacharacter_outside_class(meta: str) -> None:
    assert parse("\\" + meta) == cs(meta, 0, 2)


# -- structure, precedence and epsilon ----------------------------------------------


def test_precedence_concat_binds_tighter_than_alternation() -> None:
    assert parse("ab|c") == Alternation(
        (Concat((cs("a", 0), cs("b", 1)), Span(0, 2)), cs("c", 3)), Span(0, 4)
    )


def test_precedence_quantifier_binds_tighter_than_concat() -> None:
    assert parse("ab*") == Concat((cs("a", 0), Repeat(cs("b", 1), 0, None, Span(1, 3))), Span(0, 3))


def test_group_quantifier() -> None:
    inner = Concat((cs("a", 1), cs("b", 2)), Span(1, 3))
    assert parse("(ab)*") == Repeat(Group(inner, Span(0, 4)), 0, None, Span(0, 5))


def test_alternation_is_flat() -> None:
    node = parse("a|b|c")
    assert isinstance(node, Alternation)
    assert node.children == (cs("a", 0), cs("b", 2), cs("c", 4))


def test_nested_group_alternation_spans() -> None:
    node = parse("x(a|bc)+y")
    assert isinstance(node, Concat)
    assert node.span == Span(0, 9)
    rep = node.children[1]
    assert isinstance(rep, Repeat)
    assert (rep.min, rep.max, rep.span) == (1, None, Span(1, 8))
    group = rep.child
    assert isinstance(group, Group)
    assert group.span == Span(1, 7)
    alt = group.child
    assert isinstance(alt, Alternation)
    assert alt.span == Span(2, 6)
    assert alt.children[1] == Concat((cs("b", 4), cs("c", 5)), Span(4, 6))


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("", Empty(Span(0, 0))),
        ("()", Group(Empty(Span(1, 1)), Span(0, 2))),
        ("a|", Alternation((cs("a", 0), Empty(Span(2, 2))), Span(0, 2))),
        ("|a", Alternation((Empty(Span(0, 0)), cs("a", 1)), Span(0, 2))),
        ("|", Alternation((Empty(Span(0, 0)), Empty(Span(1, 1))), Span(0, 1))),
        ("(|)", Group(Alternation((Empty(Span(1, 1)), Empty(Span(2, 2))), Span(1, 2)), Span(0, 3))),
        ("()*", Repeat(Group(Empty(Span(1, 1)), Span(0, 2)), 0, None, Span(0, 3))),
    ],
)
def test_epsilon_forms(pattern: str, expected: Node) -> None:
    assert parse(pattern) == expected


@pytest.mark.parametrize(
    ("pattern", "low", "high"),
    [
        ("a*", 0, None),
        ("a+", 1, None),
        ("a?", 0, 1),
        ("a{0}", 0, 0),
        ("a{0,}", 0, None),
        ("a{100}", 100, 100),
        ("a{0,100}", 0, 100),
        ("a{100,}", 100, None),
        ("a{3,3}", 3, 3),
        ("a{2,5}", 2, 5),
        ("a{2,}", 2, None),
    ],
)
def test_quantifier_bounds(pattern: str, low: int, high: int | None) -> None:
    assert parse(pattern) == Repeat(cs("a", 0), low, high, Span(0, len(pattern)))


def test_quantifier_applies_to_class_and_escape() -> None:
    node = parse("[ab]{2}\\d?")
    assert isinstance(node, Concat)
    first, second = node.children
    assert first == Repeat(cs("ab", 0, 4), 2, 2, Span(0, 7))
    assert second == Repeat(CharSet(DIGIT, Span(7, 9)), 0, 1, Span(7, 10))


def test_parse_is_deterministic_and_hashable() -> None:
    assert parse("(a|b)*c{2,3}") == parse("(a|b)*c{2,3}")
    assert hash(parse("[a-c]x")) == hash(parse("[a-c]x"))


def test_non_string_input_is_type_error() -> None:
    with pytest.raises(TypeError):
        parse(b"a")  # type: ignore[arg-type]


# -- rejections ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        # quantifier with nothing to repeat
        ("*", (Code.SYNTAX_ERROR, 0, 1)),
        ("+a", (Code.SYNTAX_ERROR, 0, 1)),
        ("a|*", (Code.SYNTAX_ERROR, 2, 3)),
        ("(*)", (Code.SYNTAX_ERROR, 1, 2)),
        ("{2}", (Code.SYNTAX_ERROR, 0, 3)),
        # stacked quantifiers, lazy and possessive suffixes
        ("a*?", (Code.UNSUPPORTED_SYNTAX, 2, 3)),
        ("a++", (Code.UNSUPPORTED_SYNTAX, 2, 3)),
        ("a?*", (Code.UNSUPPORTED_SYNTAX, 2, 3)),
        ("a**", (Code.UNSUPPORTED_SYNTAX, 2, 3)),
        ("a{2}{3}", (Code.UNSUPPORTED_SYNTAX, 4, 7)),
        ("a{2}?", (Code.UNSUPPORTED_SYNTAX, 4, 5)),
        # bounds
        ("a{101}", (Code.REPEAT_TOO_LARGE, 1, 6)),
        ("a{0,101}", (Code.REPEAT_TOO_LARGE, 1, 8)),
        ("a{101,}", (Code.REPEAT_TOO_LARGE, 1, 7)),
        ("a{99999999999999999999}", (Code.REPEAT_TOO_LARGE, 1, 23)),
        ("a{3,2}", (Code.INVALID_BOUND, 1, 6)),
        ("a{4,2}", (Code.INVALID_BOUND, 1, 6)),
        ("a{", (Code.INVALID_BOUND, 1, 2)),
        ("a{,3}", (Code.INVALID_BOUND, 1, 3)),
        ("a{x}", (Code.INVALID_BOUND, 1, 3)),
        ("a{1", (Code.INVALID_BOUND, 1, 3)),
        ("{", (Code.INVALID_BOUND, 0, 1)),
        # groups
        ("(", (Code.SYNTAX_ERROR, 0, 1)),
        ("(a", (Code.SYNTAX_ERROR, 0, 1)),
        ("a(b(c)", (Code.SYNTAX_ERROR, 1, 2)),
        (")", (Code.SYNTAX_ERROR, 0, 1)),
        ("a)", (Code.SYNTAX_ERROR, 1, 2)),
        ("(a))", (Code.SYNTAX_ERROR, 3, 4)),
        ("(a)\\1", (Code.UNSUPPORTED_SYNTAX, 3, 5)),
        # classes
        ("[]", (Code.SYNTAX_ERROR, 0, 2)),
        ("[^]", (Code.SYNTAX_ERROR, 0, 3)),
        ("[]a]", (Code.SYNTAX_ERROR, 0, 2)),
        ("[z-a]", (Code.INVALID_RANGE, 1, 4)),
        # CR-1: the descending range is reported before later problems
        ("[z-a\\q]", (Code.INVALID_RANGE, 1, 4)),
        ("[z-a", (Code.INVALID_RANGE, 1, 4)),
        ("[\\b]", (Code.UNSUPPORTED_SYNTAX, 1, 3)),
        ("[\\x7F-\\x00]", (Code.INVALID_RANGE, 1, 10)),
        ("[a-]", (Code.INVALID_RANGE, 2, 3)),
        ("[-a]", (Code.INVALID_RANGE, 1, 2)),
        ("[-]", (Code.INVALID_RANGE, 1, 2)),
        ("[a-b-c]", (Code.INVALID_RANGE, 4, 5)),
        ("[a--]", (Code.INVALID_RANGE, 2, 3)),
        ("[\\d-a]", (Code.INVALID_RANGE, 1, 4)),
        ("[a-\\d]", (Code.INVALID_RANGE, 1, 5)),
        ("[\\w-]", (Code.INVALID_RANGE, 1, 4)),
        ("[a[]", (Code.SYNTAX_ERROR, 2, 3)),
        ("[ab", (Code.SYNTAX_ERROR, 0, 3)),
        # stray metacharacters and anchors
        ("]", (Code.SYNTAX_ERROR, 0, 1)),
        ("}", (Code.SYNTAX_ERROR, 0, 1)),
        ("^a$", (Code.UNSUPPORTED_SYNTAX, 0, 1)),
        ("a$", (Code.UNSUPPORTED_SYNTAX, 1, 2)),
    ],
)
def test_syntax_rejections(pattern: str, expected: tuple[Code, int, int]) -> None:
    assert rejected(pattern) == expected


def test_earliest_problem_by_position_wins() -> None:
    # The nothing-to-repeat error at 0 is reported before the bad escape at 1.
    assert rejected("*\\q") == (Code.SYNTAX_ERROR, 0, 1)
    # The empty class is reported before the later bad escape.
    assert rejected("[]\\q") == (Code.SYNTAX_ERROR, 0, 2)


def test_messages_name_the_problem() -> None:
    with pytest.raises(PatternError) as info:
        parse("[z-a]")
    assert "descending range 'z'-'a'" in str(info.value)
    with pytest.raises(PatternError) as info:
        parse("a{101}")
    assert "101" in info.value.diagnostics[0].message


def test_open_ended_bound_span() -> None:
    assert parse("x{2,}") == Repeat(cs("x", 0), 2, None, Span(0, 5))


def test_backspace_escape_in_class_has_specific_message() -> None:
    with pytest.raises(PatternError) as info:
        parse("[\\b]")
    message = info.value.diagnostics[0].message
    assert "inside a class" in message
    assert "backspace" in message
    with pytest.raises(PatternError) as info:
        parse("\\b")
    assert "anchor escape" in info.value.diagnostics[0].message
