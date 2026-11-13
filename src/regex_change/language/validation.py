"""Diagnostics, front-end limits and AST validation (FR-002, D-007, D-008).

This module also hosts the :class:`Diagnostic`/:class:`PatternError` types so that the
lexer, parser and validator share one error vocabulary without an extra tiny module.

Limits (D-007: violations are validation diagnostics, never INCONCLUSIVE):
pattern length 256 characters (checked before lexing), group nesting depth 32 (D-008,
checked while parsing so recursion stays bounded) and repeat bound 100.

Defensive limits for :func:`validate` on hand-built ASTs. ``parse`` output never comes
near them: from 256 characters it yields well under 400 nodes, and its tree height is at
most about 4 per group level (Alternation, Concat, Repeat, Group), i.e. roughly 135.

- ``MAX_AST_NODES`` = 4 * 256 = 1024, counted as the size of the *expanded tree* (a
  subtree shared k times counts k times), so DAG sharing cannot smuggle an exponentially
  large expression past validation. Distinct objects visited are capped by the same value.
- ``MAX_AST_DEPTH`` = 256 levels of node nesting of any kind (Concat, Repeat, ...).
- ``MAX_CHAR_DIAGNOSTICS`` = 20 per-character diagnostics, then one summary record.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import NoReturn, TypeGuard, cast

from .ast import ASCII_SIZE, Alternation, CharSet, Concat, Empty, Group, Node, Repeat, Span

MAX_PATTERN_LENGTH = 256
MAX_GROUP_DEPTH = 32
MAX_REPEAT_BOUND = 100
MAX_AST_NODES = 4 * MAX_PATTERN_LENGTH
MAX_AST_DEPTH = 256
MAX_CHAR_DIAGNOSTICS = 20
_MAX_SHOWN_BOUND_DIGITS = 6


class Code(StrEnum):
    """Stable machine-readable diagnostic codes."""

    SYNTAX_ERROR = "syntax_error"
    UNSUPPORTED_SYNTAX = "unsupported_syntax"
    UNKNOWN_ESCAPE = "unknown_escape"
    INVALID_ESCAPE = "invalid_escape"
    INVALID_RANGE = "invalid_range"
    INVALID_BOUND = "invalid_bound"
    REPEAT_TOO_LARGE = "repeat_too_large"
    NON_ASCII = "non_ascii"
    CONTROL_CHAR = "control_char"
    PATTERN_TOO_LONG = "pattern_too_long"
    NESTING_TOO_DEEP = "nesting_too_deep"
    INVALID_AST = "invalid_ast"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """One problem in a pattern; span is zero-based half-open ``[start, end)``.

    ``side`` ("old"/"new") is filled in by callers that compare two patterns.
    """

    code: Code
    message: str
    start: int
    end: int
    side: str | None = None

    def with_side(self, side: str) -> Diagnostic:
        return replace(self, side=side)

    def to_dict(self) -> dict[str, object]:
        return {
            "code": str(self.code),
            "message": self.message,
            "side": self.side,
            "start": self.start,
            "end": self.end,
        }


class PatternError(ValueError):
    """Raised when a pattern is invalid or unsupported; carries one or more diagnostics."""

    def __init__(self, diagnostics: Sequence[Diagnostic]) -> None:
        if not diagnostics:
            raise ValueError("PatternError requires at least one diagnostic")
        self.diagnostics: tuple[Diagnostic, ...] = tuple(diagnostics)
        super().__init__(self.diagnostics[0].message)


def fail(code: Code, message: str, start: int, end: int) -> NoReturn:
    raise PatternError([Diagnostic(code, message, start, end)])


def describe_char(ch: str) -> str:
    """Render one character for a message without echoing raw control/non-ASCII text."""
    code = ord(ch)
    if 32 <= code <= 126:
        return f"'{ch}'"
    if code < ASCII_SIZE:
        return f"\\x{code:02X}"
    return f"U+{code:04X}"


def check_source(pattern: str) -> None:
    """Length limit first, then reject every non-ASCII or control character.

    The length diagnostic spans ``[256, 257)``: it marks where the excess begins and its
    size does not depend on how long the submitted input is. At most
    ``MAX_CHAR_DIAGNOSTICS`` character diagnostics are listed, followed by one summary
    diagnostic spanning the remaining offending characters.
    """
    length = len(pattern)
    if length > MAX_PATTERN_LENGTH:
        fail(
            Code.PATTERN_TOO_LONG,
            f"pattern has {length} characters; the limit is {MAX_PATTERN_LENGTH}",
            MAX_PATTERN_LENGTH,
            MAX_PATTERN_LENGTH + 1,
        )
    found: list[Diagnostic] = []
    for index, ch in enumerate(pattern):
        code = ord(ch)
        if code >= ASCII_SIZE:
            found.append(
                Diagnostic(
                    Code.NON_ASCII,
                    f"non-ASCII character {describe_char(ch)} is not supported",
                    index,
                    index + 1,
                )
            )
        elif code < 32 or code == 127:
            found.append(
                Diagnostic(
                    Code.CONTROL_CHAR,
                    f"control character {describe_char(ch)} must be written as an escape"
                    " such as \\t, \\n, \\r or \\xHH",
                    index,
                    index + 1,
                )
            )
    if len(found) > MAX_CHAR_DIAGNOSTICS:
        rest = found[MAX_CHAR_DIAGNOSTICS:]
        summary = Diagnostic(
            rest[0].code,
            f"{len(rest)} more invalid characters are not listed",
            rest[0].start,
            rest[-1].end,
        )
        found = [*found[:MAX_CHAR_DIAGNOSTICS], summary]
    if found:
        raise PatternError(found)


def _show_bound(value: int) -> str:
    text = str(value)
    return text if len(text) <= _MAX_SHOWN_BOUND_DIGITS else "with more than 6 digits"


def check_repeat_bounds(low: int, high: int | None, start: int, end: int) -> None:
    for value in (low, high):
        if value is not None and value > MAX_REPEAT_BOUND:
            fail(
                Code.REPEAT_TOO_LARGE,
                f"repeat bound {_show_bound(value)} exceeds the limit of {MAX_REPEAT_BOUND}",
                start,
                end,
            )
    if high is not None and low > high:
        fail(
            Code.INVALID_BOUND,
            f"repeat minimum {low} is greater than maximum {high}",
            start,
            end,
        )


def check_group_depth(depth: int, start: int, end: int) -> None:
    if depth > MAX_GROUP_DEPTH:
        fail(
            Code.NESTING_TOO_DEEP,
            f"groups are nested more than {MAX_GROUP_DEPTH} levels deep",
            start,
            end,
        )


_NODE_TYPES = (Empty, CharSet, Concat, Alternation, Repeat, Group)


def _is_int(value: object) -> bool:
    return type(value) is int  # excludes bool and int subclasses


def _valid_span(span: object) -> TypeGuard[Span]:
    return type(span) is Span and _is_int(span.start) and _is_int(span.end)


def _is_node(obj: object) -> TypeGuard[Node]:
    # Exact types only: subclasses could override fields with computed properties.
    return type(obj) in _NODE_TYPES


def _bad(message: str, span: object = None) -> NoReturn:
    if _valid_span(span):
        fail(Code.INVALID_AST, message, span.start, span.end)
    fail(Code.INVALID_AST, message, 0, 0)


def _children(node: Node) -> tuple[Node, ...]:
    if isinstance(node, Concat | Alternation):
        return node.children
    if isinstance(node, Repeat | Group):
        return (node.child,)
    return ()


def _check_local(obj: object, source_length: int | None) -> tuple[Node, ...]:
    """Check one node's own fields and child spans; return its children."""
    if not _is_node(obj):
        _bad(f"unknown AST node of type {type(obj).__name__}")
    span = obj.span
    if not _valid_span(span):
        _bad("node span must be a Span of integers")
    if source_length is not None and span.end > source_length:
        _bad("node span lies outside the pattern", span)
    if isinstance(obj, CharSet):
        if not isinstance(obj.codes, frozenset) or any(
            not _is_int(c) or not 0 <= c < ASCII_SIZE for c in obj.codes
        ):
            _bad("character set must be a frozenset of ASCII integer codes 0..127", span)
    elif isinstance(obj, Concat | Alternation):
        if not isinstance(obj.children, tuple) or len(obj.children) < 2:
            _bad("sequence or alternation needs a tuple of at least two children", span)
    elif isinstance(obj, Repeat):
        if not _is_int(obj.min) or not (obj.max is None or _is_int(obj.max)):
            _bad("repeat bounds must be integers (max may be None)", span)
        if obj.min < 0 or (obj.max is not None and obj.max < 0):
            _bad("negative repeat bound", span)
        check_repeat_bounds(obj.min, obj.max, span.start, span.end)
    children = _children(obj)
    for child in children:
        if not _is_node(child):
            _bad(f"unknown AST node of type {type(child).__name__}", span)
        inner = child.span
        if not _valid_span(inner):
            _bad("node span must be a Span of integers", span)
        if not span.start <= inner.start <= inner.end <= span.end:
            _bad("child span lies outside its parent span", span)
    return children


def validate(node: Node, source_length: int | None = None) -> None:
    """Check AST invariants and limits; raise :class:`PatternError` on the first problem.

    Iterative post-order walk. Each distinct object (by ``id``) is checked once and its
    expanded size, height and group depth are memoised, so a shared subtree costs O(1)
    after its first visit; cycles are reported as ``invalid_ast``. Limits enforced:
    ``MAX_AST_NODES`` (expanded size and distinct objects), ``MAX_AST_DEPTH`` (any node
    nesting) and ``MAX_GROUP_DEPTH`` (group nesting, ``nesting_too_deep``).
    """
    memo: dict[int, tuple[int, int, int]] = {}  # id -> (expanded size, height, groups)
    in_progress: set[int] = set()
    distinct = 0
    stack: list[tuple[object, bool]] = [(node, False)]
    while stack:
        obj, finished = stack.pop()
        key = id(obj)
        if not finished:
            if key in memo:
                continue
            if key in in_progress:
                _bad("AST contains a cycle", getattr(obj, "span", None))
            distinct += 1
            if distinct > MAX_AST_NODES:
                _bad(f"AST has more than {MAX_AST_NODES} nodes", getattr(obj, "span", None))
            children = _check_local(obj, source_length)
            in_progress.add(key)
            stack.append((obj, True))
            stack.extend((child, False) for child in reversed(children))
            continue
        obj = cast(Node, obj)  # type-checked by _check_local on the first visit
        stats = [memo[id(child)] for child in _children(obj)]
        size = 1 + sum(s for s, _, _ in stats)
        height = 1 + max((h for _, h, _ in stats), default=0)
        groups = max((g for _, _, g in stats), default=0) + (1 if isinstance(obj, Group) else 0)
        span = obj.span
        if size > MAX_AST_NODES:
            _bad(f"AST expands to more than {MAX_AST_NODES} nodes", span)
        if height > MAX_AST_DEPTH:
            _bad(f"AST is nested more than {MAX_AST_DEPTH} levels deep", span)
        check_group_depth(groups, span.start, span.end)
        in_progress.discard(key)
        memo[key] = (size, height, groups)
