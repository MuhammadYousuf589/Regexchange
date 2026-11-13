"""Immutable automaton models (FR-003, FR-004, NFR-003).

NFA
    Thompson epsilon-NFA with integer states ``0..num_states-1``, one ``start`` and one
    ``accept`` state. ``epsilon[s]`` lists epsilon targets of ``s``; ``labeled[s]`` lists
    ``(codes, target)`` edges where ``codes`` is a non-empty frozenset of ASCII codes.
    An empty character set adds no edge (it matches nothing, D-020).

DFA
    Complete deterministic automaton over the alphabet 0..127. States are canonical
    integers ``0..num_states-1`` in breadth-first discovery order; ``start`` is always 0.
    Transitions are stored compactly over *symbol classes*: a partition of 0..127 into
    sets of codes that every NFA edge label treats identically, ordered by smallest code.
    ``table[state][class_index]`` is the target. The public :meth:`DFA.step`,
    :meth:`DFA.row` and :attr:`DFA.transitions` views are total for every code 0..127.

    Sink: missing transitions enter the explicit rejecting sink, which is the DFA state
    for the empty NFA-state set. Its id ``sink`` is its BFS discovery position (not a
    fixed number); ``sink`` is ``None`` only when no transition is missing. The sink is
    counted in ``num_states`` and in the DFA budget (D-009). It is rejecting and absorbing.
    ``subsets[state]`` keeps the NFA states each DFA state stands for (source metadata).

    Dead states (CR-5): ``sink`` identifies only the empty-subset state. The unminimized
    DFA may also contain *non-empty* dead states (subsets from which the NFA accept state
    is unreachable, e.g. after a prefix that only an empty character set could extend).
    They are rejecting and may be absorbing, but they are not ``sink``. Minimization (T04)
    and comparison (T05) must not assume ``sink`` is the only dead state.

Validation cost: ``__post_init__`` checks each distinct edge-label object once (subset test
against ``ALPHABET_SET``) and checks state ids with an inline loop, so validating a model
costs far less than building it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ..language.ast import ASCII_SIZE

__all__ = ["ALPHABET", "ALPHABET_SET", "ASCII_SIZE", "DFA", "NFA"]

ALPHABET: tuple[int, ...] = tuple(range(ASCII_SIZE))
ALPHABET_SET: frozenset[int] = frozenset(ALPHABET)


def _state_ok(value: object, count: int) -> bool:
    return type(value) is int and 0 <= value < count


def _ids_ok(values: Iterable[object], count: int) -> bool:
    """Every value is a plain ``int`` (not ``bool``) in ``0..count-1``."""
    for value in values:
        if type(value) is not int or not 0 <= value < count:
            return False
    return True


def _codes_ok(codes: object) -> bool:
    """A non-empty frozenset of plain ints within 0..127."""
    return (
        isinstance(codes, frozenset)
        and bool(codes)
        and codes <= ALPHABET_SET
        and _ids_ok(codes, ASCII_SIZE)
    )


@dataclass(frozen=True, slots=True)
class NFA:
    """Thompson epsilon-NFA (see module docstring)."""

    num_states: int
    start: int
    accept: int
    epsilon: tuple[tuple[int, ...], ...]
    labeled: tuple[tuple[tuple[frozenset[int], int], ...], ...]

    def __post_init__(self) -> None:
        n = self.num_states
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ValueError("NFA needs at least one state")
        if not (_state_ok(self.start, n) and _state_ok(self.accept, n)):
            raise ValueError("NFA start/accept out of range")
        if len(self.epsilon) != n or len(self.labeled) != n:
            raise ValueError("NFA edge tables must have one row per state")
        for row in self.epsilon:
            if not _ids_ok(row, n):
                raise ValueError("NFA epsilon target out of range")
        checked_labels: set[int] = set()  # ids of label objects already validated
        for edges in self.labeled:
            for codes, target in edges:
                if not _state_ok(target, n):
                    raise ValueError("NFA labeled target out of range")
                if id(codes) not in checked_labels:
                    if not _codes_ok(codes):
                        raise ValueError("NFA edge label must be a non-empty set of codes 0..127")
                    checked_labels.add(id(codes))

    @property
    def nfa_states(self) -> int:
        """State count, for metrics."""
        return self.num_states


@dataclass(frozen=True, slots=True)
class DFA:
    """Complete canonical DFA over 0..127 (see module docstring)."""

    num_states: int
    accepting: frozenset[int]
    classes: tuple[frozenset[int], ...]
    class_of: tuple[int, ...]
    table: tuple[tuple[int, ...], ...]
    sink: int | None
    subsets: tuple[frozenset[int], ...]
    start: int = 0

    def __post_init__(self) -> None:
        n = self.num_states
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ValueError("DFA needs at least one state")
        if self.start != 0:
            raise ValueError("canonical DFA start state is 0")
        if not isinstance(self.accepting, frozenset) or not _ids_ok(self.accepting, n):
            raise ValueError("DFA accepting state out of range")
        k = len(self.classes)
        if len(self.class_of) != ASCII_SIZE or not _ids_ok(self.class_of, k):
            raise ValueError("DFA class_of must map every code 0..127 to a class index")
        covered: set[int] = set()
        previous_min = -1
        for index, cls in enumerate(self.classes):
            if not _codes_ok(cls) or covered & cls:
                raise ValueError("DFA symbol classes must be disjoint non-empty ASCII sets")
            if min(cls) <= previous_min:
                raise ValueError("DFA symbol classes must be ordered by smallest code")
            previous_min = min(cls)
            covered |= cls
            if not all(self.class_of[c] == index for c in cls):
                raise ValueError("DFA class_of disagrees with classes")
        if covered != ALPHABET_SET:
            raise ValueError("DFA symbol classes must partition 0..127")
        if len(self.table) != n or len(self.subsets) != n:
            raise ValueError("DFA tables must have one row per state")
        for row in self.table:
            if len(row) != k or not _ids_ok(row, n):
                raise ValueError("DFA transition table must be total")
        if self.sink is not None:
            if not _state_ok(self.sink, n) or self.sink in self.accepting:
                raise ValueError("DFA sink must be a rejecting state")
            if self.subsets[self.sink]:
                raise ValueError("DFA sink must be the empty NFA-state set")
            if any(t != self.sink for t in self.table[self.sink]):
                raise ValueError("DFA sink must be absorbing")

    @property
    def dfa_states(self) -> int:
        """State count including the sink, for metrics."""
        return self.num_states

    def step(self, state: int, code: int) -> int:
        """Target of ``state`` on ASCII ``code`` (total: always a valid state)."""
        if not _state_ok(state, self.num_states):
            raise ValueError("state out of range")
        if not _state_ok(code, ASCII_SIZE):
            raise ValueError("code must be an ASCII code 0..127")
        return self.table[state][self.class_of[code]]

    def row(self, state: int) -> tuple[int, ...]:
        """Targets of ``state`` for every code 0..127, indexed by code."""
        if not _state_ok(state, self.num_states):
            raise ValueError("state out of range")
        targets = self.table[state]
        return tuple(targets[c] for c in self.class_of)

    @property
    def transitions(self) -> tuple[tuple[int, ...], ...]:
        """Full ``num_states x 128`` table indexed ``[state][code]`` (built on access)."""
        return tuple(self.row(s) for s in range(self.num_states))

    def is_accepting(self, state: int) -> bool:
        """Whether ``state`` is accepting."""
        if not _state_ok(state, self.num_states):
            raise ValueError("state out of range")
        return state in self.accepting
