"""Headcount cost, burn, and runway for one workbook.

A person counts toward month-end headcount when their start is on or before
the last day and their end is blank or on or after that day. Cost is the
annual salary divided by 12, times one plus burden, times the share of days
in the month they were employed. Burden defaults to 0.20 when the cell is blank.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from burn.load import Book, Person, month_bounds, next_month
from burn.taxonomy import Alert, Limits
from burn.xlsxio import Refused


CENT = Decimal("0.01")


@dataclass
class PersonCost:
    person_id: str
    name: str
    active_days: int
    employed_at_month_end: bool
    cost: Decimal

    def to_dict(self) -> dict:
        return {
            "person_id": self.person_id,
            "name": self.name,
            "active_days": self.active_days,
            "employed_at_month_end": self.employed_at_month_end,
            "cost": show_money(self.cost),
        }


@dataclass
class Figures:
    month: str
    cash_in: Decimal
    cash_out: Decimal
    ending_cash: Decimal | None
    net_burn: Decimal
    headcount: int
    headcount_cost: Decimal
    net_burn_budget: Decimal | None
    headcount_cost_budget: Decimal | None
    headcount_plan: int | None
    trailing_net_burn: Decimal
    runway: Decimal | None
    people: list[PersonCost] = field(default_factory=list)

    def to_dict(self, *, with_people: bool = False) -> dict:
        payload = {
            "month": self.month,
            "cash_in": show_money(self.cash_in),
            "gross_burn": show_money(self.cash_out),
            "net_burn": show_money(self.net_burn),
            "ending_cash": show_money(self.ending_cash),
            "headcount": self.headcount,
            "headcount_cost": show_money(self.headcount_cost),
            "non_payroll_burn": show_money(self.cash_out - self.headcount_cost),
            "net_burn_budget": show_money(self.net_burn_budget),
            "headcount_cost_budget": show_money(self.headcount_cost_budget),
            "headcount_plan": self.headcount_plan,
            "trailing_net_burn": show_money(self.trailing_net_burn),
            "runway_months": show_money(self.runway),
        }
        if with_people:
            payload["people"] = [item.to_dict() for item in self.people]
        return payload


def show_money(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return f"{value.quantize(CENT, rounding=ROUND_HALF_UP):.2f}"


def measure(book: Book, limits: Limits) -> tuple[list[Figures], list[Alert]]:
    if not book.cash:
        raise Refused("the cash sheet has no months")
    seen: set[str] = set()
    for row in book.cash:
        if row.month in seen:
            raise Refused(f"cash repeats {row.month}")
        seen.add(row.month)
    people_ids: set[str] = set()
    for person in book.people:
        if person.person_id in people_ids:
            raise Refused(f"duplicate person {person.person_id}")
        people_ids.add(person.person_id)
        if person.end is not None and person.end < person.start:
            raise Refused(f"{person.person_id} ends before they start")

    ordered = sorted(book.cash, key=lambda item: item.month)
    figures: list[Figures] = []
    for row in ordered:
        start, end = month_bounds(row.month)
        costs = [_person_cost(person, start, end, limits) for person in book.people]
        budget = book.budget.get(row.month)
        figures.append(
            Figures(
                month=row.month,
                cash_in=row.cash_in,
                cash_out=row.cash_out,
                ending_cash=row.ending_cash,
                net_burn=row.cash_out - row.cash_in,
                headcount=sum(1 for item in costs if item.employed_at_month_end),
                headcount_cost=sum((item.cost for item in costs), Decimal("0")),
                net_burn_budget=None if budget is None else budget.net_burn,
                headcount_cost_budget=None if budget is None else budget.headcount_cost,
                headcount_plan=None if budget is None else budget.headcount_plan,
                trailing_net_burn=Decimal("0"),
                runway=None,
                people=costs,
            )
        )
    _apply_runway(figures, limits.trailing_months)
    return figures, _alerts(figures, book, limits)


def _person_cost(person: Person, start: date, end: date, limits: Limits) -> PersonCost:
    last = person.end or end
    first = max(person.start, start)
    last = min(last, end)
    days = 0 if first > last else (last - first).days + 1
    dim = (end - start).days + 1
    burden = limits.burden_default if person.burden is None else person.burden
    monthly = person.annual_salary / Decimal(12) * (Decimal(1) + burden)
    cost = (monthly * Decimal(days) / Decimal(dim)).quantize(CENT, rounding=ROUND_HALF_UP) if days else Decimal("0.00")
    employed = person.start <= end and (person.end is None or person.end >= end)
    return PersonCost(person.person_id, person.name, days, employed, cost)


def _apply_runway(figures: list[Figures], window: int) -> None:
    for index, item in enumerate(figures):
        group = figures[max(0, index - window + 1) : index + 1]
        trailing = sum((row.net_burn for row in group), Decimal("0")) / Decimal(len(group))
        runway = None
        if item.ending_cash is not None and trailing > 0:
            runway = item.ending_cash / trailing
        item.trailing_net_burn = trailing
        item.runway = runway


def _alerts(figures: list[Figures], book: Book, limits: Limits) -> list[Alert]:
    found: list[Alert] = []
    cash_months = {item.month for item in figures}
    labels = set(book.budget) | cash_months
    cursor = min(labels)
    end = max(cash_months)
    missing = []
    while cursor <= end:
        if cursor not in cash_months:
            missing.append(cursor)
        cursor = next_month(cursor)
    if missing:
        found.append(Alert("missing_actuals", "high", "no cash row for " + ", ".join(missing)))

    latest = figures[-1]
    if latest.net_burn_budget is None:
        found.append(Alert("missing_budget", "high", f"no net burn budget for {latest.month}"))
    else:
        critical_line = latest.net_burn_budget * (Decimal(1) + limits.over_budget_critical)
        high_line = latest.net_burn_budget * (Decimal(1) + limits.over_budget)
        if latest.net_burn > critical_line:
            found.append(Alert("burn_over", "critical", f"net burn {show_money(latest.net_burn)} is more than 25% over budget"))
        elif latest.net_burn > high_line:
            found.append(Alert("burn_over", "high", f"net burn {show_money(latest.net_burn)} is more than 10% over budget"))

    if latest.ending_cash is None:
        found.append(Alert("missing_cash", "high", "ending cash is blank"))
    elif latest.runway is not None:
        if latest.runway < limits.runway_critical:
            found.append(Alert("runway_short", "critical", f"runway is {show_money(latest.runway)} months"))
        elif latest.runway < limits.runway_high:
            found.append(Alert("runway_short", "high", f"runway is {show_money(latest.runway)} months"))

    if latest.headcount_cost_budget is not None:
        line = latest.headcount_cost_budget * (Decimal(1) + limits.headcount_cost_over)
        if latest.headcount_cost > line:
            found.append(
                Alert(
                    "headcount_cost_over",
                    "medium",
                    f"headcount cost {show_money(latest.headcount_cost)} is more than 10% over budget",
                )
            )
    if latest.headcount_plan is not None and latest.headcount > latest.headcount_plan:
        found.append(
            Alert(
                "hiring_ahead",
                "medium",
                f"headcount {latest.headcount} is above the plan of {latest.headcount_plan}",
            )
        )
    return found
