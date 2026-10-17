"""Cuts for the conference desk.

These numbers were fixed before the fixture. They are not fitted to it.
A deadline on the as-of date is still open. A deadline the day before is past.
Fourteen days is the notice window. Seven days is urgent. A fee at the cap
is inside the cut. The comparisons are strict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


WINDOW_DAYS = 14
URGENT_DAYS = 7
FEE_CAP = 5000

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

KINDS = ("conference", "cfp", "sponsorship")
STATUSES = ("watching", "applied", "speaking", "sponsoring", "passed", "skipped")
QUIET = {"passed", "skipped"}
COMMITTED = {"applied", "speaking", "sponsoring"}

# Profile key for each form field the desk knows how to fill.
PROFILE_FIELDS = {
    "company": "company",
    "website": "website",
    "description": "one_liner",
    "product": "product",
    "contact_name": "contact_name",
    "contact_email": "contact_email",
    "title": "contact_title",
    "city": "city",
    "country": "country",
    "topics": "topics",
}

ALERT_SEVERITY = {
    "past_deadline": "critical",
    "due_soon": "high",
    "form_gap": "high",
    "bad_date": "high",
    "bad_status": "high",
    "bad_kind": "high",
    "fee_over": "medium",
    "clash": "medium",
}

# Alerts that become a message to the company contact.
NOTIFY_KINDS = ("past_deadline", "due_soon", "form_gap")

SCOPE = [
    ("past_deadline", "Still watching, and the deadline is before the as-of date."),
    ("due_soon", "Still watching, and the deadline falls inside the notice window."),
    ("form_gap", "A form field the event asks for is blank on the company profile."),
    ("bad_date", "The deadline is after the event starts."),
    ("bad_status", "The status is not one of the six the desk knows."),
    ("bad_kind", "The kind is not conference, cfp, or sponsorship."),
    ("fee_over", "The fee is over the cap. The cap itself is inside."),
    ("clash", "Two committed events overlap. Watching an event is not a commitment."),
]

ACTIONS = {
    "past_deadline": "The deadline has passed. Move the row to passed, or record that you applied.",
    "due_soon": "Submit or book before the deadline. The desk does not file the form.",
    "form_gap": "Fill the blank profile field. The desk does not invent it.",
    "bad_date": "Fix the deadline or the start date.",
    "bad_status": "Use watching, applied, speaking, sponsoring, passed, or skipped.",
    "bad_kind": "Use conference, cfp, or sponsorship.",
    "fee_over": "Confirm the fee, or skip the row, before anyone pays it.",
    "clash": "Two committed events occupy the same days. Drop one.",
}


@dataclass(frozen=True)
class Limits:
    areas: tuple[str, ...] = ()
    window_days: int = WINDOW_DAYS
    urgent_days: int = URGENT_DAYS
    fee_cap: int = FEE_CAP

    def to_dict(self) -> dict:
        return {
            "areas": list(self.areas),
            "window_days": self.window_days,
            "urgent_days": self.urgent_days,
            "fee_cap": self.fee_cap,
        }


@dataclass(frozen=True)
class Event:
    id: str
    name: str
    area: str
    kind: str
    deadline: date
    start: date
    end: date
    fee: int
    status: str
    needs: tuple[str, ...]
    note: str = ""


@dataclass(frozen=True)
class Alert:
    event: str
    kind: str
    severity: str
    evidence: str

    @property
    def key(self) -> str:
        return f"{self.event}|{self.kind}"

    def to_dict(self) -> dict:
        return {
            "event": self.event,
            "kind": self.kind,
            "severity": self.severity,
            "evidence": self.evidence,
        }


@dataclass
class Sheet:
    alerts: list[Alert] = field(default_factory=list)
    forms: list[dict] = field(default_factory=list)
    notices: list[dict] = field(default_factory=list)
    outside: list[str] = field(default_factory=list)
    next_deadline: str = ""


def make_alert(event: str, kind: str, evidence: str, severity: str | None = None) -> Alert:
    return Alert(event, kind, severity or ALERT_SEVERITY[kind], evidence)


def verdict_for(alerts: list[Alert]) -> str:
    """Missed means a watched deadline is already past.

    Due means a medium or high item needs a person. A low item from a plugin
    is listed and the calendar can still be on track.
    """
    if any(item.severity == "critical" for item in alerts):
        return "missed"
    if any(item.severity in ("high", "medium") for item in alerts):
        return "due"
    return "on_track"


def sort_alerts(alerts: list[Alert]) -> list[Alert]:
    return sorted(
        alerts,
        key=lambda item: (
            -SEVERITY_RANK.get(item.severity, 0),
            item.event,
            item.kind,
        ),
    )
