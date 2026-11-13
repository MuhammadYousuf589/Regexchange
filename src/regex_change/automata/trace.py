"""Input tracing through a complete DFA (FR-008, NFR-003).

``trace(automaton, text)`` returns one state per prefix of ``text``: ``states[0]`` is the
start state (empty prefix) and ``states[i]`` is the state after the first ``i``
characters, so ``len(states) == len(text) + 1``. ``accepted`` is whether the final state
accepts (full-match semantics). Parameters are typed with the :class:`Automaton` protocol,
but at run time only :class:`DFA` and :class:`MinimizedDFA` (validated models) are accepted
(``TypeError`` otherwise).

Input rules (LANGUAGE_SPEC "Hard initial budgets", D-026 style spans):

- ``text`` must be exactly ``str`` (``TypeError`` otherwise, including ``str`` subclasses,
  whose ``__len__``/``__iter__`` could misreport the length cap, SEC-1).
- ``max_length`` must be a plain ``int`` (``TypeError`` for other types, including ``bool``
  and ``float``) in ``0..4096`` (``ValueError`` otherwise); it can lower the cap only.
- Length is checked first: more than ``max_length`` (default and maximum 4096) characters
  raises ``TraceInputError("trace_input_too_long")`` spanning ``[max_length,
  max_length + 1)``, independent of how long the input is.
- Then the first character above code 127 raises ``TraceInputError("non_ascii_input")``
  spanning that character. Every ASCII code 0..127, controls included, is valid input.

Messages are built only from counts and ``U+XXXX`` code points, so they never echo raw
input characters. D-014: one pattern per call; :func:`trace_pair` traces both sides of a
comparison after validating the text once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from .models import ASCII_SIZE, DFA, Automaton, MinimizedDFA

__all__ = [
    "MAX_TRACE_LENGTH",
    "Trace",
    "TraceInputCode",
    "TraceInputError",
    "check_trace_input",
    "trace",
    "trace_pair",
]

MAX_TRACE_LENGTH: Final = 4096

TraceInputCode = Literal["trace_input_too_long", "non_ascii_input"]


class TraceInputError(ValueError):
    """Trace input rejected; ``code`` names the rule, ``start``/``end`` a zero-based span."""

    code: TraceInputCode
    start: int
    end: int
    message: str

    def __init__(self, code: TraceInputCode, message: str, start: int, end: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.start = start
        self.end = end

    @property
    def span(self) -> tuple[int, int]:
        """Zero-based half-open ``(start, end)`` of the offending position."""
        return (self.start, self.end)


@dataclass(frozen=True, slots=True)
class Trace:
    """State per prefix (``len(text) + 1`` entries, start first) and final acceptance."""

    states: tuple[int, ...]
    accepted: bool


def _checked_max_length(max_length: object) -> int:
    if type(max_length) is not int:
        raise TypeError("max_length must be an int")
    if max_length < 0:
        raise ValueError("max_length must not be negative")
    if max_length > MAX_TRACE_LENGTH:
        raise ValueError(f"max_length cannot exceed {MAX_TRACE_LENGTH}")
    return max_length


def check_trace_input(text: object, *, max_length: int = MAX_TRACE_LENGTH) -> str:
    """Validate ``text`` as trace input and return it (see module docstring)."""
    limit = _checked_max_length(max_length)
    if type(text) is not str:
        raise TypeError("trace input must be a str (subclasses are not accepted)")
    length = len(text)
    if length > limit:
        raise TraceInputError(
            "trace_input_too_long",
            f"trace input has {length} characters; the limit is {limit}",
            limit,
            limit + 1,
        )
    for index, char in enumerate(text):
        code = ord(char)
        if code >= ASCII_SIZE:
            raise TraceInputError(
                "non_ascii_input",
                f"non-ASCII character U+{code:04X} at position {index} is not supported",
                index,
                index + 1,
            )
    return text


def _check_automaton(automaton: object) -> Automaton:
    if not isinstance(automaton, DFA | MinimizedDFA):
        raise TypeError("trace expects a DFA or MinimizedDFA")
    return automaton


def _run(automaton: Automaton, text: str) -> Trace:
    table, class_of = automaton.table, automaton.class_of
    state = automaton.start
    states = [state]
    for char in text:
        state = table[state][class_of[ord(char)]]
        states.append(state)
    return Trace(tuple(states), state in automaton.accepting)


def trace(automaton: Automaton, text: str, *, max_length: int = MAX_TRACE_LENGTH) -> Trace:
    """Trace ``text`` through ``automaton``: one state per prefix plus final acceptance."""
    checked = _check_automaton(automaton)
    return _run(checked, check_trace_input(text, max_length=max_length))


def trace_pair(
    old: Automaton,
    new: Automaton,
    text: str,
    *,
    max_length: int = MAX_TRACE_LENGTH,
) -> tuple[Trace, Trace]:
    """Trace ``text`` through both automata (FR-008), validating the input once."""
    first = _check_automaton(old)
    second = _check_automaton(new)
    checked = check_trace_input(text, max_length=max_length)
    return _run(first, checked), _run(second, checked)
