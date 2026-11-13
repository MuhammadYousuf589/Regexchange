"""Recursive-descent parser producing the immutable AST (LANGUAGE_SPEC grammar).

Recursion happens only through groups, and the group nesting depth is checked before
descending (D-008), so the Python stack depth is bounded by a small constant times 32.
Sequences, alternatives and classes are parsed iteratively.
"""

from __future__ import annotations

from typing import NoReturn

from .ast import ALL_ASCII, Alternation, CharSet, Concat, Empty, Group, Node, Repeat, Span
from .lexer import Lexer
from .tokens import CharTok, ClassOpenTok, Kind, Punct, QuantTok, SetTok, Token
from .validation import (
    Code,
    check_group_depth,
    check_repeat_bounds,
    check_source,
    describe_char,
    fail,
    validate,
)

_SEQUENCE_END = frozenset({Kind.PIPE, Kind.RPAREN, Kind.EOF})


def _is(tok: Token, kind: Kind) -> bool:
    return isinstance(tok, Punct) and tok.kind is kind


class _Parser:
    def __init__(self, pattern: str) -> None:
        self._lexer = Lexer(pattern)
        self._tok: Token = self._lexer.next_token()

    def _advance(self) -> Token:
        tok = self._tok
        self._tok = self._lexer.next_token()
        return tok

    def parse(self) -> Node:
        node = self._alternation(0)
        tok = self._tok
        if not _is(tok, Kind.EOF):
            # _alternation stops only at ')' or end of pattern.
            fail(Code.SYNTAX_ERROR, "unmatched ')'", tok.start, tok.end)
        return node

    def _alternation(self, depth: int) -> Node:
        alternatives = [self._sequence(depth)]
        while _is(self._tok, Kind.PIPE):
            self._advance()
            alternatives.append(self._sequence(depth))
        if len(alternatives) == 1:
            return alternatives[0]
        span = Span(alternatives[0].span.start, alternatives[-1].span.end)
        return Alternation(tuple(alternatives), span)

    def _sequence(self, depth: int) -> Node:
        start = self._tok.start
        items: list[Node] = []
        while not (isinstance(self._tok, Punct) and self._tok.kind in _SEQUENCE_END):
            items.append(self._repetition(depth))
        if not items:
            return Empty(Span(start, start))
        if len(items) == 1:
            return items[0]
        return Concat(tuple(items), Span(items[0].span.start, items[-1].span.end))

    def _repetition(self, depth: int) -> Node:
        tok = self._tok
        if isinstance(tok, QuantTok):
            fail(Code.SYNTAX_ERROR, "quantifier has nothing to repeat", tok.start, tok.end)
        atom = self._atom(depth)
        quant = self._tok
        if not isinstance(quant, QuantTok):
            return atom
        check_repeat_bounds(quant.min, quant.max, quant.start, quant.end)
        self._advance()
        nxt = self._tok
        if isinstance(nxt, QuantTok):
            fail(
                Code.UNSUPPORTED_SYNTAX,
                "stacked quantifiers (including lazy '?' and possessive '+' suffixes) are not"
                " supported; use a group such as (a*)? instead",
                nxt.start,
                nxt.end,
            )
        return Repeat(atom, quant.min, quant.max, Span(atom.span.start, quant.end))

    def _atom(self, depth: int) -> Node:
        tok = self._tok
        if isinstance(tok, CharTok):
            self._advance()
            return CharSet(frozenset({tok.code}), Span(tok.start, tok.end))
        if isinstance(tok, SetTok):
            self._advance()
            return CharSet(tok.codes, Span(tok.start, tok.end))
        if isinstance(tok, ClassOpenTok):
            return self._class(tok)
        if not _is(tok, Kind.LPAREN):  # pragma: no cover - lexer/sequence loop exclude this
            fail(Code.SYNTAX_ERROR, "unexpected token", tok.start, tok.end)
        check_group_depth(depth + 1, tok.start, tok.end)
        self._advance()
        inner = self._alternation(depth + 1)
        close = self._tok
        if not _is(close, Kind.RPAREN):
            fail(Code.SYNTAX_ERROR, "unmatched '(': missing ')'", tok.start, tok.end)
        self._advance()
        return Group(inner, Span(tok.start, close.end))

    def _class(self, open_tok: ClassOpenTok) -> CharSet:
        self._advance()
        codes: set[int] = set()
        members = 0
        while True:
            tok = self._tok
            if _is(tok, Kind.CLASS_CLOSE):
                break
            if isinstance(tok, CharTok):
                self._advance()
                if _is(self._tok, Kind.HYPHEN):
                    codes.update(self._range_rest(tok))
                else:
                    codes.add(tok.code)
            elif isinstance(tok, SetTok):
                self._advance()
                if _is(self._tok, Kind.HYPHEN):
                    fail(
                        Code.INVALID_RANGE,
                        "a set escape such as \\d cannot be a range endpoint",
                        tok.start,
                        self._tok.end,
                    )
                codes.update(tok.codes)
            else:  # unescaped hyphen not between two endpoints
                self._stray_hyphen(tok)
            members += 1
        close = self._tok
        if members == 0:
            fail(
                Code.SYNTAX_ERROR,
                "empty character class; write '\\]' to match a literal bracket",
                open_tok.start,
                close.end,
            )
        self._advance()
        result = ALL_ASCII - codes if open_tok.negated else frozenset(codes)
        return CharSet(result, Span(open_tok.start, close.end))

    def _range_rest(self, low: CharTok) -> range:
        hyphen = self._advance()
        high = self._tok
        if isinstance(high, SetTok):
            fail(
                Code.INVALID_RANGE,
                "a set escape such as \\d cannot be a range endpoint",
                low.start,
                high.end,
            )
        if not isinstance(high, CharTok):
            self._stray_hyphen(hyphen)
        if high.code < low.code:
            # Checked before advancing so a later lexical problem cannot pre-empt it.
            shown = f"{describe_char(chr(low.code))}-{describe_char(chr(high.code))}"
            fail(Code.INVALID_RANGE, f"descending range {shown}", low.start, high.end)
        self._advance()
        return range(low.code, high.code + 1)

    @staticmethod
    def _stray_hyphen(tok: Token) -> NoReturn:
        fail(
            Code.INVALID_RANGE,
            "unescaped '-' inside a class must separate two range endpoints;"
            " write '\\-' for a literal hyphen",
            tok.start,
            tok.end,
        )


def parse(pattern: str) -> Node:
    """Parse and validate ``pattern``; raise :class:`PatternError` if it is not accepted."""
    if type(pattern) is not str:  # str subclasses could override slicing/len semantics
        raise TypeError("pattern must be a str (subclasses are not accepted)")
    check_source(pattern)
    node = _Parser(pattern).parse()
    validate(node, len(pattern))
    return node
