"""Automata layer: Thompson NFA, subset DFA, minimization, tracing (FR-003..FR-005, FR-008).

Public entry points::

    build_nfa(node, budget, side=None) -> NFA
    epsilon_closure(nfa, states) -> frozenset[int]
    build_dfa(nfa, budget, side=None) -> DFA
    accepts(dfa, text) -> bool
    compile_pattern(pattern, budget, side=None) -> CompiledPattern
    minimize(dfa, budget, side=None) -> MinimizationResult
    trace(automaton, text, *, max_length=4096) -> Trace
    trace_pair(old, new, text, *, max_length=4096) -> tuple[Trace, Trace]

``compile_pattern`` checks the deadline, then parses (raising ``PatternError`` for invalid
patterns, a validation outcome per D-007), then builds the NFA and DFA under the shared
request ``budget`` (raising ``BudgetExceeded`` when a limit trips, which callers report as
INCONCLUSIVE).
"""

from __future__ import annotations

from typing import NamedTuple

from ..analysis.budget import Budget, Side, check_side
from ..language import Node, parse
from .dfa import accepts, build_dfa, joint_classes, symbol_classes
from .minimize import MinimizationResult, minimize
from .models import ALPHABET, DFA, NFA, Automaton, MinimizedDFA
from .nfa import build_nfa, epsilon_closure, nfa_accepts
from .trace import (
    MAX_TRACE_LENGTH,
    Trace,
    TraceInputCode,
    TraceInputError,
    check_trace_input,
    trace,
    trace_pair,
)

__all__ = [
    "ALPHABET",
    "DFA",
    "MAX_TRACE_LENGTH",
    "NFA",
    "Automaton",
    "CompiledPattern",
    "MinimizationResult",
    "MinimizedDFA",
    "Trace",
    "TraceInputCode",
    "TraceInputError",
    "accepts",
    "build_dfa",
    "build_nfa",
    "check_trace_input",
    "compile_pattern",
    "epsilon_closure",
    "joint_classes",
    "minimize",
    "nfa_accepts",
    "symbol_classes",
    "trace",
    "trace_pair",
]


class CompiledPattern(NamedTuple):
    """Result of :func:`compile_pattern`."""

    ast: Node
    nfa: NFA
    dfa: DFA


def compile_pattern(pattern: str, budget: Budget, side: Side | None = None) -> CompiledPattern:
    """Parse, validate and compile ``pattern`` to an NFA and a complete DFA."""
    side = check_side(side)
    budget.check_deadline(side)
    ast = parse(pattern)
    nfa = build_nfa(ast, budget, side)
    return CompiledPattern(ast, nfa, build_dfa(nfa, budget, side))
