"""Cuts for the timecard desk.

These numbers were fixed before the fixture. They are not fitted to it.
A week starts on Monday, which is the Jibble default week. The regular-hour
cap is the weekly 40, applied once per ISO week inside the export. Breaks
are unpaid. A shift of 6 hours or more needs a 30 minute break.
"""

from __future__ import annotations

from dataclasses import dataclass


WEEKLY_REGULAR_MINUTES = 40 * 60
BREAK_AFTER_MINUTES = 6 * 60
BREAK_MINUTES = 30
SHORT_DAY_RATIO = 0.5
MAX_PERIOD_DAYS = 400

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

# Kinds that stop a payroll row from being marked ready.
HOLD_KINDS = ("open_entry", "missing_day", "bad_entry", "duplicate")

FLAG_SEVERITY = {
    "open_entry": "critical",
    "missing_day": "high",
    "bad_entry": "high",
    "duplicate": "medium",
    "short_break": "medium",
    "short_day": "low",
}

SCOPE = [
    ("open_entry", "A day has a clock-in and no clock-out."),
    ("missing_day", "A scheduled day on or before the as-of date has no entry."),
    ("bad_entry", "The in and out times cannot be a same-day shift, or the break is longer than the shift."),
    ("duplicate", "More than one entry shares a member and a date. That day is left out of pay."),
    ("short_break", "A shift of at least 6 hours has under 30 minutes of break."),
    ("short_day", "Paid time is under half the scheduled hours. Listed only."),
]

ACTIONS = {
    "open_entry": "Clock out the open entry, or correct the out time, before payroll.",
    "missing_day": "Add the missing day. The desk does not invent hours.",
    "bad_entry": "Fix the in, out, and break so the shift is a same-day range.",
    "duplicate": "Leave one entry for that day. Two rows are not summed.",
    "short_break": "Record at least 30 minutes of break on shifts of 6 hours or more.",
    "short_day": "Confirm the short day. It does not, by itself, hold payroll.",
}

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True)
class Limits:
    weekly_regular_minutes: int = WEEKLY_REGULAR_MINUTES
    break_after_minutes: int = BREAK_AFTER_MINUTES
    break_minutes: int = BREAK_MINUTES
    short_day_ratio: float = SHORT_DAY_RATIO

    def to_dict(self) -> dict:
        return {
            "weekly_regular_hours": self.weekly_regular_minutes / 60,
            "break_after_hours": self.break_after_minutes / 60,
            "break_minutes": self.break_minutes,
            "short_day_ratio": self.short_day_ratio,
        }


@dataclass(frozen=True)
class Flag:
    member: str
    date: str
    kind: str
    severity: str
    evidence: str

    @property
    def key(self) -> str:
        return f"{self.member}|{self.date}|{self.kind}"

    def to_dict(self) -> dict:
        return {
            "member": self.member,
            "date": self.date,
            "kind": self.kind,
            "severity": self.severity,
            "evidence": self.evidence,
        }


def make_flag(member: str, date: str, kind: str, evidence: str, severity: str | None = None) -> Flag:
    return Flag(member, date, kind, severity or FLAG_SEVERITY[kind], evidence)


def verdict_for(flags: list[Flag]) -> str:
    """Blocked means somebody is still clocked in.

    Review means a medium or high item needs a person. A low item is listed
    and the period can still be clear.
    """
    if any(item.severity == "critical" for item in flags):
        return "blocked"
    if any(item.severity in ("high", "medium") for item in flags):
        return "review"
    return "clear"


def sort_flags(flags: list[Flag]) -> list[Flag]:
    return sorted(
        flags,
        key=lambda item: (
            -SEVERITY_RANK.get(item.severity, 0),
            item.date,
            item.member,
            item.kind,
        ),
    )
