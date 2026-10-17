"""Score a folder of packets.

The body is filled from the profile, hashed, and then dropped. A sentence
in the body cannot add a clause. Only [[clause:name]] counts.
"""

from __future__ import annotations

from datetime import date

from agreedesk.load import clauses_in, digest, fill, placeholders_in
from agreedesk.taxonomy import REQUIRED, SEALED, STATUSES, Flag, Packet, Sheet, Signature, make_flag


def _missing(packet: Packet, required: dict[str, tuple[str, ...]]) -> list[str] | None:
    needed = required.get(packet.type)
    if needed is None:
        return None
    present = clauses_in(packet.body)
    return sorted(set(needed) - present)


def evaluate(
    packets: list[Packet],
    company: dict,
    signatures: list[Signature],
    as_of: date,
    extra_types: dict[str, tuple[str, ...]],
) -> Sheet:
    required = dict(REQUIRED)
    required.update(extra_types)
    flags: list[Flag] = []
    rows = []
    hashes = []
    by_pair: dict[tuple[str, str], list[str]] = {}

    for packet in packets:
        filled = fill(packet.body, company, packet.counterparty)
        body_hash = digest(filled)
        hashes.append(body_hash)
        records = [item for item in signatures if item.packet == packet.id]
        valid = {item.signer for item in records if item.sha256 == body_hash}
        if packet.status not in STATUSES:
            flags.append(make_flag(packet.id, "bad_status", packet.status))
        if packet.type not in required:
            flags.append(make_flag(packet.id, "bad_type", packet.type))
            missing: list[str] = []
        else:
            missing = _missing(packet, required) or []
            if missing:
                severity = "critical" if "parties" in missing else "high"
                flags.append(make_flag(packet.id, "missing_clause", ",".join(missing), severity))
        left = placeholders_in(filled)
        if left:
            flags.append(make_flag(packet.id, "placeholder", ",".join(left)))
        if packet.status in SEALED and any(item.sha256 != body_hash for item in records):
            flags.append(make_flag(packet.id, "tamper", "a stored hash does not match the text"))
        absent = [name for name in packet.signers if name not in valid]
        if packet.status == "signed" and absent:
            flags.append(make_flag(packet.id, "unsigned", ",".join(absent), "critical"))
        elif packet.status == "out_for_signature" and absent:
            flags.append(make_flag(packet.id, "unsigned", ",".join(absent)))
        if packet.status in SEALED and packet.end is not None and packet.end < as_of:
            flags.append(make_flag(packet.id, "expired", packet.end.isoformat()))
        if packet.status == "declined":
            flags.append(make_flag(packet.id, "declined", packet.counterparty))
        if packet.status != "declined" and packet.type in required:
            by_pair.setdefault((packet.type, packet.counterparty), []).append(packet.id)
        rows.append(
            {
                "id": packet.id,
                "type": packet.type,
                "status": packet.status,
                "counterparty": packet.counterparty,
                "hash": body_hash,
                "missing": missing,
                "signed_by": sorted(valid),
            }
        )

    for ids in by_pair.values():
        ordered = sorted(ids)
        if len(ordered) < 2:
            continue
        flags.append(make_flag(f"{ordered[0]}|{ordered[1]}", "duplicate", ordered[1]))

    rows.sort(key=lambda item: item["id"])
    return Sheet(flags=flags, packets=rows, hashes=sorted(item["hash"] for item in rows))


def can_sign(packet: Packet, signer: str, company: dict, required: dict[str, tuple[str, ...]]) -> str | None:
    if signer not in packet.signers:
        return "that signer is not on the packet"
    if packet.type not in required:
        return "that type is not in the catalog"
    missing = _missing(packet, required) or []
    if "parties" in missing:
        return "the parties clause is missing"
    filled = fill(packet.body, company, packet.counterparty)
    if placeholders_in(filled):
        return "a placeholder is still open"
    return None
