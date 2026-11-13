"""Analysis layer: request budgets (T03); comparison, reports and cases arrive in T05+.

Only the budget module is imported here so that ``regex_change.automata`` can depend on
``regex_change.analysis.budget`` without an import cycle.
"""

from .budget import (
    DEADLINE_CHECK_INTERVAL,
    DEADLINE_SECONDS,
    DFA_STATE_LIMIT,
    NFA_STATE_LIMIT,
    PRODUCT_PAIR_LIMIT,
    Budget,
    BudgetExceeded,
    CountedKind,
    LimitKind,
    Side,
)

__all__ = [
    "DEADLINE_CHECK_INTERVAL",
    "DEADLINE_SECONDS",
    "DFA_STATE_LIMIT",
    "NFA_STATE_LIMIT",
    "PRODUCT_PAIR_LIMIT",
    "Budget",
    "BudgetExceeded",
    "CountedKind",
    "LimitKind",
    "Side",
]
