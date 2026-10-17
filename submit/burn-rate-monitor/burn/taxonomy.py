"""Cuts for the burn desk.

These numbers were fixed before the fixture. Gross burn is cash out.
Net burn is cash out minus cash in. Runway is ending cash divided by the
mean net burn of the trailing three months. Headcount cost is the roster,
not a plug against the cash sheet.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


OVER_BUDGET = Decimal("0.10")
OVER_BUDGET_CRITICAL = Decimal("0.25")
RUNWAY_HIGH = Decimal("9")
RUNWAY_CRITICAL = Decimal("6")
HEADCOUNT_COST_OVER = Decimal("0.10")
BURDEN_DEFAULT = Decimal("0.20")
TRAILING_MONTHS = 3

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

SCOPE = [
    ("burn_over", "Net burn is more than 10% over that month's budget. More than 25% over is critical."),
    ("runway_short", "Runway is under 9 months. Under 6 months is critical. A non-positive trailing burn has no runway alert."),
    ("headcount_cost_over", "Headcount cost is more than 10% over the headcount budget."),
    ("hiring_ahead", "Month-end headcount is above the plan."),
    ("missing_actuals", "A month inside the window has a budget or sits in a hole with no cash row."),
    ("missing_budget", "The latest month has no net-burn budget, so it cannot be called on track."),
    ("missing_cash", "Ending cash is blank, so runway is not computed."),
]

ACTIONS = {
    "burn_over": "Net burn is over the monthly budget. Cut spend or raise the budget before the next close.",
    "runway_short": "Runway is inside the warning band. Look at cash and the trailing burn.",
    "headcount_cost_over": "Headcount cost is over its budget. Check starts, ends, and burden.",
    "hiring_ahead": "Month-end headcount is above the plan.",
    "missing_actuals": "Fill the missing cash months. A hole is not a quiet month.",
    "missing_budget": "Add a net-burn budget for the latest month.",
    "missing_cash": "Add ending cash. Runway needs that balance.",
}


@dataclass(frozen=True)
class Limits:
    over_budget: Decimal = OVER_BUDGET
    over_budget_critical: Decimal = OVER_BUDGET_CRITICAL
    runway_high: Decimal = RUNWAY_HIGH
    runway_critical: Decimal = RUNWAY_CRITICAL
    headcount_cost_over: Decimal = HEADCOUNT_COST_OVER
    burden_default: Decimal = BURDEN_DEFAULT
    trailing_months: int = TRAILING_MONTHS

    def to_dict(self) -> dict:
        return {
            "over_budget": str(self.over_budget),
            "over_budget_critical": str(self.over_budget_critical),
            "runway_high_months": str(self.runway_high),
            "runway_critical_months": str(self.runway_critical),
            "headcount_cost_over": str(self.headcount_cost_over),
            "burden_default": str(self.burden_default),
            "trailing_months": self.trailing_months,
        }


@dataclass(frozen=True)
class Alert:
    id: str
    severity: str
    evidence: str

    def to_dict(self) -> dict:
        return {"id": self.id, "severity": self.severity, "evidence": self.evidence}


def verdict_for(alerts: list[Alert]) -> str:
    """Off track means a critical miss. Watch means a high or medium miss."""
    if any(item.severity == "critical" for item in alerts):
        return "off_track"
    if any(item.severity in ("high", "medium") for item in alerts):
        return "watch"
    return "on_track"


def sort_alerts(alerts: list[Alert]) -> list[Alert]:
    return sorted(alerts, key=lambda item: (-SEVERITY_RANK.get(item.severity, 0), item.id))
