"""Read the three sheets the desk knows.

cash: month, cash_in, cash_out, ending_cash
budget: month, net_burn_budget, headcount_cost_budget, headcount_plan
people: person_id, name, annual_salary, start, end, burden
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from burn.xlsxio import Refused, read_xlsx


@dataclass(frozen=True)
class CashMonth:
    month: str
    cash_in: Decimal
    cash_out: Decimal
    ending_cash: Decimal | None


@dataclass(frozen=True)
class BudgetMonth:
    month: str
    net_burn: Decimal | None
    headcount_cost: Decimal | None
    headcount_plan: int | None


@dataclass(frozen=True)
class Person:
    person_id: str
    name: str
    annual_salary: Decimal
    start: date
    end: date | None
    burden: Decimal | None


@dataclass
class Book:
    cash: list[CashMonth]
    budget: dict[str, BudgetMonth]
    people: list[Person]


def load_xlsx(path: Path) -> Book:
    tables = read_xlsx(path)
    for name in ("cash", "budget", "people"):
        if name not in tables:
            raise Refused(f"the workbook has no {name} sheet")
    budget: dict[str, BudgetMonth] = {}
    for row in tables["budget"]:
        item = _budget(row)
        if item.month in budget:
            raise Refused(f"budget repeats {item.month}")
        budget[item.month] = item
    return Book(
        cash=[_cash(row) for row in tables["cash"]],
        budget=budget,
        people=[_person(row) for row in tables["people"]],
    )


def _norm(row: dict[str, str]) -> dict[str, str]:
    cleaned = {}
    for key, value in row.items():
        name = "_".join(key.strip().lower().replace("-", " ").split())
        cleaned[name] = value.strip()
    return cleaned


def _need(row: dict[str, str], key: str) -> str:
    if key not in row:
        raise Refused(f"a sheet is missing the {key} column")
    return row[key]


def _month(value: str) -> str:
    text = value.strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m")
    except ValueError as exc:
        raise Refused(f"a month is not YYYY-MM ({text or 'blank'})") from exc
    return f"{parsed.year:04d}-{parsed.month:02d}"


def _day(value: str, label: str) -> date | None:
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise Refused(f"{label} is not YYYY-MM-DD") from exc


def _money(value: str, label: str, *, blank: str = "refuse") -> Decimal | None:
    text = value.strip()
    if not text:
        if blank == "none":
            return None
        raise Refused(f"{label} is blank")
    try:
        number = Decimal(text)
    except Exception as exc:
        raise Refused(f"{label} is not a number") from exc
    return number


def _whole(value: str, label: str) -> int | None:
    text = value.strip()
    if not text:
        return None
    try:
        number = Decimal(text)
    except Exception as exc:
        raise Refused(f"{label} is not a number") from exc
    if number != number.to_integral_value():
        raise Refused(f"{label} is not a whole number")
    return int(number)


def _cash(row: dict[str, str]) -> CashMonth:
    item = _norm(row)
    return CashMonth(
        month=_month(_need(item, "month")),
        cash_in=_money(_need(item, "cash_in"), "cash_in"),
        cash_out=_money(_need(item, "cash_out"), "cash_out"),
        ending_cash=_money(_need(item, "ending_cash"), "ending_cash", blank="none"),
    )


def _budget(row: dict[str, str]) -> BudgetMonth:
    item = _norm(row)
    return BudgetMonth(
        month=_month(_need(item, "month")),
        net_burn=_money(item.get("net_burn_budget", ""), "net_burn_budget", blank="none"),
        headcount_cost=_money(item.get("headcount_cost_budget", ""), "headcount_cost_budget", blank="none"),
        headcount_plan=_whole(item.get("headcount_plan", ""), "headcount_plan"),
    )


def _person(row: dict[str, str]) -> Person:
    item = _norm(row)
    start = _day(_need(item, "start"), "start")
    if start is None:
        raise Refused("a person is missing a start date")
    person_id = _need(item, "person_id")
    if not person_id:
        raise Refused("a person is missing a person_id")
    burden_text = item.get("burden", "")
    return Person(
        person_id=person_id,
        name=item.get("name", "") or item.get("person_id", ""),
        annual_salary=_money(_need(item, "annual_salary"), "annual_salary"),
        start=start,
        end=_day(item.get("end", ""), "end"),
        burden=_money(burden_text, "burden", blank="none") if "burden" in item else None,
    )


def month_bounds(key: str) -> tuple[date, date]:
    year, month = (int(part) for part in key.split("-"))
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)


def next_month(key: str) -> str:
    year, month = (int(part) for part in key.split("-"))
    month += 1
    if month == 13:
        year, month = year + 1, 1
    return f"{year:04d}-{month:02d}"
