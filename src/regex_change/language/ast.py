"""Immutable AST for the ASCII full-match dialect (LANGUAGE_SPEC v1).

Every node is a frozen dataclass carrying a zero-based half-open source ``span``.
Literals, ``.``, escapes and bracket classes all become :class:`CharSet` nodes holding a
frozenset of ASCII codes 0..127, so later stages see one uniform "one character from this
set" atom. ``Group`` is kept (rather than dropped) so that group spans survive for
diagnostics, diagrams and the group-nesting-depth check (D-008); a group captures nothing.

Shape invariants (checked by :func:`regex_change.language.validation.validate`):
``Concat`` and ``Alternation`` have at least two children; ``Empty`` denotes epsilon;
``Repeat.max`` is ``None`` for an unbounded ``{m,}``/``*``/``+``.
"""

from __future__ import annotations

from dataclasses import dataclass

ASCII_SIZE = 128
LF = 10

ALL_ASCII: frozenset[int] = frozenset(range(ASCII_SIZE))
DOT: frozenset[int] = ALL_ASCII - {LF}
DIGIT: frozenset[int] = frozenset(range(ord("0"), ord("9") + 1))
WORD: frozenset[int] = (
    DIGIT
    | frozenset(range(ord("A"), ord("Z") + 1))
    | frozenset(range(ord("a"), ord("z") + 1))
    | {ord("_")}
)
# space, tab, LF, CR, form feed (12), vertical tab (11)
SPACE: frozenset[int] = frozenset({32, 9, 10, 13, 12, 11})


@dataclass(frozen=True, slots=True)
class Span:
    """Zero-based half-open source range ``[start, end)`` in pattern characters."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if not 0 <= self.start <= self.end:
            raise ValueError(f"invalid span [{self.start}, {self.end})")


@dataclass(frozen=True, slots=True)
class Empty:
    """Epsilon: matches only the empty string (empty pattern, group or alternative)."""

    span: Span


@dataclass(frozen=True, slots=True)
class CharSet:
    """Exactly one character whose ASCII code is in ``codes`` (may be empty: no match)."""

    codes: frozenset[int]
    span: Span


@dataclass(frozen=True, slots=True)
class Concat:
    """Sequence of two or more nodes."""

    children: tuple[Node, ...]
    span: Span


@dataclass(frozen=True, slots=True)
class Alternation:
    """Choice between two or more nodes."""

    children: tuple[Node, ...]
    span: Span


@dataclass(frozen=True, slots=True)
class Repeat:
    """``child`` repeated between ``min`` and ``max`` times (``max`` None = unbounded)."""

    child: Node
    min: int
    max: int | None
    span: Span


@dataclass(frozen=True, slots=True)
class Group:
    """Parenthesised sub-expression; grouping only, captures nothing."""

    child: Node
    span: Span


Node = Empty | CharSet | Concat | Alternation | Repeat | Group
