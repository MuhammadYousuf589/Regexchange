"""TRACE-01: prefix state sequences, empty input and input validation (FR-008)."""

from __future__ import annotations

import itertools
from collections.abc import Iterator

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from regex_change.analysis.budget import Budget
from regex_change.automata import (
    DFA,
    MAX_TRACE_LENGTH,
    MinimizedDFA,
    Trace,
    TraceInputError,
    accepts,
    check_trace_input,
    compile_pattern,
    joint_classes,
    minimize,
    trace,
    trace_pair,
)

PATTERNS = ["", "a", "a*", "(a|b)*abb", ".*", "\\x00\\n\\x7f", "a[^\\x00-\\x7f]", "[ab]{2,3}"]


def both(pattern: str) -> tuple[DFA, MinimizedDFA]:
    dfa = compile_pattern(pattern, Budget()).dfa
    return dfa, minimize(dfa, Budget()).minimized


def words(alphabet: str, max_len: int) -> list[str]:
    return ["".join(p) for n in range(max_len + 1) for p in itertools.product(alphabet, repeat=n)]


WORDS = words("ab\n\x00\x7f", 4)


@pytest.mark.parametrize("pattern", PATTERNS)
def test_empty_input_is_start_only(pattern: str) -> None:
    for automaton in both(pattern):
        result = trace(automaton, "")
        assert result == Trace((0,), automaton.is_accepting(0))
    assert trace(both("")[0], "").accepted is True
    assert trace(both("a")[0], "").accepted is False


@pytest.mark.parametrize("pattern", PATTERNS)
def test_prefix_sequence_matches_repeated_step(pattern: str) -> None:
    for automaton in both(pattern):
        for text in WORDS:
            result = trace(automaton, text)
            assert len(result.states) == len(text) + 1
            expected = [automaton.start]
            for char in text:
                expected.append(automaton.step(expected[-1], ord(char)))
            assert list(result.states) == expected
            assert result.accepted is automaton.is_accepting(expected[-1])


@pytest.mark.parametrize("pattern", PATTERNS)
def test_dfa_and_minimized_agree_on_acceptance(pattern: str) -> None:
    dfa, minimal = both(pattern)
    for text in WORDS:
        assert trace(dfa, text).accepted is trace(minimal, text).accepted, text


def test_trace_into_sink_stays_in_sink() -> None:
    dfa, minimal = both("ab")
    for automaton in (dfa, minimal):
        result = trace(automaton, "abba")
        sink = automaton.sink
        assert sink is not None
        assert result.states[3:] == (sink, sink)
        assert result.states[:3] != (sink, sink, sink)
        assert result.accepted is False
        assert trace(automaton, "ab").accepted is True


def test_controls_are_valid_input() -> None:
    dfa, minimal = both("\\x00\\n\\x7f")
    text = "\x00\n\x7f"
    for automaton in (dfa, minimal):
        result = trace(automaton, text)
        assert result.accepted is True
        assert len(result.states) == 4
    every_code = "".join(chr(c) for c in range(128))
    result = trace(both("[\\x00-\\x7f]*")[1], every_code)
    assert result.accepted is True
    assert len(result.states) == 129


def test_length_boundary() -> None:
    dfa, minimal = both("a*")
    assert MAX_TRACE_LENGTH == 4096
    for automaton in (dfa, minimal):
        result = trace(automaton, "a" * 4096)
        assert result.accepted is True
        assert len(result.states) == 4097
        with pytest.raises(TraceInputError) as info:
            trace(automaton, "a" * 4097)
        assert info.value.code == "trace_input_too_long"
        assert info.value.span == (4096, 4097)
        assert (info.value.start, info.value.end) == (4096, 4097)
        assert "4097" in info.value.message
        assert "4096" in info.value.message


def test_length_checked_before_characters() -> None:
    with pytest.raises(TraceInputError) as info:
        trace(both("a")[0], "é" * 5000)
    assert info.value.code == "trace_input_too_long"
    assert info.value.span == (4096, 4097)


@pytest.mark.parametrize(
    ("text", "index", "rendered"),
    [
        ("é", 0, "U+00E9"),
        ("ab\u0080cÿ", 2, "U+0080"),
        ("a" * 4095 + "\U0001f600", 4095, "U+1F600"),
        ("x\ud800", 1, "U+D800"),
    ],
)
def test_first_non_ascii_character_is_reported(text: str, index: int, rendered: str) -> None:
    with pytest.raises(TraceInputError) as info:
        trace(both("a*")[0], text)
    error = info.value
    assert isinstance(error, ValueError)
    assert error.code == "non_ascii_input"
    assert error.span == (index, index + 1)
    assert rendered in error.message
    assert str(error) == error.message
    assert error.message.isascii()
    assert text[index] not in error.message


@pytest.mark.parametrize("value", [None, b"a", 1, ["a"]])
def test_non_str_input_is_type_error(value: object) -> None:
    with pytest.raises(TypeError):
        trace(both("a")[0], value)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        trace_pair(both("a")[0], both("a")[1], value)  # type: ignore[arg-type]


def test_non_automaton_is_type_error() -> None:
    with pytest.raises(TypeError):
        trace("a", "a")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        trace_pair(both("a")[0], None, "a")  # type: ignore[arg-type]


def test_max_length_can_be_lowered_not_raised() -> None:
    dfa = both("a*")[0]
    assert trace(dfa, "aaa", max_length=3).accepted is True
    with pytest.raises(TraceInputError) as info:
        trace(dfa, "aaaa", max_length=3)
    assert info.value.span == (3, 4)
    assert trace(dfa, "", max_length=0).states == (0,)
    for bad in (4097, 10**9, -1):
        with pytest.raises(ValueError, match="max_length"):
            trace(dfa, "a", max_length=bad)
        with pytest.raises(ValueError, match="max_length"):
            trace_pair(dfa, dfa, "a", max_length=bad)
    # Non-int types, including bool and float, are type errors (SEC-5).
    for wrong in (True, False, 1.5, 4096.0, "10", None):
        with pytest.raises(TypeError, match="max_length"):
            trace(dfa, "a", max_length=wrong)  # type: ignore[arg-type]
        with pytest.raises(TypeError, match="max_length"):
            check_trace_input("a", max_length=wrong)  # type: ignore[arg-type]


class _LyingLength(str):
    """A str subclass whose ``__len__``/``__iter__`` hide its real content (SEC-1)."""

    def __len__(self) -> int:
        return 0

    def __iter__(self) -> Iterator[str]:
        return iter(())


class _LyingChars(str):
    """A str subclass that iterates non-ASCII characters it does not contain."""

    def __iter__(self) -> Iterator[str]:
        return iter("éé")


@pytest.mark.parametrize(
    "value", [_LyingLength("a" * 5000), _LyingChars("aa"), _LyingLength(""), _LyingChars("")]
)
def test_str_subclasses_are_rejected(value: str) -> None:
    dfa = both("a*")[0]
    with pytest.raises(TypeError, match="str"):
        trace(dfa, value)
    with pytest.raises(TypeError, match="str"):
        trace_pair(dfa, dfa, value)
    with pytest.raises(TypeError, match="str"):
        check_trace_input(value)
    # Converting to a plain str exposes the real content to the normal checks.
    plain = str.__str__(value)
    assert type(plain) is str
    if len(plain) > MAX_TRACE_LENGTH:
        with pytest.raises(TraceInputError):
            trace(dfa, plain)
    else:
        assert len(trace(dfa, plain).states) == len(plain) + 1


def test_check_trace_input_returns_text() -> None:
    assert check_trace_input("abc\x00") == "abc\x00"
    assert check_trace_input("") == ""


def test_trace_pair_traces_both_sides() -> None:
    old = both("a|b")[0]
    new = both("[ab]c?")[1]
    first, second = trace_pair(old, new, "ac")
    assert first == trace(old, "ac")
    assert second == trace(new, "ac")
    assert (first.accepted, second.accepted) == (False, True)
    empty = trace_pair(old, new, "")
    assert empty == (Trace((0,), False), Trace((0,), False))
    with pytest.raises(TraceInputError) as info:
        trace_pair(old, new, "aé")
    assert info.value.span == (1, 2)
    with pytest.raises(TraceInputError):
        trace_pair(old, new, "a" * 10, max_length=9)


def test_trace_is_immutable_and_deterministic() -> None:
    dfa = both("(a|b)*abb")[0]
    first = trace(dfa, "aabb")
    assert first == trace(dfa, "aabb")
    assert isinstance(first.states, tuple)
    with pytest.raises(AttributeError):
        first.accepted = False  # type: ignore[misc]


@settings(max_examples=200, deadline=None)
@given(st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=127), max_size=40))
def test_generated_ascii_inputs_agree_between_dfa_and_minimized(text: str) -> None:
    dfa, minimal = both("(a|b)*a(a|b)\\n?.")
    a, b = trace(dfa, text), trace(minimal, text)
    assert a.accepted is b.accepted
    assert len(a.states) == len(b.states) == len(text) + 1


def test_accepts_and_joint_classes_work_on_minimized() -> None:
    dfa, minimal = both("(a|b)*abb")
    for text in WORDS:
        assert accepts(minimal, text) is accepts(dfa, text)
    other = both("[ab]c?")[1]
    joint = joint_classes(minimal, other)
    assert sorted(code for cls in joint for code in cls) == list(range(128))
    assert [min(cls) for cls in joint] == sorted(min(cls) for cls in joint)
    for cls in joint:
        signatures = {(minimal.class_of[c], other.class_of[c]) for c in cls}
        assert len(signatures) == 1
