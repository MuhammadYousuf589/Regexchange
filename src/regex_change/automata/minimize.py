"""DFA minimization by Hopcroft partition refinement (FR-005, NFR-003).

Input: a complete :class:`DFA` (or an already minimized :class:`MinimizedDFA`, so
minimization is idempotent). Output: :class:`MinimizationResult` holding the minimal
complete DFA, the before/after state counts and the source blocks.

Steps (all iterative, no recursion):

1. Reachability: states not reachable from ``start`` are dropped. ``build_dfa`` output is
   fully reachable; the step only matters for hand-built automata. ``before`` is the input
   ``num_states`` (the reported ``dfa_states`` metric), unreachable states included.
2. Hopcroft refinement over the input's *symbol classes* (not 128 codes). The initial
   partition is {accepting, rejecting}; the worklist holds splitter blocks and, after a
   split, receives the new part when the split block is already queued, otherwise the
   smaller part. Blocks are sets and a split moves only the touched (inside) members out,
   so a split costs ``O(|inside|)``, not ``O(|block|)``. Cost ``O(classes x states x log
   states)``: at most 128 x 2000 x 11
   predecessor visits. Each worklist pop and every ``_WORK_PER_CHECK`` predecessor visits
   read the deadline. Minimization never creates more states than the input has, so it
   admits no new count budget (only the shared request deadline applies).
3. Class coarsening: codes whose columns agree for every minimal state are merged, giving
   the coarsest partition of 0..127 for which the minimal transition function is
   constant. Ordered by smallest code.
4. Canonical numbering: breadth-first from the start block (id 0), expanding classes in
   ascending smallest-code order, numbering each block on first discovery.

Canonical identity: the minimal complete DFA of a language is unique up to renaming, and
steps 3-4 depend only on that automaton, so patterns with equal languages yield *equal*
``MinimizedDFA`` values (same classes, table, accepting set and sink).

Dead states: all states that cannot reach acceptance are equivalent and therefore merge
into one block. In the minimized DFA ``sink`` is that unique dead state (rejecting and
absorbing), or ``None`` when every state can reach acceptance. Unlike ``DFA.sink`` it
does not mean "empty NFA-state set"; source subsets are not carried over.

Source metadata: ``MinimizationResult.blocks[m]`` is the ascending tuple of original
(reachable) state ids merged into minimized state ``m``. It is kept beside the automaton,
never inside state identity, so it does not affect ``MinimizedDFA`` equality.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ..analysis.budget import Budget, Side, check_side
from .models import ASCII_SIZE, DFA, MinimizedDFA

__all__ = ["MinimizationResult", "minimize"]

#: Predecessor visits between two deadline reads inside one worklist pop.
_WORK_PER_CHECK = 4096


@dataclass(frozen=True, slots=True)
class MinimizationResult:
    """Outcome of :func:`minimize`.

    ``dfa`` is the input automaton, ``minimized`` the minimal canonical DFA, ``before``
    the input state count, ``after`` the minimized state count and ``blocks[m]`` the
    ascending original state ids merged into minimized state ``m``.
    """

    dfa: DFA | MinimizedDFA
    minimized: MinimizedDFA
    before: int
    after: int
    blocks: tuple[tuple[int, ...], ...]


def _reachable(table: tuple[tuple[int, ...], ...], start: int) -> list[int]:
    seen = [False] * len(table)
    seen[start] = True
    order = [start]
    queue = deque([start])
    while queue:
        for target in table[queue.popleft()]:
            if not seen[target]:
                seen[target] = True
                order.append(target)
                queue.append(target)
    return sorted(order)


def _refine(
    states: list[int],
    table: tuple[tuple[int, ...], ...],
    accepting: frozenset[int],
    class_count: int,
    budget: Budget,
    side: Side | None,
) -> tuple[list[int], list[set[int]]]:
    """Hopcroft refinement of ``states`` (reachable, closed under transitions).

    Returns ``(block_of, blocks)``: ``block_of[original_state]`` is a block id (``-1`` for
    unreachable states) and ``blocks[b]`` lists the members of block ``b``.
    """
    size = len(table)
    # inverse[c][t] = sources s with table[s][c] == t (restricted to reachable states).
    inverse: list[list[list[int]]] = [[[] for _ in range(size)] for _ in range(class_count)]
    for state in states:
        for index, target in enumerate(table[state]):
            inverse[index][target].append(state)
    budget.check_deadline(side)

    block_of = [-1] * size
    blocks: list[set[int]] = []
    finals = [s for s in states if s in accepting]
    others = [s for s in states if s not in accepting]
    for part in (finals, others):
        if part:
            for state in part:
                block_of[state] = len(blocks)
            blocks.append(set(part))

    in_work: list[bool] = [False] * len(blocks)
    work: list[int] = []
    if len(blocks) == 2:
        smaller = 0 if len(blocks[0]) <= len(blocks[1]) else 1
        work.append(smaller)
        in_work[smaller] = True

    pending = 0
    while work:
        budget.check_deadline(side)
        splitter_id = work.pop()
        in_work[splitter_id] = False
        splitter = sorted(blocks[splitter_id])  # fixed copy: blocks may split below
        for index in range(class_count):
            column = inverse[index]
            touched: dict[int, list[int]] = {}
            for target in splitter:
                sources = column[target]
                pending += len(sources)
                for source in sources:
                    touched.setdefault(block_of[source], []).append(source)
            if pending >= _WORK_PER_CHECK:
                pending = 0
                budget.check_deadline(side)
            for block_id in sorted(touched):
                inside = touched[block_id]
                members = blocks[block_id]
                if len(inside) == len(members):
                    continue
                # O(|inside|): move the touched members out; the rest stay in place.
                inside_set = set(inside)
                members -= inside_set
                new_id = len(blocks)
                blocks.append(inside_set)
                in_work.append(False)
                for state in inside:
                    block_of[state] = new_id
                if in_work[block_id]:
                    work.append(new_id)
                    in_work[new_id] = True
                else:
                    pick = block_id if len(members) <= len(inside_set) else new_id
                    work.append(pick)
                    in_work[pick] = True
    return block_of, blocks


def minimize(
    dfa: DFA | MinimizedDFA, budget: Budget, side: Side | None = None
) -> MinimizationResult:
    """Minimize ``dfa`` under the request ``budget`` deadline (see module docstring)."""
    if not isinstance(dfa, DFA | MinimizedDFA):
        raise TypeError("minimize expects a DFA or MinimizedDFA")
    side = check_side(side)
    budget.check_deadline(side)
    table = dfa.table
    class_count = len(dfa.classes)
    states = _reachable(table, dfa.start)
    block_of, blocks = _refine(states, table, dfa.accepting, class_count, budget, side)
    # Any member represents its block (members are equivalent); take the smallest id.
    representative = [min(block) for block in blocks]

    # Canonical BFS numbering over the input classes (ascending smallest code).
    start_block = block_of[dfa.start]
    number: dict[int, int] = {start_block: 0}
    order = [start_block]
    queue = deque([start_block])
    while queue:
        for target in table[representative[queue.popleft()]]:
            target_block = block_of[target]
            if target_block not in number:
                number[target_block] = len(order)
                order.append(target_block)
                queue.append(target_block)
    budget.check_deadline(side)

    rows = [tuple(number[block_of[t]] for t in table[representative[block]]) for block in order]
    # Coarsen classes: merge input classes whose minimal columns agree in every state.
    groups: dict[tuple[int, ...], list[int]] = {}
    for index in range(class_count):  # input classes are ordered by smallest code
        groups.setdefault(tuple(row[index] for row in rows), []).append(index)
    merged = [
        frozenset(code for index in members for code in dfa.classes[index])
        for members in groups.values()
    ]
    merged_columns = [members[0] for members in groups.values()]
    class_of = [0] * ASCII_SIZE
    for new_index, cls in enumerate(merged):
        for code in cls:
            class_of[code] = new_index
    new_table = tuple(tuple(row[c] for c in merged_columns) for row in rows)
    accepting = frozenset(
        i for i, block in enumerate(order) if representative[block] in dfa.accepting
    )

    # The unique dead state, if any: rejecting states that cannot reach acceptance.
    count = len(order)
    reverse: list[list[int]] = [[] for _ in range(count)]
    for source, row in enumerate(new_table):
        for target in set(row):
            reverse[target].append(source)
    alive = [False] * count
    stack = list(accepting)
    for state in stack:
        alive[state] = True
    while stack:
        for source in reverse[stack.pop()]:
            if not alive[source]:
                alive[source] = True
                stack.append(source)
    dead = [s for s in range(count) if not alive[s]]
    if len(dead) > 1:  # pragma: no cover - unreachable: dead states are all equivalent
        # Hopcroft merges every pair of equivalent states, and all states that cannot reach
        # acceptance are equivalent, so a second dead state would mean a refinement bug.
        raise RuntimeError("internal error: minimization left more than one dead state")

    minimized = MinimizedDFA(
        num_states=count,
        accepting=accepting,
        classes=tuple(merged),
        class_of=tuple(class_of),
        table=new_table,
        sink=dead[0] if dead else None,
    )
    budget.check_deadline(side)
    return MinimizationResult(
        dfa=dfa,
        minimized=minimized,
        before=dfa.num_states,
        after=count,
        blocks=tuple(tuple(sorted(blocks[block])) for block in order),
    )
