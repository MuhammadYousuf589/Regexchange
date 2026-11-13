"""Algorithm budgets enforced during allocation and expansion (FR-013 core, NFR-002).

LANGUAGE_SPEC "Hard initial budgets" and D-009:

- ``NFA_STATE_LIMIT`` = 5000 NFA states per side (per automaton build).
- ``DFA_STATE_LIMIT`` = 2000 DFA states per side; the materialized rejecting sink counts.
- ``PRODUCT_PAIR_LIMIT`` = 100000 visited product pairs (used by the comparison, T05).
- ``DEADLINE_SECONDS`` = 2.0 seconds of monotonic time for one whole request.

Trip rule (D-009): a limit of N allows N units; the attempt to create unit N+1 raises
:class:`BudgetExceeded` *before* that unit is allocated. The deadline trips when the elapsed
monotonic time is strictly greater than the deadline.

A :class:`Budget` is created once per request, so its deadline covers both compiles and
the comparison. Counters are per ``(kind, side)``: each builder reports its running total
for the automaton it is constructing, so "per side" means "per automaton build". Limits
may be *lowered* through the constructor (tests, tighter callers) but never raised above
the defaults: no request can raise a budget in v0.1.

Front-end limits (pattern length, group depth, repeat bound) are validation diagnostics,
not budgets (D-007). They are defined in ``language.validation`` and only re-exported
here (D-023), never redefined.

These are operational guardrails, not a formal memory-safety or performance proof.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Final, Literal, get_args

from ..language.validation import MAX_GROUP_DEPTH, MAX_PATTERN_LENGTH, MAX_REPEAT_BOUND

NFA_STATE_LIMIT: Final = 5000
DFA_STATE_LIMIT: Final = 2000
PRODUCT_PAIR_LIMIT: Final = 100000
DEADLINE_SECONDS: Final = 2.0

#: Counted allocations between two clock reads in :meth:`Budget.admit`.
DEADLINE_CHECK_INTERVAL: Final = 256

LimitKind = Literal["nfa_states", "dfa_states", "product_pairs", "deadline"]
CountedKind = Literal["nfa_states", "dfa_states", "product_pairs"]
Side = Literal["old", "new"]

_SIDES: Final = frozenset(get_args(Side))
_COUNTED: Final = frozenset(get_args(CountedKind))

_DESCRIPTIONS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "nfa_states": "NFA state budget",
        "dfa_states": "DFA state budget",
        "product_pairs": "product pair budget",
        "deadline": "time budget",
    }
)

__all__ = [
    "DEADLINE_CHECK_INTERVAL",
    "DEADLINE_SECONDS",
    "DFA_STATE_LIMIT",
    "MAX_GROUP_DEPTH",
    "MAX_PATTERN_LENGTH",
    "MAX_REPEAT_BOUND",
    "NFA_STATE_LIMIT",
    "PRODUCT_PAIR_LIMIT",
    "Budget",
    "BudgetExceeded",
    "CountedKind",
    "LimitKind",
    "Side",
    "check_side",
]


def check_side(side: object) -> Side | None:
    """Return ``side`` if it is ``None``, ``"old"`` or ``"new"``; otherwise ``ValueError``."""
    if side is None:
        return None
    if isinstance(side, str) and side in _SIDES:
        return side  # type: ignore[return-value]
    raise ValueError("side must be None, 'old' or 'new'")


class BudgetExceeded(Exception):
    """An algorithm budget was exhausted; callers report INCONCLUSIVE, never a verdict.

    ``kind`` is one of ``nfa_states``, ``dfa_states``, ``product_pairs`` or ``deadline``;
    ``limit`` is the configured limit (seconds for ``deadline``); ``side`` is ``"old"``,
    ``"new"`` or ``None``. ``message`` is built only from these fixed values, so it never
    echoes user input.
    """

    kind: LimitKind
    limit: int | float
    side: Side | None
    message: str

    def __init__(self, kind: LimitKind, limit: int | float, side: Side | None = None) -> None:
        if kind not in _DESCRIPTIONS:
            raise ValueError("unknown budget kind")
        side = check_side(side)
        unit = " seconds" if kind == "deadline" else ""
        where = f" while compiling the {side} pattern" if side is not None else ""
        message = f"{_DESCRIPTIONS[kind]} exceeded (limit {limit}{unit}){where}"
        super().__init__(message)
        self.kind = kind
        self.limit = limit
        self.side = side
        self.message = message


def _checked_limit(name: str, value: object, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an int")
    if value < 1:
        raise ValueError(f"{name} must be at least 1")
    if value > default:
        raise ValueError(f"{name} cannot exceed the default {default}")
    return value


def _clock_reading(value: object) -> float | None:
    """A finite clock reading as float, or ``None`` when the value is unusable."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        reading = float(value)
    except OverflowError:
        return None
    return reading if math.isfinite(reading) else None


def _checked_deadline(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("deadline_seconds must be a number")
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0.0:
        raise ValueError("deadline_seconds must be a positive finite number")
    if seconds > DEADLINE_SECONDS:
        raise ValueError(f"deadline_seconds cannot exceed the default {DEADLINE_SECONDS}")
    return seconds


class Budget:
    """Per-request budget: limits, a monotonic deadline and usage counters.

    The clock is read once at construction (request start). ``clock`` is injectable for
    tests and must be monotonic; it defaults to :func:`time.monotonic`. A constant clock is
    a legitimate fake (time never advances, so the deadline never trips).

    Immutability (SEC-M1): ``limits`` is a read-only mapping, ``deadline_seconds`` and
    ``start`` are read-only properties, and every attribute assignment after construction
    raises ``AttributeError`` except the internal admission counter and last clock reading.
    Usage counters are only reachable through :meth:`used`.

    Clock failures fail closed: the construction reading must be a finite ``int``/``float``
    (else ``ValueError``); later a non-numeric, NaN or infinite reading, or one earlier than
    the previous reading (a backwards clock), makes :meth:`elapsed` return ``math.inf`` so
    the deadline trips instead of silently never tripping.
    """

    __slots__ = ("_clock", "_deadline", "_last", "_limits", "_ops", "_sealed", "_start", "_usage")

    _MUTABLE_AFTER_INIT: Final = frozenset({"_ops", "_last"})

    def __init__(
        self,
        *,
        nfa_state_limit: int = NFA_STATE_LIMIT,
        dfa_state_limit: int = DFA_STATE_LIMIT,
        product_pair_limit: int = PRODUCT_PAIR_LIMIT,
        deadline_seconds: float = DEADLINE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        limits: dict[CountedKind, int] = {
            "nfa_states": _checked_limit("nfa_state_limit", nfa_state_limit, NFA_STATE_LIMIT),
            "dfa_states": _checked_limit("dfa_state_limit", dfa_state_limit, DFA_STATE_LIMIT),
            "product_pairs": _checked_limit(
                "product_pair_limit", product_pair_limit, PRODUCT_PAIR_LIMIT
            ),
        }
        deadline = _checked_deadline(deadline_seconds)
        if not callable(clock):
            raise ValueError("clock must be callable")
        start = _clock_reading(clock())
        if start is None:
            raise ValueError("clock must return a finite number")
        self._limits: Mapping[CountedKind, int] = MappingProxyType(limits)
        self._deadline = deadline
        self._clock = clock
        self._start = start
        self._last = start
        self._ops = 0
        self._usage: dict[tuple[CountedKind, Side | None], int] = {}
        self._sealed = True

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_sealed", False) and name not in self._MUTABLE_AFTER_INIT:
            raise AttributeError(f"Budget attribute {name!r} is read-only")
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"Budget attribute {name!r} cannot be deleted")

    @property
    def limits(self) -> Mapping[CountedKind, int]:
        """Read-only mapping of counted budget kind to limit."""
        return self._limits

    @property
    def deadline_seconds(self) -> float:
        """Deadline in seconds for the whole request."""
        return self._deadline

    @property
    def start(self) -> float:
        """Clock reading at construction."""
        return self._start

    def elapsed(self) -> float:
        """Seconds since construction; ``math.inf`` when the clock misbehaves (fail closed)."""
        now = _clock_reading(self._clock())
        if now is None or now < self._last:
            return math.inf
        self._last = now
        return now - self._start

    def check_deadline(self, side: Side | None = None) -> None:
        """Raise ``BudgetExceeded("deadline")`` when elapsed time exceeds the deadline."""
        side = check_side(side)
        if self.elapsed() > self._deadline:
            raise BudgetExceeded("deadline", self._deadline, side)

    def admit(self, kind: CountedKind, total: int, side: Side | None = None) -> None:
        """Admit a running total of ``total`` units of ``kind`` for ``side``.

        Builders call this *before* allocating unit number ``total``. Raises
        ``BudgetExceeded(kind)`` when ``total`` exceeds the limit (unit N+1 never exists).
        Every ``DEADLINE_CHECK_INTERVAL`` admissions the deadline is checked as well.
        """
        if kind not in _COUNTED:
            raise ValueError("unknown counted budget kind")
        side = check_side(side)
        limit = self._limits[kind]
        if total > limit:
            raise BudgetExceeded(kind, limit, side)
        key = (kind, side)
        if total > self._usage.get(key, 0):
            self._usage[key] = total
        self._ops += 1
        if self._ops % DEADLINE_CHECK_INTERVAL == 0:
            self.check_deadline(side)

    def used(self, kind: CountedKind, side: Side | None = None) -> int:
        """Largest admitted total of ``kind`` for ``side`` so far (0 if none)."""
        return self._usage.get((kind, side), 0)
