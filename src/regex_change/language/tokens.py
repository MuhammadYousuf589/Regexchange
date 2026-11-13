"""Token types produced by the lexer. Spans are zero-based half-open ``[start, end)``."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Kind(Enum):
    LPAREN = "("
    RPAREN = ")"
    PIPE = "|"
    CLASS_CLOSE = "]"
    HYPHEN = "-"  # unescaped hyphen inside a class (range separator)
    EOF = "end of pattern"


@dataclass(frozen=True, slots=True)
class Punct:
    kind: Kind
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class CharTok:
    """One literal character (plain, escaped metacharacter, \\n \\r \\t or \\xHH)."""

    code: int
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class SetTok:
    """A predefined set: ``.`` outside a class, or \\d \\w \\s \\D \\W \\S anywhere."""

    codes: frozenset[int]
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class QuantTok:
    """Quantifier ``*`` ``+`` ``?`` ``{m}`` ``{m,n}`` ``{m,}``; bounds not yet validated."""

    min: int
    max: int | None
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class ClassOpenTok:
    """``[`` or ``[^``."""

    negated: bool
    start: int
    end: int


Token = Punct | CharTok | SetTok | QuantTok | ClassOpenTok
