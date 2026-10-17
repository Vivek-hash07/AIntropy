"""One run: load, track, fill, explain, notify."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from confdesk.guard import redact
from confdesk.hooks import emit, load_object
from confdesk.load import Refused, load_company, load_events, parse_date
from confdesk.reason import explain
from confdesk.taxonomy import Limits, sort_alerts, verdict_for
from confdesk.track import evaluate


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    company: str = "examples/company.json"
    events: str = "examples/events.csv"
    as_of: str = "2026-10-17"
    areas: list[str] | None = None
    window_days: int = 14
    urgent_days: int = 7
    fee_cap: int = 5000
    reasoner: str = "local"
    extra_alerts: list[str] = field(default_factory=list)
    sinks: list[str] = field(default_factory=lambda: ["stdout"])

    def limits(self, company: dict) -> Limits:
        areas = self.areas
        if areas is None:
            areas = list(company.get("topics") or [])
        return Limits(
            areas=tuple(areas),
            window_days=int(self.window_days),
            urgent_days=int(self.urgent_days),
            fee_cap=int(self.fee_cap),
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


def run(config: Config, base: Path, *, company=None, events=None, complete=None) -> dict:
    as_of = parse_date(config.as_of)
    if as_of is None:
        raise Refused("as_of must be YYYY-MM-DD")
    if company is None:
        company = load_company(base / config.company)
    if events is None:
        events = load_events(base / config.events)
    plugins = []
    for spec in config.extra_alerts:
        obj = load_object(spec, base)

        def _plugin(event, profile, day, obj=obj):
            if hasattr(obj, "run"):
                return obj.run(event, profile, day)
            return obj(event, profile, day)

        plugins.append(_plugin)
    limits = config.limits(company)
    sheet = evaluate(events, company, as_of, limits, plugins)
    ordered = sort_alerts(sheet.alerts)
    note = explain(ordered, sheet.next_deadline, config.reasoner, complete=complete)
    report = {
        "as_of": as_of.isoformat(),
        "areas": list(limits.areas),
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "next_deadline": sheet.next_deadline,
        "alerts": [item.to_dict() for item in ordered],
        "notices": sheet.notices,
        "forms": sheet.forms,
        "outside": sheet.outside,
        "limits": limits.to_dict(),
        "reasoner": note["reasoner"],
        "reasoner_note": note["reasoner_note"],
        "guard_notes": note["guard_notes"],
        "cost": note["cost"],
    }
    report = redact(report)
    if note["verdict"] != verdict_for(ordered):
        raise Refused("the verdict drifted from the alerts")
    notes = emit(report, config.sinks, base)
    if notes:
        report = dict(report)
        report["guard_notes"] = list(report["guard_notes"]) + notes
    return report
