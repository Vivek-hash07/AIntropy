"""Turn a roster and a period into flags and payroll minutes.

Hours come from closed entries only. An open clock-in is not closed at
the as-of time, and a duplicate day is not summed. The desk does not invent
a clock-out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from timecard.load import Entry, Roster, break_minutes, clock_minutes, each_day
from timecard.taxonomy import HOLD_KINDS, Limits, Flag, make_flag


@dataclass
class Pay:
    regular: int = 0
    overtime: int = 0
    unpaid_break: int = 0
    paid: int = 0
    status: str = "ready"
    hold_flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "regular_hours": _hours(self.regular),
            "overtime_hours": _hours(self.overtime),
            "unpaid_break_hours": _hours(self.unpaid_break),
            "paid_hours": _hours(self.paid),
            "regular_minutes": self.regular,
            "overtime_minutes": self.overtime,
            "unpaid_break_minutes": self.unpaid_break,
            "paid_minutes": self.paid,
            "status": self.status,
            "hold_flags": list(self.hold_flags),
        }


@dataclass
class MemberResult:
    code: str
    name: str
    email: str
    payroll: str
    flags: list[Flag]
    pay: Pay


@dataclass
class Sheet:
    flags: list[Flag]
    members: list[MemberResult]
    warnings: list[str]


def _hours(minutes: int) -> str:
    sign = "-" if minutes < 0 else ""
    hundredths = (abs(minutes) * 100 + 30) // 60
    return f"{sign}{hundredths // 100}.{hundredths % 100:02d}"


def evaluate(roster: Roster, start: date, end: date, as_of: date, limits: Limits, extras: list | None = None) -> Sheet:
    by_day: dict[tuple[str, date], list[Entry]] = {}
    for entry in roster.entries:
        if entry.day < start or entry.day > end or entry.day > as_of:
            continue
        by_day.setdefault((entry.code, entry.day), []).append(entry)

    flags: list[Flag] = []
    results: list[MemberResult] = []
    for member in roster.members:
        member_flags, counted = _member_days(member, roster, by_day, start, end, as_of, limits, extras or [])
        pay = _pay(counted, member_flags, limits)
        flags.extend(member_flags)
        results.append(
            MemberResult(
                code=member.code,
                name=member.name,
                email=member.email,
                payroll=member.payroll,
                flags=member_flags,
                pay=pay,
            )
        )
    results.sort(key=lambda item: (item.payroll, item.code))
    return Sheet(flags=flags, members=results, warnings=list(roster.warnings))


def _member_days(member, roster, by_day, start, end, as_of, limits: Limits, extras):
    flags: list[Flag] = []
    counted: list[tuple[date, int, int]] = []
    if member.start is not None and member.start > end:
        return flags, counted
    for day in each_day(start, end):
        if day > as_of:
            continue
        if member.start is not None and day < member.start:
            continue
        entries = by_day.get((member.code, day), [])
        expected = roster.expected.get((member.schedule, day.weekday()), 0)
        if len(entries) > 1:
            flags.append(make_flag(member.code, _iso(day), "duplicate", f"{len(entries)} entries"))
            continue
        if not entries:
            if expected > 0:
                flags.append(make_flag(member.code, _iso(day), "missing_day", "no time entry"))
            continue
        entry = entries[0]
        day_flags, paid, unpaid = _one_entry(member.code, day, entry, expected, limits)
        flags.extend(day_flags)
        if paid is not None:
            counted.append((day, paid, unpaid))
        for plugin in extras:
            extra = plugin(member, entry, day, expected)
            if extra is not None:
                flags.append(extra)
    return flags, counted


def _one_entry(code: str, day: date, entry: Entry, expected: int, limits: Limits):
    start = clock_minutes(entry.start)
    end_text = entry.end
    end = clock_minutes(end_text) if end_text else None
    unpaid = break_minutes(entry.break_text)
    iso = _iso(day)
    if start is None or unpaid is None or (end_text and end is None):
        return [make_flag(code, iso, "bad_entry", "in, out, or break is not a usable number")], None, None
    if not end_text:
        return [make_flag(code, iso, "open_entry", f"clocked in at {_hhmm(start)}")], None, None
    if end < start or unpaid > (end - start):
        return [make_flag(code, iso, "bad_entry", "the out time is before the in time, or the break is longer than the shift")], None, None
    span = end - start
    paid = span - unpaid
    flags: list[Flag] = []
    if span >= limits.break_after_minutes and unpaid < limits.break_minutes:
        flags.append(make_flag(code, iso, "short_break", f"break {unpaid} minutes on a {span} minute shift"))
    threshold = int(expected * limits.short_day_ratio)
    if expected > 0 and paid < threshold:
        flags.append(make_flag(code, iso, "short_day", f"paid {_hours(paid)} against {_hours(expected)} scheduled"))
    return flags, paid, unpaid


def _pay(counted: list[tuple[date, int, int]], flags: list[Flag], limits: Limits) -> Pay:
    weeks: dict[tuple[int, int], list[tuple[date, int, int]]] = {}
    for day, paid, unpaid in counted:
        year, week, _weekday = day.isocalendar()
        weeks.setdefault((year, week), []).append((day, paid, unpaid))
    regular = 0
    overtime = 0
    unpaid_break = 0
    paid_total = 0
    for days in weeks.values():
        remaining = limits.weekly_regular_minutes
        for _day, paid, unpaid in sorted(days):
            paid_total += paid
            unpaid_break += unpaid
            into_regular = min(remaining, paid)
            regular += into_regular
            overtime += paid - into_regular
            remaining -= into_regular
    hold = sorted({item.kind for item in flags if item.kind in HOLD_KINDS or item.severity in ("high", "critical")})
    return Pay(
        regular=regular,
        overtime=overtime,
        unpaid_break=unpaid_break,
        paid=paid_total,
        status="held" if hold else "ready",
        hold_flags=hold,
    )


def _iso(day: date) -> str:
    return day.isoformat()


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"
