"""Mode-aware, pull-based lexer for the ASCII full-match dialect.

The lexer tracks whether it is inside a bracket class because the special characters
differ there. Tokens are produced on demand, so the parser reports the earliest problem
by position (except source-level checks in :func:`validation.check_source`, which run
first). Input must already have passed :func:`validation.check_source` (printable ASCII
only); :func:`regex_change.language.parse` guarantees that.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import NoReturn

from .ast import ALL_ASCII, DIGIT, DOT, SPACE, WORD
from .tokens import CharTok, ClassOpenTok, Kind, Punct, QuantTok, SetTok, Token
from .validation import Code, describe_char, fail

# Backslash followed by one of these quotes it (LANGUAGE_SPEC: metacharacters and "-").
ESCAPABLE = frozenset(".[](){}*+?|^$\\-")
SINGLE_ESCAPES = MappingProxyType({"n": 10, "r": 13, "t": 9})
SET_ESCAPES: MappingProxyType[str, frozenset[int]] = MappingProxyType(
    {
        "d": DIGIT,
        "w": WORD,
        "s": SPACE,
        "D": ALL_ASCII - DIGIT,
        "W": ALL_ASCII - WORD,
        "S": ALL_ASCII - SPACE,
    }
)
ANCHOR_ESCAPES = frozenset("bBAzZG")
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
DECIMAL_DIGITS = frozenset("0123456789")
QUANTIFIERS: MappingProxyType[str, tuple[int, int | None]] = MappingProxyType(
    {"*": (0, None), "+": (1, None), "?": (0, 1)}
)
SIMPLE_PUNCT = MappingProxyType({"(": Kind.LPAREN, ")": Kind.RPAREN, "|": Kind.PIPE})


class Lexer:
    def __init__(self, pattern: str) -> None:
        self._p = pattern
        self._n = len(pattern)
        self._i = 0
        self._in_class = False
        self._class_start = 0

    def next_token(self) -> Token:
        if self._in_class:
            return self._class_token()
        return self._normal_token()

    # -- outside a class -------------------------------------------------------------
    def _normal_token(self) -> Token:
        p, i, n = self._p, self._i, self._n
        if i >= n:
            return Punct(Kind.EOF, n, n)
        c = p[i]
        if c == "\\":
            return self._escape()
        if c == "(" and i + 1 < n and p[i + 1] == "?":
            fail(
                Code.UNSUPPORTED_SYNTAX,
                "'(?' constructs (non-capturing groups, lookaround, inline flags) are not"
                " supported; plain '(...)' groups capture nothing",
                i,
                i + 2,
            )
        if c in SIMPLE_PUNCT:
            self._i = i + 1
            return Punct(SIMPLE_PUNCT[c], i, i + 1)
        if c in QUANTIFIERS:
            self._i = i + 1
            low, high = QUANTIFIERS[c]
            return QuantTok(low, high, i, i + 1)
        if c == "{":
            return self._bound()
        if c in "}]":
            fail(
                Code.SYNTAX_ERROR,
                f"unescaped {describe_char(c)} must be escaped as '\\{c}' to match it literally",
                i,
                i + 1,
            )
        if c in "^$":
            fail(
                Code.UNSUPPORTED_SYNTAX,
                f"anchor {describe_char(c)} is not supported: patterns always match the whole"
                f" string; write '\\{c}' to match it literally",
                i,
                i + 1,
            )
        if c == "[":
            self._in_class = True
            self._class_start = i
            if i + 1 < n and p[i + 1] == "^":
                self._i = i + 2
                return ClassOpenTok(True, i, i + 2)
            self._i = i + 1
            return ClassOpenTok(False, i, i + 1)
        self._i = i + 1
        if c == ".":
            return SetTok(DOT, i, i + 1)
        return CharTok(ord(c), i, i + 1)

    def _bound(self) -> QuantTok:
        """Lex ``{m}``, ``{m,n}`` or ``{m,}``; any other text after '{' is malformed."""
        p, start, n = self._p, self._i, self._n
        j = start + 1
        first_start = j
        while j < n and p[j] in DECIMAL_DIGITS:
            j += 1
        if j == first_start:
            self._malformed_bound(start, j)
        low = int(p[first_start:j])
        high: int | None = low
        if j < n and p[j] == ",":
            j += 1
            second_start = j
            while j < n and p[j] in DECIMAL_DIGITS:
                j += 1
            high = int(p[second_start:j]) if j > second_start else None
        if j >= n or p[j] != "}":
            self._malformed_bound(start, j)
        self._i = j + 1
        return QuantTok(low, high, start, j + 1)

    def _malformed_bound(self, start: int, bad: int) -> NoReturn:
        fail(
            Code.INVALID_BOUND,
            "malformed repetition bound: expected {m}, {m,n} or {m,} with decimal numbers;"
            " write '\\{' to match a literal brace",
            start,
            min(bad + 1, self._n),
        )

    # -- inside a class --------------------------------------------------------------
    def _class_token(self) -> Token:
        p, i, n = self._p, self._i, self._n
        if i >= n:
            fail(
                Code.SYNTAX_ERROR,
                "unterminated character class: missing ']'",
                self._class_start,
                n,
            )
        c = p[i]
        if c == "\\":
            return self._escape()
        if c == "]":
            self._in_class = False
            self._i = i + 1
            return Punct(Kind.CLASS_CLOSE, i, i + 1)
        if c == "-":
            self._i = i + 1
            return Punct(Kind.HYPHEN, i, i + 1)
        if c == "[":
            fail(
                Code.SYNTAX_ERROR,
                "unescaped '[' inside a character class must be escaped as '\\['",
                i,
                i + 1,
            )
        self._i = i + 1
        return CharTok(ord(c), i, i + 1)

    # -- escapes (same meaning inside and outside classes) ---------------------------
    def _escape(self) -> CharTok | SetTok:
        p, i, n = self._p, self._i, self._n
        if i + 1 >= n:
            fail(Code.SYNTAX_ERROR, "pattern ends with a dangling backslash", i, i + 1)
        c = p[i + 1]
        if c in ESCAPABLE:
            self._i = i + 2
            return CharTok(ord(c), i, i + 2)
        if c in SINGLE_ESCAPES:
            self._i = i + 2
            return CharTok(SINGLE_ESCAPES[c], i, i + 2)
        if c in SET_ESCAPES:
            self._i = i + 2
            return SetTok(SET_ESCAPES[c], i, i + 2)
        if c == "x":
            return self._hex_escape()
        if c in DECIMAL_DIGITS:
            fail(
                Code.UNSUPPORTED_SYNTAX,
                f"backreference or octal escape '\\{c}' is not supported",
                i,
                i + 2,
            )
        if c == "b" and self._in_class:
            fail(
                Code.UNSUPPORTED_SYNTAX,
                "'\\b' inside a class is not supported (the backspace escape is not in the"
                " dialect; write \\x08 for a backspace character)",
                i,
                i + 2,
            )
        if c in ANCHOR_ESCAPES:
            fail(
                Code.UNSUPPORTED_SYNTAX,
                f"anchor escape '\\{c}' is not supported",
                i,
                i + 2,
            )
        fail(
            Code.UNKNOWN_ESCAPE,
            f"unknown escape '\\{c}'; supported escapes are \\n \\r \\t \\xHH \\d \\w \\s"
            " \\D \\W \\S and a backslash before a metacharacter or '-'",
            i,
            i + 2,
        )

    def _hex_escape(self) -> CharTok:
        p, i, n = self._p, self._i, self._n
        digits = p[i + 2 : i + 4]
        if len(digits) != 2 or any(d not in HEX_DIGITS for d in digits):
            fail(
                Code.INVALID_ESCAPE,
                "malformed \\x escape: expected exactly two hex digits (\\x00 to \\x7F)",
                i,
                min(i + 4, n),
            )
        value = int(digits, 16)
        if value >= 128:
            fail(
                Code.INVALID_ESCAPE,
                f"\\x{digits} is outside ASCII; only \\x00 to \\x7F are allowed",
                i,
                i + 4,
            )
        self._i = i + 4
        return CharTok(value, i, i + 4)
