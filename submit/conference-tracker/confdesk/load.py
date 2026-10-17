"""Read the company profile and the event sheet.

Dates are text YYYY-MM-DD. Fees are whole dollars. A blank fee is 0.
The note on a row is kept for the file and is not published.
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from pathlib import Path

from confdesk.taxonomy import Event


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


REQUIRED_PROFILE = ("company", "contact_email", "topics")
EVENT_COLUMNS = (
    "id",
    "name",
    "area",
    "kind",
    "deadline",
    "start",
    "end",
    "fee",
    "status",
    "needs",
    "note",
)


def parse_date(text: str) -> date | None:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def load_company(path: Path) -> dict:
    if not path.is_file():
        raise Refused(f"company profile is missing: {path.name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refused("company profile is not JSON") from exc
    if not isinstance(data, dict):
        raise Refused("company profile must be an object")
    for key in REQUIRED_PROFILE:
        if key not in data:
            raise Refused(f"company profile is missing {key}")
    topics = data.get("topics") or []
    if isinstance(topics, str):
        topics = [part.strip() for part in topics.split("|") if part.strip()]
    if not isinstance(topics, list) or any(not isinstance(item, str) for item in topics):
        raise Refused("topics must be a list of strings")
    profile = {
        "company": str(data.get("company") or "").strip(),
        "website": str(data.get("website") or "").strip(),
        "one_liner": str(data.get("one_liner") or "").strip(),
        "product": str(data.get("product") or "").strip(),
        "contact_name": str(data.get("contact_name") or "").strip(),
        "contact_email": str(data.get("contact_email") or "").strip(),
        "contact_title": str(data.get("contact_title") or "").strip(),
        "city": str(data.get("city") or "").strip(),
        "country": str(data.get("country") or "").strip(),
        "topics": tuple(item.strip() for item in topics if item.strip()),
    }
    if not profile["company"] or not profile["contact_email"]:
        raise Refused("company and contact_email cannot be blank")
    return profile


def parse_fee(text: str) -> int:
    raw = (text or "").strip()
    if not raw:
        return 0
    if not raw.isdigit():
        raise Refused(f"fee must be a whole number of dollars, got {raw}")
    return int(raw)


def row_to_event(row: dict, line_no: int) -> Event:
    missing = [name for name in ("id", "name", "area", "kind", "deadline", "start", "status") if not (row.get(name) or "").strip()]
    if missing:
        raise Refused(f"line {line_no} is missing {', '.join(missing)}")
    event_id = row["id"].strip()
    if any(ch.isspace() for ch in event_id) or "|" in event_id:
        raise Refused(f"line {line_no} has an id the desk cannot use")
    deadline = parse_date(row.get("deadline", ""))
    start = parse_date(row.get("start", ""))
    if deadline is None or start is None:
        raise Refused(f"line {line_no} has a date that is not YYYY-MM-DD")
    end_text = (row.get("end") or "").strip()
    end = start if not end_text else parse_date(end_text)
    if end is None:
        raise Refused(f"line {line_no} has an end date that is not YYYY-MM-DD")
    if end < start:
        raise Refused(f"line {line_no} ends before it starts")
    needs_text = (row.get("needs") or "").strip()
    needs = tuple(part.strip() for part in needs_text.split("|") if part.strip()) if needs_text else ()
    return Event(
        id=event_id,
        name=row["name"].strip(),
        area=row["area"].strip(),
        kind=row["kind"].strip(),
        deadline=deadline,
        start=start,
        end=end,
        fee=parse_fee(row.get("fee") or ""),
        status=row["status"].strip(),
        needs=needs,
        note=(row.get("note") or "").strip(),
    )


def load_events(path: Path) -> list[Event]:
    if not path.is_file():
        raise Refused(f"event sheet is missing: {path.name}")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise Refused("event sheet has no header")
        header = [name.strip() for name in reader.fieldnames]
        for name in EVENT_COLUMNS:
            if name not in header:
                raise Refused(f"event sheet is missing the {name} column")
        events = []
        seen = set()
        for index, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            event = row_to_event(row, index)
            if event.id in seen:
                raise Refused(f"event id {event.id} is repeated")
            seen.add(event.id)
            events.append(event)
    return events


def events_from_rows(rows: list[dict]) -> list[Event]:
    events = []
    seen = set()
    for index, row in enumerate(rows, start=2):
        event = row_to_event(row, index)
        if event.id in seen:
            raise Refused(f"event id {event.id} is repeated")
        seen.add(event.id)
        events.append(event)
    return events
