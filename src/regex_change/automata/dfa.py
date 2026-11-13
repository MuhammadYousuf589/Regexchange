"""Subset-construction DFA with complete rejecting-sink semantics (FR-004, FR-013, NFR-003).

Symbol classes: the alphabet 0..127 is partitioned into the coarsest classes that every
NFA edge label either fully contains or fully avoids (codes no label mentions share one
class). Classes are ordered by their smallest code. Construction then costs
``O(states x classes)`` subset moves instead of ``x 128``.

Canonical ids: breadth-first search from ``closure({start})`` (id 0), expanding classes in
ascending smallest-code order and numbering each new subset on first discovery. Because a
class is a set of codes with identical moves, the first class that reaches a subset holds
the smallest code that reaches it, so ids equal those of a per-code BFS in ascending code
order 0..127. Ids depend only on the NFA, which is deterministic for a given AST.

Sink: the empty NFA-state set is the rejecting sink. It is materialized (and counted
against the DFA budget, D-009) only when some transition would otherwise be missing, and
its id is its BFS discovery position (``DFA.sink``).

Budget: each new DFA state is admitted before it is created, so creating state
``limit + 1`` raises ``BudgetExceeded("dfa_states")``. The deadline is checked on entry,
at the top of every worklist iteration (before the moves of a subset are gathered), before
every subset closure (one closure can touch thousands of NFA states), and once more after
the finished model has been validated.
"""

from __future__ import annotations

from collections import deque

from ..analysis.budget import Budget, Side, check_side
from .models import ALPHABET, ASCII_SIZE, DFA, NFA, Automaton
from .nfa import closure_of_valid

__all__ = ["accepts", "build_dfa", "joint_classes", "symbol_classes"]


def symbol_classes(nfa: NFA) -> tuple[frozenset[int], ...]:
    """Coarsest partition of 0..127 respecting every edge label, ordered by smallest code."""
    labels = {codes for edges in nfa.labeled for codes, _ in edges}
    blocks: list[frozenset[int]] = [frozenset(ALPHABET)]
    for label in sorted(labels, key=sorted):
        refined: list[frozenset[int]] = []
        for block in blocks:
            inside = block & label
            if inside and inside != block:
                refined.append(inside)
                refined.append(block - inside)
            else:
                refined.append(block)
        blocks = refined
    return tuple(sorted(blocks, key=min))


def build_dfa(nfa: NFA, budget: Budget, side: Side | None = None) -> DFA:
    """Determinize ``nfa`` by subset construction under ``budget`` (see module docstring)."""
    side = check_side(side)
    budget.check_deadline(side)
    classes = symbol_classes(nfa)
    class_of = [0] * ASCII_SIZE
    for index, cls in enumerate(classes):
        for code in cls:
            class_of[code] = index
    class_count = len(classes)

    # Per NFA state: labeled edges as (class indices, target).
    edges_by_class: list[list[tuple[tuple[int, ...], int]]] = [
        [(tuple(sorted({class_of[c] for c in codes})), target) for codes, target in edges]
        for edges in nfa.labeled
    ]

    epsilon = nfa.epsilon
    start_set = closure_of_valid(epsilon, (nfa.start,))
    budget.admit("dfa_states", 1, side)
    ids: dict[frozenset[int], int] = {start_set: 0}
    subsets: list[frozenset[int]] = [start_set]
    table: list[tuple[int, ...]] = []
    queue: deque[int] = deque([0])
    while queue:
        budget.check_deadline(side)
        current = subsets[queue.popleft()]
        moves: list[set[int]] = [set() for _ in range(class_count)]
        for state in current:
            for indices, target in edges_by_class[state]:
                for index in indices:
                    moves[index].add(target)
        row: list[int] = []
        for move in moves:
            budget.check_deadline(side)
            target_set = closure_of_valid(epsilon, move) if move else frozenset()
            target_id = ids.get(target_set)
            if target_id is None:
                target_id = len(subsets)
                budget.admit("dfa_states", target_id + 1, side)
                ids[target_set] = target_id
                subsets.append(target_set)
                queue.append(target_id)
            row.append(target_id)
        table.append(tuple(row))

    dfa = DFA(
        num_states=len(subsets),
        accepting=frozenset(i for i, s in enumerate(subsets) if nfa.accept in s),
        classes=classes,
        class_of=tuple(class_of),
        table=tuple(table),
        sink=ids.get(frozenset()),
        subsets=tuple(subsets),
    )
    budget.check_deadline(side)
    return dfa


def joint_classes(first: Automaton, second: Automaton) -> tuple[frozenset[int], ...]:
    """Partition of 0..127 by ``(first class, second class)``, ordered by smallest code.

    Codes in one joint class move both DFAs identically, so a product search (T05) may
    expand one representative per joint class; its smallest code keeps D-010 tie order.
    """
    groups: dict[tuple[int, int], list[int]] = {}
    for code in ALPHABET:  # ascending, so insertion order = order of smallest code
        groups.setdefault((first.class_of[code], second.class_of[code]), []).append(code)
    return tuple(frozenset(codes) for codes in groups.values())


def accepts(dfa: Automaton, text: str) -> bool:
    """Full-match acceptance of ``text``; ``ValueError`` for non-str or non-ASCII input."""
    if not isinstance(text, str):
        raise ValueError("text must be a str")
    state = dfa.start
    table, class_of = dfa.table, dfa.class_of
    for char in text:
        code = ord(char)
        if code >= ASCII_SIZE:
            raise ValueError("text must contain only ASCII characters")
        state = table[state][class_of[code]]
    return state in dfa.accepting
