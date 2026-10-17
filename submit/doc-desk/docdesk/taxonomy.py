"""Cuts for the doc desk.

A documented call matches the code when the names inside the parentheses are
the same list, in the same order. Defaults and a bare star are not part of
that list. A name in README.md or in a path that contains quickstart is a
break when the symbol is gone. The same name elsewhere is stale.
"""

from __future__ import annotations

from dataclasses import dataclass, field


SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

FLAG_SEVERITY = {
    "removed": "high",
    "stale_signature": "high",
    "undocumented": "medium",
    "dead_link": "medium",
    "private_call": "low",
}

SCOPE = [
    ("removed", "A doc calls a function the code does not define. Critical in a README or a quickstart."),
    ("stale_signature", "The names inside the parentheses are not the code's names."),
    ("undocumented", "A public function is not mentioned in any doc."),
    ("dead_link", "A relative link does not point at a file in the checkout."),
    ("private_call", "A doc tells the reader to call a function whose name starts with an underscore."),
]

ACTIONS = {
    "removed": "Delete the call, or put the function back. The desk does not invent a body.",
    "stale_signature": "Replace the documented parameter list with the one in the code.",
    "undocumented": "Mention the function in a doc, or stop exporting it.",
    "dead_link": "Point the link at a file that exists, or remove it.",
    "private_call": "Stop documenting a private function. It is listed and does not, by itself, make the docs stale.",
}


@dataclass(frozen=True)
class Symbol:
    path: str
    name: str
    params: tuple[str, ...]
    doc: str

    @property
    def signature(self) -> str:
        return f"{self.name}({', '.join(self.params)})"


@dataclass(frozen=True)
class Flag:
    file: str
    symbol: str
    kind: str
    severity: str
    evidence: str

    @property
    def key(self) -> str:
        return f"{self.file}|{self.symbol}|{self.kind}"

    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "symbol": self.symbol,
            "kind": self.kind,
            "severity": self.severity,
            "evidence": self.evidence,
        }


@dataclass
class Sheet:
    flags: list[Flag] = field(default_factory=list)
    updates: list[dict] = field(default_factory=list)
    symbols: list[Symbol] = field(default_factory=list)


def make_flag(file: str, symbol: str, kind: str, evidence: str, severity: str | None = None) -> Flag:
    return Flag(file, symbol, kind, severity or FLAG_SEVERITY[kind], evidence)


def verdict_for(flags: list[Flag]) -> str:
    """Broken means a README or a quickstart names a function that is gone.

    Stale means a medium or high item needs a person. A low item is listed
    and the docs can still be current.
    """
    if any(item.severity == "critical" for item in flags):
        return "broken"
    if any(item.severity in ("high", "medium") for item in flags):
        return "stale"
    return "current"


def sort_flags(flags: list[Flag]) -> list[Flag]:
    return sorted(flags, key=lambda item: (-SEVERITY_RANK.get(item.severity, 0), item.file, item.symbol, item.kind))


def removed_severity(path: str) -> str:
    name = path.lower()
    if name.endswith("readme.md") or "quickstart" in name:
        return "critical"
    return "high"
