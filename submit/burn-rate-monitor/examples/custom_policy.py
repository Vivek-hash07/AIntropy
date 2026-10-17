"""A policy an operator can drop in. The fixture does not load this file."""

from decimal import Decimal

from burn.taxonomy import Limits


def tighten(base: Limits) -> Limits:
    """Pull the runway band in. Five months is then inside the cuts."""
    return Limits(
        over_budget=base.over_budget,
        over_budget_critical=base.over_budget_critical,
        runway_high=Decimal("4"),
        runway_critical=Decimal("3"),
        headcount_cost_over=base.headcount_cost_over,
        burden_default=base.burden_default,
        trailing_months=base.trailing_months,
    )
