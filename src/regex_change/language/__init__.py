"""Language front end: lexer, parser, AST and validation (FR-001, FR-002).

Public entry point::

    parse(pattern: str) -> Node      # raises PatternError(diagnostics) when rejected
    validate(node, source_length=None) -> None

Every rejection is a :class:`PatternError` whose ``diagnostics`` tuple holds
:class:`Diagnostic` records ``{code, message, side, start, end}`` with zero-based
half-open spans. ``side`` is ``None`` here; comparison callers set it with ``with_side``.
Messages never contain raw control or non-ASCII characters.

Processing order: length limit -> non-ASCII/control scan (reports every offending
character) -> lexing/parsing (first problem by position) -> AST validation.

Stable diagnostic codes:

- ``syntax_error``: malformed structure: unmatched ``(`` or ``)``, stray ``]`` or ``}``,
  quantifier with nothing to repeat, empty class ``[]``/``[^]``, unterminated class,
  unescaped ``[`` inside a class, dangling trailing backslash.
- ``unsupported_syntax``: known regex features outside the dialect: ``^``/``$`` anchors,
  ``(?...)`` constructs, ``\\b \\B \\A \\z \\Z \\G``, backreferences/octal ``\\0``-``\\9``,
  stacked quantifiers (``a*?``, ``a++``, ``a{2}{3}``, ``a?*``).
- ``unknown_escape``: any other backslash escape not in the dialect (e.g. ``\\q``, ``\\f``).
- ``invalid_escape``: malformed ``\\x`` (needs two hex digits) or ``\\x80``-``\\xFF``.
- ``invalid_range``: descending class range, set escape used as range endpoint,
  unescaped ``-`` that does not separate two endpoints (``[a-]``, ``[-a]``, ``[a-b-c]``).
- ``invalid_bound``: malformed ``{...}`` quantifier (``a{``, ``a{,3}``, ``a{x}``) or m > n.
- ``repeat_too_large``: a repeat bound above 100.
- ``non_ascii``: a character with code point above 127.
- ``control_char``: a raw ASCII control character (0-31) or DEL (127) in the pattern.
- ``pattern_too_long``: more than 256 characters.
- ``nesting_too_deep``: group nesting deeper than 32.
- ``invalid_ast``: structural invariant violation in a hand-built AST passed to
  ``validate`` (wrong node/field types, bad spans, cycles, expanded size above 1024
  nodes or nesting above 256 levels); never produced by ``parse`` for any input.

Why a stray ``{`` is ``invalid_bound`` but a stray ``}`` is ``syntax_error``: an
unescaped ``{`` always starts a repetition bound in this dialect (it is never a
literal), so text after it that does not form ``{m}``, ``{m,n}`` or ``{m,}`` is a
malformed bound. A ``}`` reached on its own cannot belong to any bound (a well-formed
bound consumes its ``}``), so it is just an unescaped metacharacter: a syntax error.

``\\b`` is reported as ``unsupported_syntax`` both outside a class (word-boundary
anchor) and inside one (backspace escape), with a message specific to each case.
Character diagnostics are capped at 20 plus one summary record; ``pattern_too_long``
always spans ``[256, 257)``.
"""

from .ast import (
    ALL_ASCII,
    DIGIT,
    DOT,
    SPACE,
    WORD,
    Alternation,
    CharSet,
    Concat,
    Empty,
    Group,
    Node,
    Repeat,
    Span,
)
from .parser import parse
from .validation import (
    MAX_AST_DEPTH,
    MAX_AST_NODES,
    MAX_CHAR_DIAGNOSTICS,
    MAX_GROUP_DEPTH,
    MAX_PATTERN_LENGTH,
    MAX_REPEAT_BOUND,
    Code,
    Diagnostic,
    PatternError,
    validate,
)

__all__ = [
    "ALL_ASCII",
    "DIGIT",
    "DOT",
    "MAX_AST_DEPTH",
    "MAX_AST_NODES",
    "MAX_CHAR_DIAGNOSTICS",
    "MAX_GROUP_DEPTH",
    "MAX_PATTERN_LENGTH",
    "MAX_REPEAT_BOUND",
    "SPACE",
    "WORD",
    "Alternation",
    "CharSet",
    "Code",
    "Concat",
    "Diagnostic",
    "Empty",
    "Group",
    "Node",
    "PatternError",
    "Repeat",
    "Span",
    "parse",
    "validate",
]
