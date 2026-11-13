"""Directional comparison of two patterns by product BFS (FR-006, FR-007, NFR-001/NFR-003).

Entry points::

    compare_patterns(old, new, *, budget=None) -> ComparisonReport
    analyze_patterns(old, new, *, budget=None) -> Analysis   # report + per-side automata

``analyze_patterns`` runs the same pipeline and additionally returns the per-side AST,
NFA, DFA and minimized DFA (``None`` for stages that never finished) for later consumers
such as case export (T06) and the HTTP layer (T07). ``compare_patterns`` returns exactly
``analyze_patterns(...).report``.

Pipeline (one :class:`Budget` per request covers everything, D-009):

1. Validate both patterns with ``parse``. If either is invalid, the diagnostics of *both*
   sides (tagged ``side="old"``/``"new"``) are raised as :class:`InvalidPatternsError`.
   Invalid syntax is an error, never a verdict, and does not depend on timing or budgets.
2. Per side: the ``compile_pattern`` sequence (deadline check, Thompson NFA, subset DFA)
   then ``minimize``. The steps are called individually, reusing the AST from step 1, so
   that the NFA size is still reported when the DFA build trips a limit.
3. Product breadth-first search over the two minimized DFAs (:func:`search_product`).

Any :class:`BudgetExceeded` (NFA/DFA states, product pairs, deadline) turns the result into
an INCONCLUSIVE report, not an exception: relation and booleans null, a fixed-text reason
(built from the limit kind, limit value and stage only, never from input) and partial
metrics. Stages that did not finish report ``null`` metrics.

Work outside the deadline (documented bound): after the search ends (or a limit trips),
graphs and the report are built without further deadline checks. Each graph is either
omitted immediately (more than 150 states) or built from at most 150 states x 128 symbol
classes (<= 19200 transitions grouped into edges, omitted above 1000 edges), so at most six
graphs cost a few hundred thousand simple steps. Witness length is bounded by the visited
pairs, hence by the product pair limit (100000 characters); JSON escaping can expand a
control character to six bytes (``\\u0000``), so one witness serializes to at most about
600 KB and a report to roughly 1.3 MB plus at most six graphs of <= 1000 edges each.

Witness order (D-010) and why the BFS yields it
-----------------------------------------------
Let ``least(P)`` be the shortlex-smallest string (shortest, then smallest by ASCII code
position by position) that drives the product from the start pair to pair ``P``.

- Codes inside one joint symbol class (``joint_classes``) move both DFAs identically, so
  expanding one representative per class loses nothing; the representative is the class's
  smallest code, which is the smallest code that could label that step.
- The start pair is examined before any expansion, so ``""`` is found first if it is a
  witness. Pairs are examined in discovery order; FIFO order plus ascending class order
  plus "first discovery wins as parent" makes discovery order equal to the shortlex order
  of ``least(P)``. Induction on depth: a pair ``Q`` first reached at depth ``d+1`` has
  ``least(Q) = least(P) + c`` minimizing over predecessors ``P`` at depth ``d`` and their
  codes ``c``; shortlex compares the length-``d`` prefix first and then ``c``, which is
  exactly the order in which the queue (already in shortlex order at depth ``d``) and the
  ascending classes generate discoveries. The reconstructed string of ``Q`` is ``least(Q)``.
- A direction's witnesses are all strings reaching a pair that satisfies it, so the
  shortlex-least witness is ``least`` of the *first discovered* satisfying pair.

Consequently a witness recorded before a limit trips is final: every pair whose ``least``
string precedes it has already been discovered and examined, so a later, larger search
could not produce a shorter or lexicographically smaller one. It is reported as complete
and verified (D-011) even when the other direction stays unresolved.

Pruning: a pair is skipped (not stored, not counted, not expanded) when no unresolved
direction can still be witnessed from it: ``added`` needs the new side able to reach
acceptance, ``removed`` needs the old side able to. In a minimized DFA the only state that
cannot reach acceptance is its ``sink`` (D-035), and the sink is absorbing, so every pair
reachable from a skipped pair is skipped as well; skipping therefore never changes which
pair is first discovered for a direction that is still being searched. In particular pairs
where both sides are dead are always skipped. The start pair is always examined.

``visited_pairs`` counts pairs admitted to the visited set (start pair included); the
product budget admits pair ``N`` and aborts on the attempt to admit pair ``N+1`` (D-009).
The search stops as soon as both directions have witnesses (``changed`` is then proved, so
the report is COMPLETE even though the product was not exhausted).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from ..automata import (
    DFA,
    MAX_TRACE_LENGTH,
    NFA,
    MinimizedDFA,
    build_dfa,
    build_nfa,
    joint_classes,
    minimize,
)
from ..language import (
    MAX_GROUP_DEPTH,
    MAX_PATTERN_LENGTH,
    MAX_REPEAT_BOUND,
    Diagnostic,
    Node,
    PatternError,
    parse,
)
from .budget import Budget, BudgetExceeded, Side
from .graphs import DIAGRAM_EDGE_LIMIT, DIAGRAM_STATE_LIMIT, graph_json
from .report import ComparisonReport, Direction, Metrics, SideMetrics

__all__ = [
    "Analysis",
    "InvalidPatternsError",
    "SearchResult",
    "SideAnalysis",
    "analyze_patterns",
    "compare_patterns",
    "search_product",
]

#: Dequeued pairs between two explicit deadline reads (admissions also read it).
_PAIRS_PER_DEADLINE_CHECK: Final = 256

_LIMIT_PHRASES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "nfa_states": "the NFA state budget",
        "dfa_states": "the DFA state budget",
        "product_pairs": "the product pair budget",
        "deadline": "the time budget",
    }
)


class InvalidPatternsError(Exception):
    """One or both patterns are invalid or unsupported (never a verdict).

    Deliberately *not* a ``ValueError``: internal faults elsewhere (for example malformed
    automata or budget arguments) raise plain ``ValueError``, and adapters must never map
    such a fault to "invalid pattern" (exit 2 / HTTP 422) by catching too broadly.

    ``diagnostics`` holds every diagnostic of the old pattern followed by every diagnostic
    of the new pattern, each tagged with its ``side``. CLI maps this to exit 2 (T06), HTTP
    to status 422 (T07).
    """

    def __init__(self, diagnostics: Sequence[Diagnostic]) -> None:
        if not diagnostics:
            raise ValueError("InvalidPatternsError requires at least one diagnostic")
        self.diagnostics: tuple[Diagnostic, ...] = tuple(diagnostics)
        super().__init__(f"invalid pattern ({len(self.diagnostics)} diagnostic(s))")


@dataclass(frozen=True, slots=True)
class SearchResult:
    """Outcome of :func:`search_product`.

    ``added``/``removed`` are ``None`` when that direction was not resolved (only possible
    when ``exceeded`` is set), otherwise a :class:`Direction` with ``complete`` true.
    """

    added: Direction | None
    removed: Direction | None
    visited_pairs: int
    exceeded: BudgetExceeded | None


def _reconstruct(key: int, parent: dict[int, int], via: dict[int, int]) -> str:
    codes: list[int] = []
    while key in via:
        codes.append(via[key])
        key = parent[key]
    codes.reverse()
    return "".join(map(chr, codes))


def search_product(old: MinimizedDFA, new: MinimizedDFA, budget: Budget) -> SearchResult:
    """Product BFS for the shortest, lexicographically first added and removed witnesses.

    Added = accepted by ``new`` and rejected by ``old``; removed = the converse. See the
    module docstring for the order proof, pruning rule and budget accounting.
    """
    classes = joint_classes(old, new)
    reps = [min(cls) for cls in classes]
    old_cols = [old.class_of[c] for c in reps]
    new_cols = [new.class_of[c] for c in reps]
    old_rows = [tuple(row[i] for i in old_cols) for row in old.table]
    new_rows = [tuple(row[i] for i in new_cols) for row in new.table]
    old_accepting, new_accepting = old.accepting, new.accepting
    old_dead, new_dead = old.sink, new.sink
    width = new.num_states

    added: str | None = None
    removed: str | None = None
    parent: dict[int, int] = {}
    via: dict[int, int] = {}
    seen: set[int] = set()

    def examine(o: int, n: int, key: int) -> None:
        nonlocal added, removed
        old_accepts = o in old_accepting
        new_accepts = n in new_accepting
        if new_accepts and not old_accepts and added is None:
            added = _reconstruct(key, parent, via)
        elif old_accepts and not new_accepts and removed is None:
            removed = _reconstruct(key, parent, via)

    def result(exceeded: BudgetExceeded | None) -> SearchResult:
        exhausted = exceeded is None
        return SearchResult(
            added=Direction(True, added) if added is not None or exhausted else None,
            removed=Direction(True, removed) if removed is not None or exhausted else None,
            visited_pairs=len(seen),
            exceeded=exceeded,
        )

    try:
        budget.check_deadline()
        start = old.start * width + new.start
        budget.admit("product_pairs", 1)
        seen.add(start)
        examine(old.start, new.start, start)
        queue = deque([start])
        dequeued = 0
        while queue and (added is None or removed is None):
            key = queue.popleft()
            dequeued += 1
            if dequeued % _PAIRS_PER_DEADLINE_CHECK == 0:
                budget.check_deadline()
            o_row = old_rows[key // width]
            n_row = new_rows[key % width]
            for index, rep in enumerate(reps):
                o, n = o_row[index], n_row[index]
                target = o * width + n
                if target in seen:
                    continue
                want_added = added is None and n != new_dead
                want_removed = removed is None and o != old_dead
                if not (want_added or want_removed):
                    continue  # pruned: no unresolved direction is reachable from here
                budget.admit("product_pairs", len(seen) + 1)
                seen.add(target)
                parent[target] = key
                via[target] = rep
                examine(o, n, target)
                if added is not None and removed is not None:
                    break
                queue.append(target)
    except BudgetExceeded as exc:
        return result(exc)
    return result(None)


@dataclass(frozen=True, slots=True)
class SideAnalysis:
    """Per-side pipeline products; ``None`` for stages that never finished."""

    ast: Node
    nfa: NFA | None
    dfa: DFA | None
    minimized: MinimizedDFA | None


@dataclass(frozen=True, slots=True)
class Analysis:
    """Result of :func:`analyze_patterns`: the report plus per-side automata."""

    report: ComparisonReport
    old: SideAnalysis
    new: SideAnalysis


@dataclass
class _Side:
    """Mutable per-side pipeline progress (internal)."""

    ast: Node
    nfa: NFA | None = None
    dfa: DFA | None = None
    minimized: MinimizedDFA | None = None

    def metrics(self) -> SideMetrics:
        return SideMetrics(
            nfa_states=self.nfa.num_states if self.nfa is not None else None,
            dfa_states=self.dfa.num_states if self.dfa is not None else None,
            minimized_states=self.minimized.num_states if self.minimized is not None else None,
        )

    def graphs(self) -> dict[str, object] | None:
        if self.nfa is None:
            return None
        return {
            "nfa": graph_json(self.nfa),
            "dfa": graph_json(self.dfa) if self.dfa is not None else None,
            "minimized": graph_json(self.minimized) if self.minimized is not None else None,
        }

    def frozen(self) -> SideAnalysis:
        return SideAnalysis(self.ast, self.nfa, self.dfa, self.minimized)


def _limits(budget: Budget) -> dict[str, object]:
    return {
        "pattern_length": MAX_PATTERN_LENGTH,
        "group_depth": MAX_GROUP_DEPTH,
        "repeat_bound": MAX_REPEAT_BOUND,
        "nfa_states": budget.limits["nfa_states"],
        "dfa_states": budget.limits["dfa_states"],
        "product_pairs": budget.limits["product_pairs"],
        "deadline_seconds": budget.deadline_seconds,
        "diagram_states": DIAGRAM_STATE_LIMIT,
        "diagram_edges": DIAGRAM_EDGE_LIMIT,
        "trace_length": MAX_TRACE_LENGTH,
    }


def _reason(exc: BudgetExceeded, stage: str, side: Side | None) -> str:
    """Fixed-text explanation from the limit kind/value and pipeline stage only."""
    phrase = _LIMIT_PHRASES[exc.kind]
    unit = " seconds" if exc.kind == "deadline" else ""
    where = f"{stage} of the {side} pattern" if side is not None else stage
    return (
        f"{phrase} (limit {exc.limit}{unit}) was exhausted during {where}; "
        "the comparison is inconclusive and no relation is claimed"
    )


def _validate(old: str, new: str) -> tuple[Node, Node]:
    """Parse both sides; raise every diagnostic of both sides together."""
    diagnostics: list[Diagnostic] = []
    trees: list[Node] = []
    for side, pattern in (("old", old), ("new", new)):
        try:
            trees.append(parse(pattern))
        except PatternError as exc:
            diagnostics.extend(d.with_side(side) for d in exc.diagnostics)
    if diagnostics:
        raise InvalidPatternsError(diagnostics)
    return trees[0], trees[1]


def compare_patterns(old: str, new: str, *, budget: Budget | None = None) -> ComparisonReport:
    """Compare ``old`` and ``new`` under one request budget (see module docstring).

    Raises ``TypeError`` for non-``str`` patterns or a non-``Budget`` budget and
    :class:`InvalidPatternsError` for invalid/unsupported syntax on either side.
    """
    return analyze_patterns(old, new, budget=budget).report


def analyze_patterns(old: str, new: str, *, budget: Budget | None = None) -> Analysis:
    """Run the comparison pipeline and keep the per-side products (see module docstring).

    Same errors as :func:`compare_patterns`.
    """
    if type(old) is not str or type(new) is not str:
        raise TypeError("patterns must be str")
    if budget is None:
        budget = Budget()
    elif not isinstance(budget, Budget):
        raise TypeError("budget must be a Budget")
    old_ast, new_ast = _validate(old, new)

    sides: dict[Side, _Side] = {"old": _Side(old_ast), "new": _Side(new_ast)}
    order: tuple[Side, ...] = ("old", "new")
    search: SearchResult | None = None
    exceeded: BudgetExceeded | None = None
    stage = "compilation"
    current: Side | None = None
    try:
        for side in order:
            current = side
            progress = sides[side]
            stage = "compilation"
            budget.check_deadline(side)
            progress.nfa = build_nfa(progress.ast, budget, side)
            progress.dfa = build_dfa(progress.nfa, budget, side)
            stage = "minimization"
            progress.minimized = minimize(progress.dfa, budget, side).minimized
        current = None
        stage = "the product search"
        old_min, new_min = sides["old"].minimized, sides["new"].minimized
        if old_min is None or new_min is None:  # pragma: no cover - set by the loop above
            raise RuntimeError("internal error: missing minimized automaton")
        search = search_product(old_min, new_min, budget)
        exceeded = search.exceeded
    except BudgetExceeded as exc:
        # Stages that finished keep their metrics; the tripped stage reports null.
        exceeded = exc

    metrics = Metrics(
        old=sides["old"].metrics(),
        new=sides["new"].metrics(),
        visited_pairs=search.visited_pairs if search is not None else 0,
        partial=exceeded is not None,
    )
    graphs = {"old": sides["old"].graphs(), "new": sides["new"].graphs()}
    limits = _limits(budget)
    elapsed = budget.elapsed()
    elapsed_ms = round(elapsed * 1000.0, 3) if elapsed != float("inf") else None

    added = search.added if search is not None else None
    removed = search.removed if search is not None else None
    if exceeded is None:
        if added is None or removed is None:  # pragma: no cover - exhaustive search resolves both
            raise RuntimeError("internal error: completed search left a direction unresolved")
        report = ComparisonReport.complete(
            added, removed, metrics, graphs=graphs, limits=limits, elapsed_ms=elapsed_ms
        )
        return Analysis(report, sides["old"].frozen(), sides["new"].frozen())
    # The search stops as soon as both witnesses exist, so a tripped limit always leaves
    # at least one direction unresolved: INCONCLUSIVE, keeping any verified witness.
    unknown = Direction(False, None)
    report = ComparisonReport.inconclusive(
        added if added is not None else unknown,
        removed if removed is not None else unknown,
        metrics,
        _reason(exceeded, stage, current),
        graphs=graphs,
        limits=limits,
        elapsed_ms=elapsed_ms,
    )
    return Analysis(report, sides["old"].frozen(), sides["new"].frozen())
