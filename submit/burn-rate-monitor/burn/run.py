"""One run: load the workbook, measure, explain, sink."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from burn.compute import measure
from burn.guard import redact
from burn.hooks import emit, load_object
from burn.load import load_xlsx
from burn.reason import explain
from burn.taxonomy import Limits, sort_alerts, verdict_for


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    workbook: str = "examples/acme.xlsx"
    reasoner: str = "local"
    policy: str = ""
    sinks: list[str] = field(default_factory=lambda: ["stdout"])


def load_config(path: str | None, base: Path) -> Config:
    if not path:
        return Config()
    full = Path(path)
    if not full.is_absolute():
        full = base / full
    data = json.loads(full.read_text(encoding="utf-8"))
    known = set(Config.__dataclass_fields__)
    return Config(**{key: value for key, value in data.items() if key in known})


def limits_for(config: Config, base: Path) -> Limits:
    limits = Limits()
    if not config.policy:
        return limits
    obj = load_object(config.policy, base)
    updated = obj(limits) if not hasattr(obj, "run") else obj.run(limits)
    if not isinstance(updated, Limits):
        raise TypeError("the policy hook must return Limits")
    return updated


def run(config: Config, base: Path, *, book=None, complete=None) -> dict:
    if book is None:
        book = load_xlsx(base / config.workbook)
    limits = limits_for(config, base)
    figures, alerts = measure(book, limits)
    ordered = sort_alerts(alerts)
    latest = figures[-1]
    public_figures = latest.to_dict(with_people=False)
    note = explain(ordered, latest.month, public_figures, config.reasoner, complete=complete)
    if note["verdict"] != verdict_for(ordered):
        from burn.xlsxio import Refused

        raise Refused("the verdict drifted from the alerts")
    report = {
        "month": latest.month,
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "figures": public_figures,
        "alerts": [item.to_dict() for item in ordered],
        "history": [item.to_dict() for item in figures],
        "people": [item.to_dict() for item in latest.people if item.active_days],
        "limits": limits.to_dict(),
        "reasoner": note["reasoner"],
        "reasoner_note": note["reasoner_note"],
        "guard_notes": note["guard_notes"],
        "cost": note["cost"],
    }
    report = redact(report)
    notes = emit(report, config.sinks, base)
    if notes:
        report = dict(report)
        report["guard_notes"] = list(report["guard_notes"]) + notes
    return report
