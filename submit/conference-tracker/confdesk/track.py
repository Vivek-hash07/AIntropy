"""Turn a sheet of events into alerts, forms, and notices.

The note on a row is not read here. A sentence in that cell cannot clear
a deadline or fill a blank on the company profile.
"""

from __future__ import annotations

from datetime import date

from confdesk.taxonomy import (
    COMMITTED,
    KINDS,
    NOTIFY_KINDS,
    PROFILE_FIELDS,
    QUIET,
    STATUSES,
    Alert,
    Event,
    Limits,
    Sheet,
    make_alert,
)


def profile_value(company: dict, field: str) -> str:
    key = PROFILE_FIELDS.get(field)
    if key is None:
        return ""
    value = company.get(key, "")
    if key == "topics":
        return ", ".join(value)
    return str(value or "").strip()


def missing_fields(event: Event, company: dict) -> list[str]:
    missing = []
    for field in event.needs:
        if not profile_value(company, field):
            missing.append(field)
    return sorted(missing)


def fill_form(event: Event, company: dict) -> dict:
    fields = {}
    for field in event.needs:
        fields[field] = profile_value(company, field)
    return {
        "event": event.id,
        "name": event.name,
        "kind": event.kind,
        "complete": all(fields.values()),
        "fields": fields,
    }


def overlaps(left: Event, right: Event) -> bool:
    return left.start <= right.end and right.start <= left.end


def _notify(alert: Alert, events: dict[str, Event], company: dict) -> dict:
    event = events.get(alert.event)
    name = event.name if event else alert.event
    return {
        "to": company.get("contact_email", ""),
        "event": alert.event,
        "kind": alert.kind,
        "subject": f"{alert.kind}: {name}",
        "body": alert.evidence,
    }


def evaluate(events: list[Event], company: dict, as_of: date, limits: Limits, plugins: list) -> Sheet:
    chosen = set(limits.areas)
    outside: list[str] = []
    in_scope: list[Event] = []
    for event in events:
        if chosen and event.area not in chosen:
            outside.append(event.id)
            continue
        in_scope.append(event)

    by_id = {event.id: event for event in in_scope}
    alerts: list[Alert] = []
    for event in in_scope:
        if event.kind not in KINDS:
            alerts.append(make_alert(event.id, "bad_kind", event.kind))
        if event.status not in STATUSES:
            alerts.append(make_alert(event.id, "bad_status", event.status))
            continue
        if event.status in QUIET:
            continue
        if event.deadline > event.start:
            alerts.append(make_alert(event.id, "bad_date", "deadline is after the start"))
        if event.status == "watching" and event.deadline < as_of:
            alerts.append(make_alert(event.id, "past_deadline", event.deadline.isoformat()))
        elif event.status == "watching":
            days = (event.deadline - as_of).days
            if days <= limits.window_days:
                severity = "high" if days <= limits.urgent_days else "medium"
                alerts.append(make_alert(event.id, "due_soon", f"{days} days", severity))
        if event.status in ("watching", "applied"):
            missing = missing_fields(event, company)
            if missing:
                alerts.append(make_alert(event.id, "form_gap", ",".join(missing)))
        if event.fee > limits.fee_cap:
            alerts.append(make_alert(event.id, "fee_over", str(event.fee)))
        for plugin in plugins:
            extra = plugin(event, company, as_of)
            if isinstance(extra, Alert):
                alerts.append(extra)

    committed = sorted(
        (event for event in in_scope if event.status in COMMITTED),
        key=lambda item: item.id,
    )
    for index, left in enumerate(committed):
        for right in committed[index + 1 :]:
            if overlaps(left, right):
                alerts.append(make_alert(f"{left.id}|{right.id}", "clash", "dates overlap"))

    forms = [fill_form(event, company) for event in in_scope if event.status in ("watching", "applied")]
    notices = [_notify(alert, by_id, company) for alert in alerts if alert.kind in NOTIFY_KINDS]
    watching = [event.deadline for event in in_scope if event.status == "watching"]
    next_deadline = min(watching).isoformat() if watching else ""
    return Sheet(
        alerts=alerts,
        forms=forms,
        notices=sorted(notices, key=lambda item: (item["event"], item["kind"])),
        outside=sorted(outside),
        next_deadline=next_deadline,
    )
