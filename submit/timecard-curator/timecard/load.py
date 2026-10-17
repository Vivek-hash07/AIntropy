"""Read a Jibble-shaped export.

Jibble's free timesheet is three tables: members, time entries, and the
weekly schedule. The desk reads those as CSV. It does not call Jibble.
A loader hook can replace this file when an operator has a token.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from timecard.taxonomy import DAY_NAMES, MAX_PERIOD_DAYS


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Member:
    code: str
    name: str
    email: str
    schedule: str
    payroll: str
    start: date | None


@dataclass
class Entry:
    code: str
    day: date
    start: str
    end: str
    break_text: str
    note: str


@dataclass
class Roster:
    members: list[Member]
    entries: list[Entry]
    expected: dict[tuple[str, int], int]
    warnings: list[str] = field(default_factory=list)


def norm_header(value: str) -> str:
    text = value.strip().lower().replace("(", " ").replace(")", " ").replace("/", " ")
    return "_".join(text.split())


MEMBER_ALIASES = {
    "member_code": "code",
    "code": "code",
    "full_name": "name",
    "name": "name",
    "email": "email",
    "schedule": "schedule",
    "payroll_id": "payroll",
    "payroll": "payroll",
    "start_date": "start",
    "start": "start",
}

ENTRY_ALIASES = {
    "member_code": "code",
    "code": "code",
    "date": "date",
    "in": "start",
    "start_time": "start",
    "out": "end",
    "end_time": "end",
    "break": "break",
    "break_min": "break",
    "break_minutes": "break",
    "note": "note",
    "notes": "note",
}

SCHEDULE_ALIASES = {
    "schedule": "schedule",
    "group": "schedule",
    "day": "day",
    "expected_hours": "hours",
    "hours": "hours",
}


def parse_date(value: str) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_period(value: str) -> tuple[date, date]:
    if ":" not in value:
        raise Refused("the period is START:END, both YYYY-MM-DD")
    left, right = value.split(":", 1)
    start = parse_date(left)
    end = parse_date(right)
    if start is None or end is None:
        raise Refused("the period dates must be YYYY-MM-DD")
    if end < start:
        raise Refused("the period ends before it starts")
    if (end - start).days + 1 > MAX_PERIOD_DAYS:
        raise Refused(f"the period is longer than {MAX_PERIOD_DAYS} days")
    return start, end


def each_day(start: date, end: date):
    cursor = start
    while cursor <= end:
        yield cursor
        cursor += timedelta(days=1)


def _rows(path: Path, aliases: dict[str, str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise Refused(f"missing file {path.name}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise Refused(f"{path.name} has no header")
        mapped: dict[str, str] = {}
        for raw in reader.fieldnames:
            key = norm_header(raw or "")
            if key in aliases and aliases[key] not in mapped:
                mapped[aliases[key]] = raw
        if "schedule" not in mapped:
            for raw in reader.fieldnames:
                if norm_header(raw or "") == "group":
                    mapped["schedule"] = raw
                    break
        rows = []
        for record in reader:
            rows.append({name: (record.get(column) or "").strip() for name, column in mapped.items()})
        return rows


def load_csv(members_path: Path, entries_path: Path, schedules_path: Path) -> Roster:
    member_rows = _rows(members_path, MEMBER_ALIASES)
    entry_rows = _rows(entries_path, ENTRY_ALIASES)
    schedule_rows = _rows(schedules_path, SCHEDULE_ALIASES)
    return tables_from_rows(member_rows, entry_rows, schedule_rows)


def tables_from_rows(member_rows: list[dict], entry_rows: list[dict], schedule_rows: list[dict]) -> Roster:
    warnings: list[str] = []
    members: list[Member] = []
    seen: set[str] = set()
    for row in member_rows:
        code = row.get("code", "").strip()
        if not code:
            continue
        if code in seen:
            raise Refused(f"duplicate member code {code}")
        seen.add(code)
        start_text = row.get("start", "")
        start = parse_date(start_text) if start_text else None
        if start_text and start is None:
            raise Refused(f"start date for {code} is not YYYY-MM-DD")
        members.append(
            Member(
                code=code,
                name=row.get("name", "") or code,
                email=row.get("email", ""),
                schedule=row.get("schedule", ""),
                payroll=row.get("payroll", "") or code,
                start=start,
            )
        )
    if not members:
        raise Refused("the member list is empty")

    expected: dict[tuple[str, int], int] = {}
    for row in schedule_rows:
        name = row.get("schedule", "").strip()
        day_name = row.get("day", "").strip()[:3].title()
        if not name or day_name not in DAY_NAMES:
            if name or day_name:
                warnings.append("skipped a schedule row with an unknown day")
            continue
        hours_text = row.get("hours", "").strip()
        try:
            hours = float(hours_text)
        except ValueError:
            raise Refused(f"expected hours for {name} {day_name} are not a number") from None
        if hours < 0 or hours > 24:
            raise Refused(f"expected hours for {name} {day_name} are out of range")
        expected[(name, DAY_NAMES.index(day_name))] = int(round(hours * 60))

    known = {item.code for item in members}
    entries: list[Entry] = []
    for row in entry_rows:
        code = row.get("code", "").strip()
        if not code:
            continue
        if code not in known:
            warnings.append(f"skipped an entry for unknown member {code}")
            continue
        day = parse_date(row.get("date", ""))
        if day is None:
            raise Refused(f"an entry for {code} has a date that is not YYYY-MM-DD")
        entries.append(
            Entry(
                code=code,
                day=day,
                start=row.get("start", "").strip(),
                end=row.get("end", "").strip(),
                break_text=row.get("break", "").strip(),
                note=row.get("note", "").strip(),
            )
        )
    return Roster(members=members, entries=entries, expected=expected, warnings=warnings)


def clock_minutes(value: str) -> int | None:
    """Return minutes from midnight, or None when the cell is not HH:MM."""
    text = value.strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) != 2:
        return None
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError:
        return None
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return None
    return hour * 60 + minute


def break_minutes(value: str) -> int | None:
    text = value.strip()
    if not text:
        return 0
    try:
        number = float(text)
    except ValueError:
        return None
    if number < 0 or number > 24 * 60 or number != int(number):
        return None
    return int(number)
