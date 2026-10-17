"""Reminders and the payroll file.

A reminder goes to one member about one day. It does not mention anyone else,
and it does not quote the note on the time entry. The note is untrusted text.

Payroll is a CSV. A row marked held is not payable. Cells that start with a
formula character are prefixed so a spreadsheet does not execute them.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from timecard.taxonomy import ACTIONS, Flag


REMIND_KINDS = ("missing_day", "open_entry")


@dataclass(frozen=True)
class Reminder:
    member: str
    email: str
    date: str
    kind: str
    subject: str
    body: str

    @property
    def key(self) -> str:
        return f"{self.member}|{self.date}|{self.kind}"

    def to_dict(self) -> dict:
        return {
            "member": self.member,
            "email": self.email,
            "date": self.date,
            "kind": self.kind,
            "subject": self.subject,
            "body": self.body,
        }


def reminders_for(members: list, flags: list[Flag]) -> list[Reminder]:
    by_code = {item.code: item for item in members}
    found: list[Reminder] = []
    seen: set[str] = set()
    for flag in flags:
        if flag.kind not in REMIND_KINDS or flag.key in seen:
            continue
        seen.add(flag.key)
        member = by_code.get(flag.member)
        name = member.name if member else flag.member
        email = member.email if member else ""
        first = name.split()[0] if name else flag.member
        if flag.kind == "missing_day":
            subject = f"Time entry missing for {flag.date}"
            body = f"{first}, there is no time entry for {flag.date}. Add the in and out times before payroll."
        else:
            subject = f"Clock-out missing for {flag.date}"
            body = f"{first}, the {flag.date} entry has a clock-in and no clock-out. Add the out time before payroll."
        found.append(Reminder(flag.member, email, flag.date, flag.kind, subject, body))
    found.sort(key=lambda item: (item.member, item.date, item.kind))
    return found


def payroll_rows(members: list) -> list[dict]:
    rows = []
    for item in members:
        pay = item.pay.to_dict()
        rows.append(
            {
                "payroll_id": item.payroll,
                "name": item.name,
                "member_code": item.code,
                "email": item.email,
                "regular_hours": pay["regular_hours"],
                "overtime_hours": pay["overtime_hours"],
                "unpaid_break_hours": pay["unpaid_break_hours"],
                "paid_hours": pay["paid_hours"],
                "status": pay["status"],
                "hold_flags": ";".join(pay["hold_flags"]),
            }
        )
    return rows


def safe_cell(value: str) -> str:
    if value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def payroll_csv(members: list, period_start: str, period_end: str) -> str:
    columns = [
        "payroll_id",
        "name",
        "member_code",
        "period_start",
        "period_end",
        "regular_hours",
        "overtime_hours",
        "unpaid_break_hours",
        "paid_hours",
        "status",
        "hold_flags",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in payroll_rows(members):
        record = {key: safe_cell(str(row.get(key, ""))) for key in columns}
        record["period_start"] = period_start
        record["period_end"] = period_end
        record["regular_hours"] = row["regular_hours"]
        record["overtime_hours"] = row["overtime_hours"]
        record["unpaid_break_hours"] = row["unpaid_break_hours"]
        record["paid_hours"] = row["paid_hours"]
        record["status"] = row["status"]
        writer.writerow(record)
    return buffer.getvalue()


def action_lines(flags: list[Flag]) -> list[str]:
    seen: list[str] = []
    for flag in flags:
        line = ACTIONS.get(flag.kind)
        if line and line not in seen:
            seen.append(line)
    return seen
