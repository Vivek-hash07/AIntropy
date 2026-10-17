"""Read a folder of markdown packets and a signature file.

The body after the front matter is the text. A signature is a name and a
sha256. The desk does not send the packet anywhere.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from agreedesk.taxonomy import FILLABLE, Packet, Signature


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


FRONT = re.compile(r"---\n(.*?)\n---\n(.*)", re.S)
TOKEN = re.compile(r"\{\{([a-z0-9_]+)\}\}")
CLAUSE = re.compile(r"\[\[clause:([a-z0-9_]+)\]\]")


def parse_date(text: str):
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
    for key in ("company", "address", "signatory"):
        if not str(data.get(key) or "").strip():
            raise Refused(f"company profile is missing {key}")
    return {
        "company": str(data["company"]).strip(),
        "address": str(data["address"]).strip(),
        "signatory": str(data["signatory"]).strip(),
        "product": str(data.get("product") or "").strip(),
        "email": str(data.get("email") or "").strip(),
    }


def _front(text: str, name: str) -> tuple[dict, str]:
    match = FRONT.match(text.strip() + "\n")
    if match is None:
        raise Refused(f"{name} has no front matter")
    fields = {}
    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        if ":" not in line:
            raise Refused(f"{name} has a front-matter line without a colon")
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()
    return fields, match.group(2).strip() + "\n"


def packet_from_text(text: str, name: str) -> Packet:
    fields, body = _front(text, name)
    for key in ("id", "type", "counterparty", "status"):
        if not fields.get(key):
            raise Refused(f"{name} is missing {key}")
    packet_id = fields["id"]
    if any(ch.isspace() for ch in packet_id) or "|" in packet_id:
        raise Refused(f"{name} has an id the desk cannot use")
    end_text = fields.get("end", "")
    end = None
    if end_text:
        end = parse_date(end_text)
        if end is None:
            raise Refused(f"{name} has an end date that is not YYYY-MM-DD")
    signers = tuple(part.strip() for part in fields.get("signers", "").split(",") if part.strip())
    return Packet(
        id=packet_id,
        type=fields["type"],
        counterparty=fields["counterparty"],
        status=fields["status"],
        end=end,
        signers=signers,
        body=body,
    )


def load_packets(folder: Path) -> list[Packet]:
    if not folder.is_dir():
        raise Refused(f"packet folder is missing: {folder.name}")
    packets = []
    seen = set()
    for path in sorted(folder.glob("*.md")):
        packet = packet_from_text(path.read_text(encoding="utf-8"), path.name)
        if packet.id in seen:
            raise Refused(f"packet id {packet.id} is repeated")
        seen.add(packet.id)
        packets.append(packet)
    if not packets:
        raise Refused("the folder has no packets")
    return packets


def load_signatures(path: Path) -> list[Signature]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refused("signatures file is not JSON") from exc
    if not isinstance(data, list):
        raise Refused("signatures file must be a list")
    found = []
    for item in data:
        if not isinstance(item, dict):
            raise Refused("a signature must be an object")
        for key in ("id", "signer", "sha256"):
            if not str(item.get(key) or "").strip():
                raise Refused(f"a signature is missing {key}")
        found.append(Signature(str(item["id"]).strip(), str(item["signer"]).strip(), str(item["sha256"]).strip()))
    return found


def fill(body: str, company: dict, counterparty: str) -> str:
    values = {
        "company": company.get("company", ""),
        "address": company.get("address", ""),
        "signatory": company.get("signatory", ""),
        "product": company.get("product", ""),
        "counterparty": counterparty,
    }

    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key in FILLABLE and values.get(key):
            return values[key]
        return match.group(0)

    return TOKEN.sub(replace, body)


def canonical(text: str) -> str:
    lines = [line.rstrip() for line in text.strip().splitlines()]
    return "\n".join(lines) + "\n"


def digest(text: str) -> str:
    return hashlib.sha256(canonical(text).encode("utf-8")).hexdigest()


def clauses_in(body: str) -> set[str]:
    return set(CLAUSE.findall(body))


def placeholders_in(text: str) -> list[str]:
    return sorted(set(TOKEN.findall(text)))
