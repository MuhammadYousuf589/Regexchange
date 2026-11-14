"""LANG-02: limits, non-ASCII/control rejection, AST validation and diagnostics shape."""

from __future__ import annotations

import time

import pytest

from regex_change.language import (
    MAX_AST_DEPTH,
    MAX_AST_NODES,
    MAX_CHAR_DIAGNOSTICS,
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
    Span,
    parse,
    validate,
)


def diagnostics_of(pattern: str) -> tuple[Diagnostic, ...]:
    with pytest.raises(PatternError) as info:
        parse(pattern)
    return info.value.diagnostics


def test_limits_match_language_spec() -> None:
    assert (MAX_PATTERN_LENGTH, MAX_GROUP_DEPTH, MAX_REPEAT_BOUND) == (256, 32, 100)
    assert (MAX_AST_NODES, MAX_AST_DEPTH, MAX_CHAR_DIAGNOSTICS) == (1024, 256, 20)


# -- pattern length (checked before lexing) ------------------------------------------


def test_length_exactly_256_is_accepted() -> None:
    node = parse("a" * 256)
    assert isinstance(node, Concat)
    assert len(node.children) == 256


def test_length_257_is_rejected() -> None:
    (diag,) = diagnostics_of("a" * 257)
    assert (diag.code, diag.start, diag.end) == (Code.PATTERN_TOO_LONG, 256, 257)


def test_length_is_checked_before_lexing() -> None:
    # Content that would otherwise be a syntax or non-ASCII error is not examined.
    (diag,) = diagnostics_of("(" * 200 + "\u00e9" * 100)
    assert diag.code is Code.PATTERN_TOO_LONG


def test_very_long_input_is_rejected_cheaply() -> None:
    # SEC-L3: the span is clamped to [256, 257) whatever the input size.
    (diag,) = diagnostics_of("a" * 100_000)
    assert (diag.code, diag.start, diag.end) == (Code.PATTERN_TOO_LONG, 256, 257)
    assert "100000 characters" in diag.message


# -- group nesting depth (D-008) -----------------------------------------------------


def nested(depth: int) -> str:
    return "(" * depth + "a" + ")" * depth


def test_depth_exactly_32_is_accepted() -> None:
    node: Node = parse(nested(32))
    levels = 0
    while isinstance(node, Group):
        levels += 1
        node = node.child
    assert levels == 32
    assert isinstance(node, CharSet)


def test_depth_33_is_rejected_at_the_33rd_paren() -> None:
    (diag,) = diagnostics_of(nested(33))
    assert (diag.code, diag.start, diag.end) == (Code.NESTING_TOO_DEEP, 32, 33)


def test_sibling_groups_do_not_add_depth() -> None:
    parse("(a)" * 80)
    parse("(" * 32 + "a" + ")" * 32 + "(" * 32 + "b" + ")" * 32)


@pytest.mark.parametrize("pattern", ["(" * 256, "(" * 128 + ")" * 128, "((a|" * 64])
def test_deep_nesting_never_raises_recursion_error(pattern: str) -> None:
    (diag,) = diagnostics_of(pattern)
    assert diag.code is Code.NESTING_TOO_DEEP


# -- characters ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pattern", "code", "index"),
    [
        ("\u00e9", Code.NON_ASCII, 0),
        ("ab\u00e9", Code.NON_ASCII, 2),
        ("[\u00e9]", Code.NON_ASCII, 1),
        ("\U0001f600", Code.NON_ASCII, 0),
        ("\ud800", Code.NON_ASCII, 0),
        ("a\tb", Code.CONTROL_CHAR, 1),
        ("\n", Code.CONTROL_CHAR, 0),
        ("\x00", Code.CONTROL_CHAR, 0),
        ("\x1f", Code.CONTROL_CHAR, 0),
        ("\x7f", Code.CONTROL_CHAR, 0),
        ("[\t]", Code.CONTROL_CHAR, 1),
        ("\\\t", Code.CONTROL_CHAR, 1),
    ],
)
def test_invalid_characters(pattern: str, code: Code, index: int) -> None:
    (diag,) = diagnostics_of(pattern)
    assert (diag.code, diag.start, diag.end) == (code, index, index + 1)


def test_every_invalid_character_is_reported_in_order() -> None:
    diags = diagnostics_of("\u00e9a\tb\x7f")
    assert [(d.code, d.start) for d in diags] == [
        (Code.NON_ASCII, 0),
        (Code.CONTROL_CHAR, 2),
        (Code.CONTROL_CHAR, 4),
    ]


def test_character_scan_precedes_syntax_errors() -> None:
    (diag,) = diagnostics_of("(\u00e9")
    assert diag.code is Code.NON_ASCII


@pytest.mark.parametrize("pattern", ["a\tb", "\x00", "\x1b[31m", "\x7f", "\u00e9", "\u202e"])
def test_messages_never_echo_raw_control_or_non_ascii(pattern: str) -> None:
    for diag in diagnostics_of(pattern):
        assert all(32 <= ord(ch) <= 126 for ch in diag.message), diag.message


def test_message_describes_characters_safely() -> None:
    assert "\\x09" in diagnostics_of("\t")[0].message
    assert "U+00E9" in diagnostics_of("\u00e9")[0].message


def test_all_printable_ascii_messages_are_printable() -> None:
    # Every single printable character either parses or yields a printable message.
    for code in range(32, 127):
        for pattern in (chr(code), "\\" + chr(code), "[" + chr(code) + "]"):
            try:
                parse(pattern)
            except PatternError as exc:
                for diag in exc.diagnostics:
                    assert all(32 <= ord(ch) <= 126 for ch in diag.message)


# -- diagnostic records --------------------------------------------------------------


def test_diagnostic_to_dict_and_side() -> None:
    (diag,) = diagnostics_of("a{3,2}")
    assert diag.to_dict() == {
        "code": "invalid_bound",
        "message": "repeat minimum 3 is greater than maximum 2",
        "side": None,
        "start": 1,
        "end": 6,
    }
    old = diag.with_side("old")
    assert old.side == "old"
    assert old.to_dict()["side"] == "old"
    assert diag.side is None  # immutable original


def test_codes_are_stable_strings() -> None:
    assert {c.value for c in Code} == {
        "syntax_error",
        "unsupported_syntax",
        "unknown_escape",
        "invalid_escape",
        "invalid_range",
        "invalid_bound",
        "repeat_too_large",
        "non_ascii",
        "control_char",
        "pattern_too_long",
        "nesting_too_deep",
        "invalid_ast",
    }


def test_pattern_error_requires_diagnostics() -> None:
    with pytest.raises(ValueError, match="at least one"):
        PatternError([])


def test_pattern_error_is_value_error_with_first_message() -> None:
    error = PatternError([Diagnostic(Code.SYNTAX_ERROR, "first", 0, 1)])
    assert isinstance(error, ValueError)
    assert str(error) == "first"


def test_span_rejects_invalid_ranges() -> None:
    with pytest.raises(ValueError, match="invalid span"):
        Span(3, 2)
    with pytest.raises(ValueError, match="invalid span"):
        Span(-1, 0)


# -- validate() on hand-built ASTs ---------------------------------------------------

A = CharSet(frozenset({97}), Span(0, 1))


def validate_error(node: Node, source_length: int | None = None) -> Code:
    with pytest.raises(PatternError) as info:
        validate(node, source_length)
    return info.value.diagnostics[0].code


def test_validate_accepts_parser_output() -> None:
    validate(parse("(a|b)*[^c]{2,5}()"))


def chain(levels: int) -> Node:
    node: Node = A
    for _ in range(levels):
        node = Repeat(node, 0, 1, Span(0, 1))
    return node


def test_validate_depth_limit_counts_every_node_kind() -> None:
    validate(chain(MAX_AST_DEPTH - 1))  # MAX_AST_DEPTH levels including the leaf
    with pytest.raises(PatternError) as info:
        validate(chain(MAX_AST_DEPTH))
    assert info.value.diagnostics[0].code is Code.INVALID_AST
    assert "nested more than 256" in info.value.diagnostics[0].message


def test_validate_rejects_huge_chain_without_recursion() -> None:
    # 5000 distinct nodes: stopped by the distinct-node cap before any deep work.
    node: Node = A
    for _ in range(5000):
        node = Concat((node, A), Span(0, 1))
    assert validate_error(node) is Code.INVALID_AST


def test_validate_counts_expanded_size_of_shared_subtrees() -> None:
    # 512 copies of the same leaf: 1 distinct leaf, expanded size 513 -> accepted.
    validate(Concat((A,) * 512, Span(0, 1)))
    # Expanded size 1025 > 1024 -> rejected even though only 2 objects are distinct.
    with pytest.raises(PatternError) as info:
        validate(Concat((A,) * 1024, Span(0, 1)))
    assert "expands to more than 1024" in info.value.diagnostics[0].message


def test_validate_exponential_dag_returns_quickly() -> None:
    # 60 levels of x -> Concat((x, x)) denote a tree with ~2**61 nodes but only 61
    # distinct objects; validation must reject it after visiting each object once.
    node: Node = A
    for _ in range(60):
        node = Concat((node, node), Span(0, 1))
    started = time.perf_counter()
    with pytest.raises(PatternError) as info:
        validate(node)
    # AUDIT-9: measured well under 1 ms idle (visits 61 objects); 10 s only catches an
    # exponential tree walk (2**61 nodes), which can never finish.
    assert time.perf_counter() - started < 10.0
    assert info.value.diagnostics[0].code is Code.INVALID_AST
    assert "expands to more than" in info.value.diagnostics[0].message


def test_validate_rejects_cycles() -> None:
    group = Group(A, Span(0, 1))
    object.__setattr__(group, "child", group)  # deliberately corrupt a frozen node
    assert validate_error(group) is Code.INVALID_AST


def test_parser_output_is_far_below_ast_limits() -> None:
    for pattern in ["(|)*" * 64, "|" * 256, "()" * 128, "((((a|b)*c)+)?)" * 17, nested(32)]:
        validate(parse(pattern))


@pytest.mark.parametrize(
    ("node", "code"),
    [
        (CharSet(frozenset({128}), Span(0, 1)), Code.INVALID_AST),
        (CharSet(frozenset({True}), Span(0, 1)), Code.INVALID_AST),
        (CharSet(frozenset({97.0}), Span(0, 1)), Code.INVALID_AST),  # type: ignore[arg-type]
        (CharSet({97}, Span(0, 1)), Code.INVALID_AST),  # type: ignore[arg-type]
        (Concat([A, A], Span(0, 1)), Code.INVALID_AST),  # type: ignore[arg-type]
        (Repeat(A, True, None, Span(0, 2)), Code.INVALID_AST),
        (Repeat(A, 0, False, Span(0, 2)), Code.INVALID_AST),
        (Repeat(A, 0, "3", Span(0, 2)), Code.INVALID_AST),  # type: ignore[arg-type]
        (Group(A, (0, 1)), Code.INVALID_AST),  # type: ignore[arg-type]
        (Group(Empty(Span(5, 5)), Span(0, 2)), Code.INVALID_AST),
        (Concat((A, CharSet(frozenset({98}), Span(1, 2))), Span(0, 1)), Code.INVALID_AST),
        (Group("a", Span(0, 1)), Code.INVALID_AST),  # type: ignore[arg-type]
        (Group(Empty((0, 0)), Span(0, 1)), Code.INVALID_AST),  # type: ignore[arg-type]
        (Repeat(A, 999999999, None, Span(0, 2)), Code.REPEAT_TOO_LARGE),
        (CharSet(frozenset({-1}), Span(0, 1)), Code.INVALID_AST),
        (Concat((A,), Span(0, 1)), Code.INVALID_AST),
        (Alternation((), Span(0, 0)), Code.INVALID_AST),
        (Repeat(A, -1, None, Span(0, 2)), Code.INVALID_AST),
        (Repeat(A, 0, -1, Span(0, 2)), Code.INVALID_AST),
        (Repeat(A, 101, None, Span(0, 2)), Code.REPEAT_TOO_LARGE),
        (Repeat(A, 0, 101, Span(0, 2)), Code.REPEAT_TOO_LARGE),
        (Repeat(A, 3, 2, Span(0, 2)), Code.INVALID_BOUND),
        (Concat((A, Repeat(A, 5, 4, Span(0, 1))), Span(0, 1)), Code.INVALID_BOUND),
    ],
)
def test_validate_rejects_invalid_nodes(node: Node, code: Code) -> None:
    assert validate_error(node) is code


def test_validate_checks_group_depth() -> None:
    node: Node = Empty(Span(0, 0))
    for _ in range(MAX_GROUP_DEPTH):
        node = Group(node, Span(0, 0))
    validate(node)
    assert validate_error(Group(node, Span(0, 0))) is Code.NESTING_TOO_DEEP


def test_validate_checks_spans_against_source_length() -> None:
    validate(A, 1)
    assert validate_error(A, 0) is Code.INVALID_AST


def test_validate_rejects_unknown_node_type() -> None:
    class Bogus:
        span = Span(0, 0)

    with pytest.raises(PatternError) as info:
        validate(Bogus())  # type: ignore[arg-type]
    assert info.value.diagnostics[0].code is Code.INVALID_AST


def test_validate_rejects_node_subclasses_and_non_nodes() -> None:
    class SneakySet(CharSet):
        __slots__ = ()

    assert validate_error(SneakySet(frozenset({97}), Span(0, 1))) is Code.INVALID_AST
    with pytest.raises(PatternError) as info:
        validate(None)  # type: ignore[arg-type]
    assert (info.value.diagnostics[0].start, info.value.diagnostics[0].end) == (0, 0)


# -- SEC-L1: bounded character diagnostics -------------------------------------------


def test_character_diagnostics_are_capped_with_summary() -> None:
    diags = diagnostics_of("\u00e9" * 256)
    assert len(diags) == MAX_CHAR_DIAGNOSTICS + 1 == 21
    assert [d.start for d in diags[:20]] == list(range(20))
    summary = diags[-1]
    assert summary.code is Code.NON_ASCII
    assert (summary.start, summary.end) == (20, 256)
    assert summary.message == "236 more invalid characters are not listed"


def test_exactly_twenty_invalid_characters_have_no_summary() -> None:
    diags = diagnostics_of("\t" * 20)
    assert len(diags) == 20
    assert all(d.code is Code.CONTROL_CHAR for d in diags)


# -- SEC-L2: huge bounds are not echoed ------------------------------------------------


def test_huge_repeat_bound_is_not_echoed() -> None:
    (diag,) = diagnostics_of("a{" + "9" * 200 + "}")
    assert diag.code is Code.REPEAT_TOO_LARGE
    assert "999" not in diag.message
    assert len(diag.message) < 80
    (diag,) = diagnostics_of("a{999999}")
    assert "999999" in diag.message


# -- SEC-L6: exact str only ------------------------------------------------------------


def test_str_subclass_is_rejected() -> None:
    class Sneaky(str):
        __slots__ = ()

    with pytest.raises(TypeError, match="subclasses"):
        parse(Sneaky("a"))
