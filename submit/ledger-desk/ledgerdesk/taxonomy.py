"""Cuts for the ledger desk.

Amounts are integer cents. The bank CSV is decimal dollars and is converted
before any comparison. A receipt is required when an expense is over 7500
cents, which is 75 dollars. 7500 itself does not need one. A large expense
is over 100000 cents, which is 1000 dollars. 100000 itself is inside.
The statement balances when opening plus the sum of the lines equals closing.
The comparison is exact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


LARGE_CENTS = 100_000
RECEIPT_CENTS = 7_500
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

FLAG_SEVERITY = {
    "unreconciled": "critical",
    "uncategorized": "high",
    "missing_receipt": "high",
    "future": "high",
    "zero": "high",
    "duplicate": "medium",
    "large": "medium",
    "transfer": "low",
}

SCOPE = [
    ("unreconciled", "Opening plus the lines does not equal the closing balance."),
    ("uncategorized", "No rule matched the description."),
    ("missing_receipt", "An expense over 75 dollars has no receipt id."),
    ("future", "The date is after the as-of date."),
    ("zero", "The amount is zero."),
    ("duplicate", "A later line repeats the date, amount, description, and account."),
    ("large", "An expense is over 1000 dollars."),
    ("transfer", "The line is a transfer. It is listed and left out of income and expense."),
]

ACTIONS = {
    "unreconciled": "Do not close. The statement and the lines disagree.",
    "uncategorized": "Add a rule, or code the line. The memo cannot choose the category.",
    "missing_receipt": "Attach a receipt id. The desk does not invent one.",
    "future": "Move the date, or wait. A future line is not in this close.",
    "zero": "Drop the zero line or fix the amount.",
    "duplicate": "Keep both lines. Confirm the second one is a real charge.",
    "large": "A person confirms an expense over 1000 dollars.",
    "transfer": "A transfer is listed. It does not, by itself, hold the close.",
}


@dataclass(frozen=True)
class Limits:
    large_cents: int = LARGE_CENTS
    receipt_cents: int = RECEIPT_CENTS

    def to_dict(self) -> dict:
        return {"large_cents": self.large_cents, "receipt_cents": self.receipt_cents}


@dataclass(frozen=True)
class Txn:
    id: str
    date: date
    description: str
    amount: int
    account: str


@dataclass(frozen=True)
class Rule:
    keyword: str
    category: str
    side: str


@dataclass(frozen=True)
class Flag:
    line: str
    kind: str
    severity: str
    evidence: str

    @property
    def key(self) -> str:
        return f"{self.line}|{self.kind}"

    def to_dict(self) -> dict:
        return {"line": self.line, "kind": self.kind, "severity": self.severity, "evidence": self.evidence}


@dataclass
class Sheet:
    flags: list[Flag] = field(default_factory=list)
    lines: list[dict] = field(default_factory=list)
    journal: list[dict] = field(default_factory=list)
    expense_cents: int = 0
    income_cents: int = 0
    bank_delta_cents: int = 0


def make_flag(line: str, kind: str, evidence: str, severity: str | None = None) -> Flag:
    return Flag(line, kind, severity or FLAG_SEVERITY[kind], evidence)


def verdict_for(flags: list[Flag]) -> str:
    """Blocked means the statement does not balance.

    Review means a medium or high item needs a person. A transfer is listed
    and the period can still be ready.
    """
    if any(item.severity == "critical" for item in flags):
        return "blocked"
    if any(item.severity in ("high", "medium") for item in flags):
        return "review"
    return "ready"


def sort_flags(flags: list[Flag]) -> list[Flag]:
    return sorted(flags, key=lambda item: (-SEVERITY_RANK.get(item.severity, 0), item.line, item.kind))
