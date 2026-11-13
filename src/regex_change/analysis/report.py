"""Structured comparison report and canonical JSON (FR-007, FR-014 schema part, NFR-003).

:class:`ComparisonReport` is an immutable value whose :meth:`ComparisonReport.to_dict`
returns exactly the ``ComparisonReport`` shape of ``docs/architecture/API.md``::

    schema_version "1.0", dialect "ascii-fullmatch-v1",
    status COMPLETE|INCONCLUSIVE, relation equivalent|expanded|narrowed|changed|null,
    equivalent, old_subset_new, new_subset_old (bool|null),
    added {complete, witness}, removed {complete, witness},
    metrics {old: {nfa_states, dfa_states, minimized_states}, new: {...},
             visited_pairs, partial},
    diagnostics [{code, message, side, start, end}], graphs {old, new}, limits, reason

Semantics of a direction (API.md): ``complete`` true with a string witness = a verified
shortest, lexicographically first witness; ``complete`` true with ``witness`` null = the
difference is proved empty; ``complete`` false (witness always null) = unknown. The empty
string ``""`` is a real witness and stays distinct from ``null`` in JSON.

Invariants enforced in ``__post_init__`` (so a report can never claim more than it knows):

- ``COMPLETE`` requires both directions complete; relation and booleans are then derived
  from the witnesses and must agree with them.
- ``INCONCLUSIVE`` requires relation and all three booleans to be ``None`` (D-011), a
  non-empty ``reason`` and ``metrics.partial`` true. A retained witness is allowed.

Determinism: the semantic payload contains no timing. ``elapsed_ms`` is stored beside it
and only appears when ``to_dict(include_elapsed=True)`` is requested. :func:`canonical_json`
serializes the semantic payload with sorted keys, compact separators and ``ensure_ascii``,
so the same inputs, configuration and version give byte-identical text, and every control
character in a witness is escaped by JSON (``"\\u0000"``, ``"\\n"``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final, Literal

from ..language import Diagnostic

__all__ = [
    "DIALECT",
    "SCHEMA_VERSION",
    "ComparisonReport",
    "Direction",
    "Metrics",
    "Relation",
    "SideMetrics",
    "Status",
    "TraceStatus",
    "canonical_dumps",
    "canonical_json",
    "diagnostic_dict",
    "invalid_payload",
    "trace_payload",
]

SCHEMA_VERSION: Final = "1.0"
DIALECT: Final = "ascii-fullmatch-v1"

Status = Literal["COMPLETE", "INCONCLUSIVE"]
TraceStatus = Literal["COMPLETE", "INCONCLUSIVE"]
Relation = Literal["equivalent", "expanded", "narrowed", "changed"]

#: JSON-like value used for graph and limit payloads.
JsonValue = object


@dataclass(frozen=True, slots=True)
class Direction:
    """One directional difference: ``added`` (new minus old) or ``removed`` (old minus new)."""

    complete: bool
    witness: str | None

    def __post_init__(self) -> None:
        if type(self.complete) is not bool:
            raise TypeError("complete must be a bool")
        if self.witness is not None and type(self.witness) is not str:
            raise TypeError("witness must be a str or None")
        if not self.complete and self.witness is not None:
            raise ValueError("an incomplete direction cannot carry a witness")
        if self.witness is not None and not self.witness.isascii():
            raise ValueError("witness must be ASCII")

    @property
    def proved_empty(self) -> bool:
        """The search exhausted the reachable product without a witness."""
        return self.complete and self.witness is None

    def to_dict(self) -> dict[str, object]:
        return {"complete": self.complete, "witness": self.witness}


@dataclass(frozen=True, slots=True)
class SideMetrics:
    """Per-side automaton sizes; ``None`` when that stage never finished."""

    nfa_states: int | None = None
    dfa_states: int | None = None
    minimized_states: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "nfa_states": self.nfa_states,
            "dfa_states": self.dfa_states,
            "minimized_states": self.minimized_states,
        }


@dataclass(frozen=True, slots=True)
class Metrics:
    """Sizes and search effort. ``partial`` is true when a limit cut the pipeline short."""

    old: SideMetrics
    new: SideMetrics
    visited_pairs: int
    partial: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "old": self.old.to_dict(),
            "new": self.new.to_dict(),
            "visited_pairs": self.visited_pairs,
            "partial": self.partial,
        }


def _derive(added: Direction, removed: Direction) -> tuple[Relation, bool, bool, bool]:
    """Relation and booleans for two complete directions."""
    added_empty = added.witness is None
    removed_empty = removed.witness is None
    relation: Relation
    if added_empty and removed_empty:
        relation = "equivalent"
    elif removed_empty:
        relation = "expanded"
    elif added_empty:
        relation = "narrowed"
    else:
        relation = "changed"
    return relation, added_empty and removed_empty, removed_empty, added_empty


def _freeze(value: JsonValue) -> JsonValue:
    """Deep read-only copy of a JSON-like payload (dicts -> mapping proxies, lists -> tuples)."""
    if isinstance(value, Mapping):
        return MappingProxyType({str(k): _freeze(v) for k, v in value.items()})
    if isinstance(value, list | tuple):
        return tuple(_freeze(v) for v in value)
    return value


def _thaw(value: JsonValue) -> JsonValue:
    """Plain ``dict``/``list`` copy of a frozen payload, for ``to_dict``."""
    if isinstance(value, Mapping):
        return {k: _thaw(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [_thaw(v) for v in value]
    return value


@dataclass(frozen=True, slots=True)
class ComparisonReport:
    """Outcome of one comparison (see module docstring for invariants)."""

    status: Status
    relation: Relation | None
    equivalent: bool | None
    old_subset_new: bool | None
    new_subset_old: bool | None
    added: Direction
    removed: Direction
    metrics: Metrics
    diagnostics: tuple[Diagnostic, ...] = ()
    graphs: Mapping[str, JsonValue] = field(default_factory=lambda: {"old": None, "new": None})
    limits: Mapping[str, JsonValue] = field(default_factory=dict)
    reason: str | None = None
    #: Wall-clock duration; never part of the semantic payload (NFR-003).
    elapsed_ms: float | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if self.status == "COMPLETE":
            if not (self.added.complete and self.removed.complete):
                raise ValueError("COMPLETE requires both directions to be complete")
            expected = _derive(self.added, self.removed)
            actual = (self.relation, self.equivalent, self.old_subset_new, self.new_subset_old)
            if actual != expected:
                raise ValueError("relation and booleans must follow from the witnesses")
            if self.reason is not None or self.metrics.partial:
                raise ValueError("COMPLETE reports carry no limit reason and no partial metrics")
        elif self.status == "INCONCLUSIVE":
            if (self.relation, self.equivalent, self.old_subset_new, self.new_subset_old) != (
                None,
                None,
                None,
                None,
            ):
                raise ValueError("INCONCLUSIVE reports leave relation and booleans null")
            if not self.reason or not self.reason.isascii():
                raise ValueError("INCONCLUSIVE reports need an ASCII reason")
            if not self.metrics.partial:
                raise ValueError("INCONCLUSIVE reports have partial metrics")
        else:
            raise ValueError("status must be COMPLETE or INCONCLUSIVE")
        if set(self.graphs) != {"old", "new"}:
            raise ValueError("graphs must have exactly the keys 'old' and 'new'")
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))
        object.__setattr__(self, "graphs", _freeze(self.graphs))
        object.__setattr__(self, "limits", _freeze(self.limits))

    @classmethod
    def complete(
        cls,
        added: Direction,
        removed: Direction,
        metrics: Metrics,
        *,
        graphs: Mapping[str, JsonValue] | None = None,
        limits: Mapping[str, JsonValue] | None = None,
        elapsed_ms: float | None = None,
    ) -> ComparisonReport:
        """A COMPLETE report whose relation and booleans are derived from the directions."""
        relation, equivalent, old_subset_new, new_subset_old = _derive(added, removed)
        return cls(
            status="COMPLETE",
            relation=relation,
            equivalent=equivalent,
            old_subset_new=old_subset_new,
            new_subset_old=new_subset_old,
            added=added,
            removed=removed,
            metrics=metrics,
            graphs=graphs if graphs is not None else {"old": None, "new": None},
            limits=limits if limits is not None else {},
            elapsed_ms=elapsed_ms,
        )

    @classmethod
    def inconclusive(
        cls,
        added: Direction,
        removed: Direction,
        metrics: Metrics,
        reason: str,
        *,
        graphs: Mapping[str, JsonValue] | None = None,
        limits: Mapping[str, JsonValue] | None = None,
        elapsed_ms: float | None = None,
    ) -> ComparisonReport:
        """An INCONCLUSIVE report: relation and booleans null, verified witnesses retained."""
        return cls(
            status="INCONCLUSIVE",
            relation=None,
            equivalent=None,
            old_subset_new=None,
            new_subset_old=None,
            added=added,
            removed=removed,
            metrics=metrics,
            graphs=graphs if graphs is not None else {"old": None, "new": None},
            limits=limits if limits is not None else {},
            reason=reason,
            elapsed_ms=elapsed_ms,
        )

    def to_dict(self, *, include_elapsed: bool = False) -> dict[str, object]:
        """API.md payload. ``elapsed_ms`` is added only when ``include_elapsed`` is true."""
        payload: dict[str, object] = {
            "schema_version": SCHEMA_VERSION,
            "dialect": DIALECT,
            "status": self.status,
            "relation": self.relation,
            "equivalent": self.equivalent,
            "old_subset_new": self.old_subset_new,
            "new_subset_old": self.new_subset_old,
            "added": self.added.to_dict(),
            "removed": self.removed.to_dict(),
            "metrics": self.metrics.to_dict(),
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "graphs": _thaw(self.graphs),
            "limits": _thaw(self.limits),
            "reason": self.reason,
        }
        if include_elapsed:
            payload["elapsed_ms"] = self.elapsed_ms
        return payload


def canonical_json(report: ComparisonReport) -> str:
    """Deterministic ASCII JSON of the semantic payload (no elapsed time), NFR-003."""
    return json.dumps(
        report.to_dict(),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


# --------------------------------------------------------------------------- shared payloads
#
# Added for T06 so the CLI and the HTTP layer (T07) emit byte-identical shapes:
#
# - INVALID error object: ``{"schema_version": "1.0", "dialect": "ascii-fullmatch-v1",
#   "status": "INVALID", "diagnostics": [{code, message, side, start, end}, ...]}`` with
#   zero-based half-open spans and at least one diagnostic.
# - trace result: ``{"schema_version", "dialect", "status": "COMPLETE"|"INCONCLUSIVE",
#   "pattern_valid": true, "accepted": bool|null, "states": [int, ...]|null,
#   "input_length": int, "reason": str|null}``. COMPLETE: ``accepted`` bool, ``states``
#   has ``input_length + 1`` ints, ``reason`` null. INCONCLUSIVE: ``accepted`` and
#   ``states`` null, ``reason`` a non-empty ASCII string.

_DIAGNOSTIC_KEYS: Final = ("code", "message", "side", "start", "end")


def canonical_dumps(payload: object) -> str:
    """Canonical JSON text of any payload, with exactly the options of :func:`canonical_json`."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def diagnostic_dict(
    code: str, message: str, side: str | None, start: int, end: int
) -> dict[str, object]:
    """A diagnostic record (same keys as ``Diagnostic.to_dict``) for non-pattern problems,
    for example a rejected trace input (``side="input"``)."""
    if type(code) is not str or type(message) is not str:
        raise TypeError("code and message must be str")
    if side is not None and type(side) is not str:
        raise TypeError("side must be a str or None")
    if type(start) is not int or type(end) is not int or not 0 <= start <= end:
        raise ValueError("span must satisfy 0 <= start <= end")
    if not (code + message + (side or "")).isascii():
        raise ValueError("diagnostic text must be ASCII")
    return {"code": code, "message": message, "side": side, "start": start, "end": end}


def invalid_payload(diagnostics: Sequence[Diagnostic | Mapping[str, object]]) -> dict[str, object]:
    """The INVALID error object for one or more diagnostics (see the comment above)."""
    items: list[dict[str, object]] = []
    for item in diagnostics:
        if isinstance(item, Diagnostic):
            items.append(item.to_dict())
        elif isinstance(item, Mapping) and tuple(sorted(item)) == tuple(sorted(_DIAGNOSTIC_KEYS)):
            items.append({key: item[key] for key in _DIAGNOSTIC_KEYS})
        else:
            raise ValueError("each diagnostic needs exactly code, message, side, start, end")
    if not items:
        raise ValueError("an INVALID payload needs at least one diagnostic")
    return {
        "schema_version": SCHEMA_VERSION,
        "dialect": DIALECT,
        "status": "INVALID",
        "diagnostics": items,
    }


def trace_payload(
    *,
    status: TraceStatus,
    accepted: bool | None,
    states: Sequence[int] | None,
    input_length: int,
    reason: str | None,
) -> dict[str, object]:
    """The trace result object (see the comment above); invariants are enforced."""
    if type(input_length) is not int or input_length < 0:
        raise ValueError("input_length must be a non-negative int")
    if status == "COMPLETE":
        if type(accepted) is not bool or reason is not None or states is None:
            raise ValueError("COMPLETE trace needs accepted bool, states and no reason")
        state_list = list(states)
        if len(state_list) != input_length + 1 or any(type(s) is not int for s in state_list):
            raise ValueError("COMPLETE trace needs input_length + 1 int states")
        return {
            "schema_version": SCHEMA_VERSION,
            "dialect": DIALECT,
            "status": "COMPLETE",
            "pattern_valid": True,
            "accepted": accepted,
            "states": state_list,
            "input_length": input_length,
            "reason": None,
        }
    if status == "INCONCLUSIVE":
        if accepted is not None or states is not None:
            raise ValueError("INCONCLUSIVE trace leaves accepted and states null")
        if type(reason) is not str or not reason or not reason.isascii():
            raise ValueError("INCONCLUSIVE trace needs a non-empty ASCII reason")
        return {
            "schema_version": SCHEMA_VERSION,
            "dialect": DIALECT,
            "status": "INCONCLUSIVE",
            "pattern_valid": True,
            "accepted": None,
            "states": None,
            "input_length": input_length,
            "reason": reason,
        }
    raise ValueError("status must be COMPLETE or INCONCLUSIVE")
