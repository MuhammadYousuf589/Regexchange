"""LANG-01: lexer tokens, escapes and lexical rejections (FR-001)."""

from __future__ import annotations

import pytest

from regex_change.language import ALL_ASCII, DIGIT, DOT, SPACE, WORD, Code, PatternError
from regex_change.language.lexer import Lexer
from regex_change.language.tokens import (
    CharTok,
    ClassOpenTok,
    Kind,
    Punct,
    QuantTok,
    SetTok,
    Token,
)


def lex_all(pattern: str) -> list[Token]:
    lexer = Lexer(pattern)
    tokens: list[Token] = []
    while True:
        tok = lexer.next_token()
        tokens.append(tok)
        if isinstance(tok, Punct) and tok.kind is Kind.EOF:
            return tokens


def lex_error(pattern: str) -> tuple[Code, int, int]:
    with pytest.raises(PatternError) as info:
        lex_all(pattern)
    (diag,) = info.value.diagnostics
    return diag.code, diag.start, diag.end


def test_punctuation_quantifiers_and_eof() -> None:
    assert lex_all("(a)|b*+?") == [
        Punct(Kind.LPAREN, 0, 1),
        CharTok(ord("a"), 1, 2),
        Punct(Kind.RPAREN, 2, 3),
        Punct(Kind.PIPE, 3, 4),
        CharTok(ord("b"), 4, 5),
        QuantTok(0, None, 5, 6),
        QuantTok(1, None, 6, 7),
        QuantTok(0, 1, 7, 8),
        Punct(Kind.EOF, 8, 8),
    ]


def test_eof_is_repeated_after_end() -> None:
    lexer = Lexer("")
    assert lexer.next_token() == Punct(Kind.EOF, 0, 0)
    assert lexer.next_token() == Punct(Kind.EOF, 0, 0)


@pytest.mark.parametrize(
    ("pattern", "low", "high"),
    [("{0}", 0, 0), ("{3}", 3, 3), ("{2,5}", 2, 5), ("{4,}", 4, None), ("{007}", 7, 7)],
)
def test_bound_forms(pattern: str, low: int, high: int | None) -> None:
    assert lex_all(pattern)[0] == QuantTok(low, high, 0, len(pattern))


def test_bound_values_are_not_range_checked_by_lexer() -> None:
    # Range checks (<=100, m<=n) belong to validation, after an atom is known.
    assert lex_all("{101,3}")[0] == QuantTok(101, 3, 0, 7)


@pytest.mark.parametrize(
    ("pattern", "span"),
    [
        ("{", (0, 1)),
        ("{,3}", (0, 2)),
        ("{x}", (0, 2)),
        ("{1", (0, 2)),
        ("{1,", (0, 3)),
        ("{1,2", (0, 4)),
        ("{1,2,3}", (0, 5)),
        ("{ 1}", (0, 2)),
        ("{-1}", (0, 2)),
    ],
)
def test_malformed_bound(pattern: str, span: tuple[int, int]) -> None:
    assert lex_error(pattern) == (Code.INVALID_BOUND, *span)


def test_dot_outside_class_is_set_inside_is_literal() -> None:
    assert lex_all(".")[0] == SetTok(DOT, 0, 1)
    assert lex_all("[.]")[1] == CharTok(ord("."), 1, 2)


@pytest.mark.parametrize(
    ("escape", "codes"),
    [
        ("\\d", DIGIT),
        ("\\w", WORD),
        ("\\s", SPACE),
        ("\\D", ALL_ASCII - DIGIT),
        ("\\W", ALL_ASCII - WORD),
        ("\\S", ALL_ASCII - SPACE),
    ],
)
def test_set_escapes_inside_and_outside_class(escape: str, codes: frozenset[int]) -> None:
    assert lex_all(escape)[0] == SetTok(codes, 0, 2)
    assert lex_all(f"[{escape}]")[1] == SetTok(codes, 1, 3)


@pytest.mark.parametrize(
    ("escape", "code"),
    [
        ("\\n", 10),
        ("\\r", 13),
        ("\\t", 9),
        ("\\x00", 0),
        ("\\x41", 0x41),
        ("\\x7f", 0x7F),
        ("\\x7F", 0x7F),
        ("\\x0a", 10),
        ("\\x2D", ord("-")),
    ],
)
def test_single_character_escapes(escape: str, code: int) -> None:
    assert lex_all(escape)[0] == CharTok(code, 0, len(escape))


@pytest.mark.parametrize("meta", list(".[](){}*+?|^$\\-"))
def test_escaped_metacharacters_are_literals_everywhere(meta: str) -> None:
    assert lex_all("\\" + meta)[0] == CharTok(ord(meta), 0, 2)
    assert lex_all("[\\" + meta + "]")[1] == CharTok(ord(meta), 1, 3)


def test_class_tokens_and_negation() -> None:
    assert lex_all("[^a-c]x") == [
        ClassOpenTok(True, 0, 2),
        CharTok(ord("a"), 2, 3),
        Punct(Kind.HYPHEN, 3, 4),
        CharTok(ord("c"), 4, 5),
        Punct(Kind.CLASS_CLOSE, 5, 6),
        CharTok(ord("x"), 6, 7),
        Punct(Kind.EOF, 7, 7),
    ]


def test_caret_negates_only_immediately_after_bracket() -> None:
    assert lex_all("[a^]")[:3] == [
        ClassOpenTok(False, 0, 1),
        CharTok(ord("a"), 1, 2),
        CharTok(ord("^"), 2, 3),
    ]
    assert lex_all("[^^]")[:2] == [ClassOpenTok(True, 0, 2), CharTok(ord("^"), 2, 3)]


def test_ordinary_metacharacters_are_literal_inside_class() -> None:
    tokens = lex_all("[.*+?(){}|$&]")
    chars = [t.code for t in tokens if isinstance(t, CharTok)]
    assert chars == [ord(c) for c in ".*+?(){}|$&"]


def test_space_is_literal() -> None:
    assert lex_all(" ")[0] == CharTok(32, 0, 1)


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("^", (Code.UNSUPPORTED_SYNTAX, 0, 1)),
        ("a$", (Code.UNSUPPORTED_SYNTAX, 1, 2)),
        ("(?:a)", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("(?=a)", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("(?i)a", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("]", (Code.SYNTAX_ERROR, 0, 1)),
        ("a}", (Code.SYNTAX_ERROR, 1, 2)),
        ("\\", (Code.SYNTAX_ERROR, 0, 1)),
        ("a\\", (Code.SYNTAX_ERROR, 1, 2)),
        ("\\b", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("\\B", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("\\A", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("\\z", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("\\Z", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("\\G", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("\\1", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("\\0", (Code.UNSUPPORTED_SYNTAX, 0, 2)),
        ("[\\b]", (Code.UNSUPPORTED_SYNTAX, 1, 3)),
        ("\\q", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("\\f", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("\\v", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("\\a", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("\\u0041", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("\\p", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("\\ ", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("\\/", (Code.UNKNOWN_ESCAPE, 0, 2)),
        ("[\\q]", (Code.UNKNOWN_ESCAPE, 1, 3)),
        ("\\x80", (Code.INVALID_ESCAPE, 0, 4)),
        ("\\xFF", (Code.INVALID_ESCAPE, 0, 4)),
        ("\\xZZ", (Code.INVALID_ESCAPE, 0, 4)),
        ("\\x4", (Code.INVALID_ESCAPE, 0, 3)),
        ("\\x", (Code.INVALID_ESCAPE, 0, 2)),
        ("\\x4g", (Code.INVALID_ESCAPE, 0, 4)),
        ("[a[]", (Code.SYNTAX_ERROR, 2, 3)),
        ("[abc", (Code.SYNTAX_ERROR, 0, 4)),
        ("[", (Code.SYNTAX_ERROR, 0, 1)),
        ("[^", (Code.SYNTAX_ERROR, 0, 2)),
    ],
)
def test_lexical_rejections(pattern: str, expected: tuple[Code, int, int]) -> None:
    assert lex_error(pattern) == expected
