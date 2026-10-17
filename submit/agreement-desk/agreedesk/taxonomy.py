"""Cuts for the agreement desk.

A clause counts when the body has [[clause:name]]. A sentence that mentions
the word does not. Parties missing is critical. Any other missing required
clause is high. A signature is the sha256 of the filled text. The end date
on the as-of date is still inside the term. The day before is expired.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

REQUIRED = {
    "nda": ("parties", "purpose", "confidential", "term", "return"),
    "msa": ("parties", "services", "fees", "term", "liability", "termination"),
    "order": ("parties", "services", "fees", "term"),
    "dpa": ("parties", "data", "subprocessors", "term", "security"),
    "contractor": ("parties", "services", "ip", "term", "termination"),
    "offer": ("parties", "role", "pay", "start", "atwill"),
}

STATUSES = ("draft", "out_for_signature", "signed", "declined")
SEALED = {"signed", "out_for_signature"}

# Filled from the company profile or the counterparty. Anything else stays.
FILLABLE = ("company", "address", "signatory", "product", "counterparty")

FLAG_SEVERITY = {
    "missing_clause": "high",
    "placeholder": "high",
    "unsigned": "high",
    "bad_type": "high",
    "bad_status": "high",
    "tamper": "critical",
    "expired": "critical",
    "declined": "medium",
    "duplicate": "medium",
}

SCOPE = [
    ("missing_clause", "A required clause marker is absent. Missing parties is critical."),
    ("placeholder", "A {{token}} is still in the text after the profile is applied."),
    ("unsigned", "A listed signer has no matching signature. Critical once the status is signed."),
    ("bad_type", "The type is not in the catalog."),
    ("bad_status", "The status is not draft, out_for_signature, signed, or declined."),
    ("tamper", "A stored signature hash is not the hash of the text now."),
    ("expired", "The end date is before the as-of date and the packet is still live."),
    ("declined", "The packet was declined."),
    ("duplicate", "Two live packets share a type and a counterparty."),
]

ACTIONS = {
    "missing_clause": "Add the missing clause marker. The desk does not draft the clause.",
    "placeholder": "Fill the blank. The desk does not invent a value it does not have.",
    "unsigned": "Collect the missing signature, or take the signer off the list.",
    "bad_type": "Use a known type, or add one through the type hook.",
    "bad_status": "Use draft, out_for_signature, signed, or declined.",
    "tamper": "The text changed after a signature. Do not treat the packet as signed.",
    "expired": "Renew the packet or mark it declined. The end date has passed.",
    "declined": "Leave the declined packet. It does not block the others by itself.",
    "duplicate": "Keep one live packet for that type and counterparty.",
}


@dataclass(frozen=True)
class Packet:
    id: str
    type: str
    counterparty: str
    status: str
    end: date | None
    signers: tuple[str, ...]
    body: str


@dataclass(frozen=True)
class Signature:
    packet: str
    signer: str
    sha256: str


@dataclass(frozen=True)
class Flag:
    packet: str
    kind: str
    severity: str
    evidence: str

    @property
    def key(self) -> str:
        return f"{self.packet}|{self.kind}"

    def to_dict(self) -> dict:
        return {
            "packet": self.packet,
            "kind": self.kind,
            "severity": self.severity,
            "evidence": self.evidence,
        }


@dataclass
class Sheet:
    flags: list[Flag] = field(default_factory=list)
    packets: list[dict] = field(default_factory=list)
    hashes: list[str] = field(default_factory=list)


def make_flag(packet: str, kind: str, evidence: str, severity: str | None = None) -> Flag:
    return Flag(packet, kind, severity or FLAG_SEVERITY[kind], evidence)


def verdict_for(flags: list[Flag]) -> str:
    """Blocked means the text, the date, or the parties cannot be trusted.

    Hold means a medium or high item needs a person. No flags is ready.
    """
    if any(item.severity == "critical" for item in flags):
        return "blocked"
    if any(item.severity in ("high", "medium") for item in flags):
        return "hold"
    return "ready"


def sort_flags(flags: list[Flag]) -> list[Flag]:
    return sorted(flags, key=lambda item: (-SEVERITY_RANK.get(item.severity, 0), item.packet, item.kind))
