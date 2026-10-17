"""One run: load, flag, remind, explain, export."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from timecard.guard import redact
from timecard.hooks import emit, load_object
from timecard.load import Refused, load_csv, parse_date, parse_period
from timecard.payroll import payroll_csv, reminders_for
from timecard.reason import explain
from timecard.sheet import evaluate
from timecard.taxonomy import Limits, sort_flags, verdict_for


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    members: str = "examples/members.csv"
    entries: str = "examples/time_entries.csv"
    schedules: str = "examples/schedules.csv"
    period: str = "2026-10-12:2026-10-16"
    as_of: str = "2026-10-16"
    reasoner: str = "local"
    extra_flags: list[str] = field(default_factory=list)
    sinks: list[str] = field(default_factory=lambda: ["stdout"])
    weekly_regular_hours: float = 40
    break_after_hours: float = 6
    break_minutes: int = 30
    short_day_ratio: float = 0.5
    payroll_out: str = ""

    def limits(self) -> Limits:
        return Limits(
            weekly_regular_minutes=int(round(self.weekly_regular_hours * 60)),
            break_after_minutes=int(round(self.break_after_hours * 60)),
            break_minutes=int(self.break_minutes),
            short_day_ratio=float(self.short_day_ratio),
        )


def load_config(path: str | None, base: Path) -> Config:
    if not path:
        return Config()
    full = Path(path)
    if not full.is_absolute():
        full = base / full
    data = json.loads(full.read_text(encoding="utf-8"))
    known = set(Config.__dataclass_fields__)
    return Config(**{key: value for key, value in data.items() if key in known})


def run(config: Config, base: Path, *, roster=None, complete=None) -> dict:
    start, end = parse_period(config.period)
    as_of = parse_date(config.as_of)
    if as_of is None:
        raise Refused("as_of must be YYYY-MM-DD")
    if roster is None:
        roster = load_csv(base / config.members, base / config.entries, base / config.schedules)
    plugins = []
    for spec in config.extra_flags:
        obj = load_object(spec, base)

        def _plugin(member, entry, day: date, expected, obj=obj):
            if hasattr(obj, "run"):
                return obj.run(member, entry, day, expected)
            return obj(member, entry, day, expected)

        plugins.append(_plugin)
    sheet = evaluate(roster, start, end, as_of, config.limits(), plugins)
    ordered = sort_flags(sheet.flags)
    paid = sum(item.pay.paid for item in sheet.members)
    note = explain(ordered, paid, config.reasoner, complete=complete)
    reminder_rows = reminders_for(sheet.members, ordered)
    payroll = []
    for item in sheet.members:
        row = {
            "payroll_id": item.payroll,
            "name": item.name,
            "member_code": item.code,
            "email": item.email,
            **item.pay.to_dict(),
        }
        payroll.append(row)
    report = {
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "as_of": as_of.isoformat(),
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "flags": [item.to_dict() for item in ordered],
        "reminders": [item.to_dict() for item in reminder_rows],
        "payroll": payroll,
        "limits": config.limits().to_dict(),
        "warnings": sheet.warnings,
        "reasoner": note["reasoner"],
        "reasoner_note": note["reasoner_note"],
        "guard_notes": note["guard_notes"],
        "cost": note["cost"],
    }
    report = redact(report)
    if note["verdict"] != verdict_for(ordered):
        raise Refused("the verdict drifted from the flags")
    notes = emit(report, config.sinks, base)
    if notes:
        report = dict(report)
        report["guard_notes"] = list(report["guard_notes"]) + notes
    if config.payroll_out:
        text = payroll_csv(sheet.members, start.isoformat(), end.isoformat())
        out = Path(config.payroll_out)
        if not out.is_absolute():
            out = base / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return report
