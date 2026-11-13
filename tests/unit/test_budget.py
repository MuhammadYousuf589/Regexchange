"""LIMIT-01 core: budget constants, trip rule, deadline and no-raise policy (FR-013, D-009)."""

from __future__ import annotations

import pytest

from regex_change import analysis
from regex_change.analysis import budget as budget_module
from regex_change.analysis.budget import (
    DEADLINE_CHECK_INTERVAL,
    DEADLINE_SECONDS,
    DFA_STATE_LIMIT,
    NFA_STATE_LIMIT,
    PRODUCT_PAIR_LIMIT,
    Budget,
    BudgetExceeded,
    check_side,
)
from regex_change.language import validation


class FakeClock:
    """Manually advanced clock; optionally advances by ``step`` on every read."""

    def __init__(self, now: float = 0.0, step: float = 0.0) -> None:
        self.now = now
        self.step = step
        self.reads = 0

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        self.reads += 1
        return value


def test_constants_match_language_spec() -> None:
    assert NFA_STATE_LIMIT == 5000
    assert DFA_STATE_LIMIT == 2000
    assert PRODUCT_PAIR_LIMIT == 100000
    assert DEADLINE_SECONDS == 2.0
    assert DEADLINE_CHECK_INTERVAL == 256


def test_front_end_limits_are_imported_not_redefined() -> None:
    # D-023: the budget module re-exports the validation constants.
    assert budget_module.MAX_PATTERN_LENGTH is validation.MAX_PATTERN_LENGTH
    assert budget_module.MAX_GROUP_DEPTH is validation.MAX_GROUP_DEPTH
    assert budget_module.MAX_REPEAT_BOUND is validation.MAX_REPEAT_BOUND


def test_analysis_package_reexports_budget_api() -> None:
    assert analysis.Budget is Budget
    assert analysis.BudgetExceeded is BudgetExceeded
    assert set(analysis.__all__) <= set(dir(analysis))


def test_default_budget_uses_default_limits() -> None:
    budget = Budget()
    assert budget.limits == {
        "nfa_states": 5000,
        "dfa_states": 2000,
        "product_pairs": 100000,
    }
    assert budget.deadline_seconds == 2.0
    assert budget.used("nfa_states") == 0


def test_limits_can_be_lowered() -> None:
    budget = Budget(
        nfa_state_limit=1, dfa_state_limit=2, product_pair_limit=3, deadline_seconds=0.5
    )
    assert budget.limits == {"nfa_states": 1, "dfa_states": 2, "product_pairs": 3}
    assert budget.deadline_seconds == 0.5
    assert Budget(deadline_seconds=1).deadline_seconds == 1.0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"nfa_state_limit": 5001},
        {"dfa_state_limit": 2001},
        {"product_pair_limit": 100001},
        {"deadline_seconds": 2.0000001},
        {"deadline_seconds": 3},
    ],
)
def test_limits_cannot_be_raised_above_defaults(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="cannot exceed the default"):
        Budget(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"nfa_state_limit": 0},
        {"nfa_state_limit": -1},
        {"dfa_state_limit": True},
        {"dfa_state_limit": 10.0},
        {"product_pair_limit": "10"},
        {"deadline_seconds": 0},
        {"deadline_seconds": -1.0},
        {"deadline_seconds": float("nan")},
        {"deadline_seconds": float("inf")},
        {"deadline_seconds": True},
        {"deadline_seconds": "1"},
        {"clock": 5},
    ],
)
def test_invalid_budget_arguments_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="must be"):
        Budget(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("kind", ["nfa_states", "dfa_states", "product_pairs"])
def test_trip_rule_allows_n_and_rejects_n_plus_one(kind: str) -> None:
    budget = Budget(nfa_state_limit=3, dfa_state_limit=3, product_pair_limit=3)
    for total in (1, 2, 3):
        budget.admit(kind, total, "old")  # type: ignore[arg-type]
    assert budget.used(kind, "old") == 3  # type: ignore[arg-type]
    with pytest.raises(BudgetExceeded) as info:
        budget.admit(kind, 4, "old")  # type: ignore[arg-type]
    assert (info.value.kind, info.value.limit, info.value.side) == (kind, 3, "old")
    assert budget.used(kind, "old") == 3  # type: ignore[arg-type]


def test_counters_are_per_kind_and_side() -> None:
    budget = Budget()
    budget.admit("nfa_states", 10, "old")
    budget.admit("nfa_states", 7, "new")
    budget.admit("nfa_states", 4, "old")  # a smaller total never lowers the peak
    budget.admit("dfa_states", 2)
    assert budget.used("nfa_states", "old") == 10
    assert budget.used("nfa_states", "new") == 7
    assert budget.used("nfa_states") == 0
    assert budget.used("dfa_states") == 2


def test_admit_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unknown counted budget kind"):
        Budget().admit("deadline", 1)  # type: ignore[arg-type]


def test_deadline_trips_only_when_strictly_exceeded() -> None:
    clock = FakeClock(now=100.0)
    budget = Budget(clock=clock)
    clock.now = 102.0
    assert budget.elapsed() == 2.0
    budget.check_deadline()  # exactly the deadline: still allowed
    clock.now = 102.001
    with pytest.raises(BudgetExceeded) as info:
        budget.check_deadline("new")
    assert (info.value.kind, info.value.limit, info.value.side) == ("deadline", 2.0, "new")
    assert "seconds" in info.value.message


def test_admit_checks_deadline_periodically() -> None:
    clock = FakeClock()
    budget = Budget(clock=clock)
    clock.now = 50.0
    for total in range(1, DEADLINE_CHECK_INTERVAL):
        budget.admit("nfa_states", total)
    assert clock.reads == 1  # only the construction read so far
    with pytest.raises(BudgetExceeded) as info:
        budget.admit("nfa_states", DEADLINE_CHECK_INTERVAL)
    assert info.value.kind == "deadline"


def test_budget_exceeded_message_is_fixed_text() -> None:
    error = BudgetExceeded("nfa_states", 5000, "old")
    assert isinstance(error, Exception)
    assert error.message == "NFA state budget exceeded (limit 5000) while compiling the old pattern"
    assert str(error) == error.message
    assert BudgetExceeded("product_pairs", 9).message == ("product pair budget exceeded (limit 9)")
    assert BudgetExceeded("dfa_states", 2000).side is None


def test_budget_exceeded_rejects_unknown_kind_and_side() -> None:
    with pytest.raises(ValueError, match="unknown budget kind"):
        BudgetExceeded("memory", 1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="side must be"):
        BudgetExceeded("nfa_states", 1, "<script>")  # type: ignore[arg-type]


@pytest.mark.parametrize("side", [None, "old", "new"])
def test_check_side_accepts_known_sides(side: str | None) -> None:
    assert check_side(side) == side


@pytest.mark.parametrize("side", ["", "OLD", "both", 1, b"old"])
def test_check_side_rejects_other_values(side: object) -> None:
    with pytest.raises(ValueError, match="side must be"):
        check_side(side)


# ---------------------------------------------------------------- fix round: SEC-M1 and clocks


def test_limits_mapping_is_read_only() -> None:
    budget = Budget()
    with pytest.raises(TypeError):
        budget.limits["nfa_states"] = 10**9  # type: ignore[index]
    assert budget.limits["nfa_states"] == NFA_STATE_LIMIT


@pytest.mark.parametrize(
    "name",
    [
        "limits",
        "deadline_seconds",
        "start",
        "_limits",
        "_deadline",
        "_start",
        "_clock",
        "_usage",
        "_sealed",
        "extra",
    ],
)
def test_budget_attributes_cannot_be_reassigned(name: str) -> None:
    budget = Budget()
    with pytest.raises(AttributeError):
        setattr(budget, name, 10**9)
    assert budget.deadline_seconds == DEADLINE_SECONDS
    assert budget.limits["dfa_states"] == DFA_STATE_LIMIT


def test_budget_attributes_cannot_be_deleted() -> None:
    budget = Budget()
    with pytest.raises(AttributeError, match="cannot be deleted"):
        del budget._deadline
    budget.check_deadline()


def test_raised_limits_never_take_effect() -> None:
    budget = Budget(nfa_state_limit=2)
    with pytest.raises(AttributeError):
        budget.limits = {"nfa_states": 10**9}  # type: ignore[misc]
    with pytest.raises(BudgetExceeded):
        budget.admit("nfa_states", 3)


@pytest.mark.parametrize("reading", [float("nan"), float("inf"), "0", None, True, 10**400])
def test_unusable_clock_rejected_at_construction(reading: object) -> None:
    with pytest.raises(ValueError, match="clock must return a finite number"):
        Budget(clock=lambda: reading)  # type: ignore[arg-type,return-value]


@pytest.mark.parametrize(
    "reading", [float("nan"), float("inf"), -float("inf"), "1", None, False, 10**400]
)
def test_misbehaving_clock_fails_closed(reading: object) -> None:
    readings: list[object] = [0.0, reading]
    budget = Budget(clock=lambda: readings.pop(0))  # type: ignore[arg-type,return-value]
    with pytest.raises(BudgetExceeded) as info:
        budget.check_deadline("old")
    assert info.value.kind == "deadline"


def test_backwards_clock_fails_closed() -> None:
    clock = FakeClock(now=10.0)
    budget = Budget(clock=clock)
    clock.now = 11.0
    budget.check_deadline()
    clock.now = 10.5  # still after start, but earlier than the previous reading
    assert budget.elapsed() == float("inf")
    with pytest.raises(BudgetExceeded):
        budget.check_deadline()


def test_constant_clock_is_a_valid_fake_and_never_trips() -> None:
    budget = Budget(clock=lambda: 7)
    for total in range(1, 3 * DEADLINE_CHECK_INTERVAL):
        budget.admit("nfa_states", total)
    budget.check_deadline()
    assert budget.elapsed() == 0.0
    assert budget.start == 7.0


def test_admit_and_check_deadline_validate_side_even_within_limits() -> None:
    budget = Budget()
    with pytest.raises(ValueError, match="side must be"):
        budget.admit("nfa_states", 1, "left")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="side must be"):
        budget.check_deadline("left")  # type: ignore[arg-type]
    assert budget.used("nfa_states") == 0


def test_module_level_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        budget_module._DESCRIPTIONS["deadline"] = "x"  # type: ignore[index]
