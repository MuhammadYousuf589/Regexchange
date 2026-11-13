"""Thompson epsilon-NFA construction and epsilon closure (FR-003, FR-013 core, NFR-002).

Construction (one fragment per AST node, each with a fresh start and accept state):

- ``Empty`` and ``Repeat`` with ``max == 0``: two states joined by an epsilon edge.
- ``CharSet``: two states joined by one labeled edge; an empty set adds no edge, so the
  fragment matches nothing (D-020).
- ``Concat``: children chained by epsilon edges (no new states).
- ``Alternation``: new start/accept with epsilon edges to/from every child.
- ``Group``: transparent (its child's fragment).
- ``Repeat{m,n}``: ``m`` mandatory copies followed by ``n-m`` nested optional copies,
  e.g. ``c{0,3}`` -> ``(c(c(c)?)?)?``; ``{m,}`` is ``m`` copies followed by a starred copy. Each
  copy is built afresh from the child AST. ``*`` = ``{0,}``, ``+`` = ``{1,}``, ``?`` = ``{0,1}``.

Budget: every state is admitted through :meth:`Budget.admit` *before* it is allocated, so
the attempt to create state ``limit + 1`` raises ``BudgetExceeded("nfa_states")`` (D-009).
Work per AST node is proportional to the states it allocates, so nested repeats such as
``((a{100}){100}){100}`` abort after about ``limit`` allocations (ISS-005). The deadline is
checked on entry, every ``DEADLINE_CHECK_INTERVAL`` admissions, and once more after the
finished model has been validated.

Recursion strategy: bounded recursion. Each AST level costs one frame (``build``), plus one
more for ``Repeat`` (``repeat``) and one more for a starred or optional copy (``star`` /
``nested_optional``): up to 3 frames per level. Depth is capped at ``MAX_AST_DEPTH`` (256,
the ``validate`` limit; parse output stays near 135 levels, i.e. a few hundred frames).
Trees deeper than the cap raise ``ValueError``. As a fail-safe, a ``RecursionError`` (only
possible for hand-built trees near the cap, or with a lowered interpreter recursion limit)
is caught at the :func:`build_nfa` boundary and re-raised as ``ValueError("AST too deep")``;
the partial builder is discarded. Epsilon closure and NFA simulation are iterative.
"""

from __future__ import annotations

from collections.abc import Iterable

from ..analysis.budget import Budget, Side, check_side
from ..language.ast import Alternation, CharSet, Concat, Empty, Group, Node, Repeat
from ..language.validation import MAX_AST_DEPTH
from .models import ASCII_SIZE, NFA

__all__ = ["build_nfa", "epsilon_closure", "nfa_accepts"]


class _Builder:
    __slots__ = ("budget", "epsilon", "labeled", "side")

    def __init__(self, budget: Budget, side: Side | None) -> None:
        self.budget = budget
        self.side = side
        self.epsilon: list[list[int]] = []
        self.labeled: list[list[tuple[frozenset[int], int]]] = []

    def new_state(self) -> int:
        state = len(self.epsilon)
        self.budget.admit("nfa_states", state + 1, self.side)
        self.epsilon.append([])
        self.labeled.append([])
        return state

    def link(self, source: int, target: int) -> None:
        self.epsilon[source].append(target)

    def epsilon_fragment(self) -> tuple[int, int]:
        start, accept = self.new_state(), self.new_state()
        self.link(start, accept)
        return start, accept

    def build(self, node: Node, depth: int) -> tuple[int, int]:
        if depth > MAX_AST_DEPTH:
            raise ValueError(f"AST is nested more than {MAX_AST_DEPTH} levels deep")
        if isinstance(node, Empty):
            return self.epsilon_fragment()
        if isinstance(node, CharSet):
            start, accept = self.new_state(), self.new_state()
            if node.codes:
                self.labeled[start].append((frozenset(node.codes), accept))
            return start, accept
        if isinstance(node, Group):
            return self.build(node.child, depth + 1)
        if isinstance(node, Concat):
            return self.concat(node.children, depth)
        if isinstance(node, Alternation):
            start = self.new_state()
            branches = [self.build(child, depth + 1) for child in node.children]
            accept = self.new_state()
            for child_start, child_accept in branches:
                self.link(start, child_start)
                self.link(child_accept, accept)
            return start, accept
        if isinstance(node, Repeat):
            return self.repeat(node, depth)
        raise TypeError(f"unsupported AST node type {type(node).__name__}")

    def concat(self, children: tuple[Node, ...], depth: int) -> tuple[int, int]:
        if not children:
            return self.epsilon_fragment()
        first_start, last_accept = self.build(children[0], depth + 1)
        for child in children[1:]:
            child_start, child_accept = self.build(child, depth + 1)
            self.link(last_accept, child_start)
            last_accept = child_accept
        return first_start, last_accept

    def repeat(self, node: Repeat, depth: int) -> tuple[int, int]:
        low, high = node.min, node.max
        if low < 0 or (high is not None and high < low):
            raise ValueError("invalid repeat bounds")
        if high == 0:
            return self.epsilon_fragment()
        pieces: list[tuple[int, int]] = [self.build(node.child, depth + 1) for _ in range(low)]
        if high is None:
            pieces.append(self.star(node.child, depth))
        elif high > low:
            pieces.append(self.nested_optional(node.child, high - low, depth))
        start, accept = pieces[0]
        for piece_start, piece_accept in pieces[1:]:
            self.link(accept, piece_start)
            accept = piece_accept
        return start, accept

    def star(self, child: Node, depth: int) -> tuple[int, int]:
        start = self.new_state()
        inner_start, inner_accept = self.build(child, depth + 1)
        accept = self.new_state()
        self.link(start, inner_start)
        self.link(start, accept)
        self.link(inner_accept, inner_start)
        self.link(inner_accept, accept)
        return start, accept

    def nested_optional(self, child: Node, count: int, depth: int) -> tuple[int, int]:
        """``(c(c(...c)?)?)?`` with ``count`` copies; built outermost first, iteratively."""
        outer_start = self.new_state()
        current_start = outer_start
        accepts: list[int] = []
        for _ in range(count):
            copy_start, copy_accept = self.build(child, depth + 1)
            self.link(current_start, copy_start)
            accepts.append(copy_accept)
            current_start = copy_accept
        final_accept = self.new_state()
        self.link(outer_start, final_accept)
        for copy_accept in accepts:
            self.link(copy_accept, final_accept)
        return outer_start, final_accept


def build_nfa(node: Node, budget: Budget, side: Side | None = None) -> NFA:
    """Build the Thompson epsilon-NFA for ``node`` under ``budget``.

    Raises ``BudgetExceeded`` (``nfa_states`` or ``deadline``), ``ValueError`` for trees
    deeper than ``MAX_AST_DEPTH`` (or too deep for the interpreter stack) or bad bounds,
    and ``TypeError`` for unknown nodes.
    """
    side = check_side(side)
    budget.check_deadline(side)
    builder = _Builder(budget, side)
    try:
        start, accept = builder.build(node, 1)
    except RecursionError:
        raise ValueError("AST too deep") from None
    nfa = NFA(
        num_states=len(builder.epsilon),
        start=start,
        accept=accept,
        epsilon=tuple(tuple(row) for row in builder.epsilon),
        labeled=tuple(tuple(edges) for edges in builder.labeled),
    )
    budget.check_deadline(side)
    return nfa


def epsilon_closure(nfa: NFA, states: Iterable[int]) -> frozenset[int]:
    """All states reachable from ``states`` by zero or more epsilon edges (iterative)."""
    checked: list[int] = []
    for state in states:
        if isinstance(state, bool) or not isinstance(state, int):
            raise ValueError("NFA state must be an int")
        if not 0 <= state < nfa.num_states:
            raise ValueError("NFA state out of range")
        checked.append(state)
    return closure_of_valid(nfa.epsilon, checked)


def closure_of_valid(epsilon: tuple[tuple[int, ...], ...], states: Iterable[int]) -> frozenset[int]:
    """Epsilon closure for states already known to be valid ids (internal fast path)."""
    seen = set(states)
    stack = list(seen)
    while stack:
        for target in epsilon[stack.pop()]:
            if target not in seen:
                seen.add(target)
                stack.append(target)
    return frozenset(seen)


def nfa_accepts(nfa: NFA, text: str) -> bool:
    """Full-match acceptance of ASCII ``text`` by direct closure-based NFA simulation."""
    if not isinstance(text, str):
        raise ValueError("text must be a str")
    current = epsilon_closure(nfa, (nfa.start,))
    for char in text:
        code = ord(char)
        if code >= ASCII_SIZE:
            raise ValueError("text must contain only ASCII characters")
        moved = [t for s in current for codes, t in nfa.labeled[s] if code in codes]
        if not moved:
            return False
        current = closure_of_valid(nfa.epsilon, moved)
    return nfa.accept in current
