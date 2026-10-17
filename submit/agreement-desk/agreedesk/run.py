"""One run: load the folder, score it, explain it. sign appends one hash."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from agreedesk.audit import can_sign, evaluate
from agreedesk.guard import redact
from agreedesk.hooks import emit, load_object
from agreedesk.load import Refused, digest, fill, load_company, load_packets, load_signatures, packet_from_text, parse_date
from agreedesk.reason import explain
from agreedesk.taxonomy import REQUIRED, sort_flags, verdict_for


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    company: str = "examples/company.json"
    packets: str = "examples/contracts"
    signatures: str = "examples/signatures.json"
    as_of: str = "2026-10-17"
    reasoner: str = "local"
    extra_types: str = ""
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


def _types(config: Config, base: Path) -> dict[str, tuple[str, ...]]:
    if not config.extra_types:
        return {}
    obj = load_object(config.extra_types, base)
    data = obj() if callable(obj) else obj
    return {str(key): tuple(value) for key, value in data.items()}


def run(config: Config, base: Path, *, company=None, packets=None, signatures=None, complete=None) -> dict:
    as_of = parse_date(config.as_of)
    if as_of is None:
        raise Refused("as_of must be YYYY-MM-DD")
    if company is None:
        company = load_company(base / config.company)
    if packets is None:
        packets = load_packets(base / config.packets)
    if signatures is None:
        signatures = load_signatures(base / config.signatures)
    sheet = evaluate(packets, company, signatures, as_of, _types(config, base))
    ordered = sort_flags(sheet.flags)
    note = explain(ordered, sheet.hashes, config.reasoner, complete=complete)
    report = {
        "as_of": as_of.isoformat(),
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "flags": [item.to_dict() for item in ordered],
        "packets": sheet.packets,
        "hashes": sheet.hashes,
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
    return report


def sign(config: Config, base: Path, packet_id: str, signer: str) -> dict:
    company = load_company(base / config.company)
    packets = load_packets(base / config.packets)
    packet = next((item for item in packets if item.id == packet_id), None)
    if packet is None:
        raise Refused(f"no packet {packet_id}")
    required = dict(REQUIRED)
    required.update(_types(config, base))
    reason = can_sign(packet, signer, company, required)
    if reason:
        raise Refused(reason)
    body_hash = digest(fill(packet.body, company, packet.counterparty))
    path = base / config.signatures
    current = []
    if path.is_file():
        current = json.loads(path.read_text(encoding="utf-8"))
    for item in current:
        if item.get("id") == packet_id and item.get("signer") == signer:
            if item.get("sha256") == body_hash:
                return item
            raise Refused("that signer already has a different hash")
    record = {"id": packet_id, "signer": signer, "sha256": body_hash}
    current.append(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    return record


def packet_text(text: str, name: str = "packet.md"):
    return packet_from_text(text, name)
