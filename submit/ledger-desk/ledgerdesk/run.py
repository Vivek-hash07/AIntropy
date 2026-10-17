"""One close: load the export, categorize, reconcile, explain."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from ledgerdesk.books import evaluate
from ledgerdesk.guard import redact
from ledgerdesk.hooks import emit, load_object
from ledgerdesk.load import Refused, load_receipts, load_rules, load_statement, mask_account, parse_date, txns_from_rows
from ledgerdesk.reason import explain
from ledgerdesk.taxonomy import Limits, sort_flags, verdict_for


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    bank: str = "examples/bank.csv"
    rules: str = "examples/rules.csv"
    receipts: str = "examples/receipts.csv"
    statement: str = "examples/statement.json"
    as_of: str = "2026-10-31"
    reasoner: str = "local"
    large_cents: int = 100_000
    receipt_cents: int = 7_500
    extra_loaders: list[str] = field(default_factory=list)
    sinks: list[str] = field(default_factory=lambda: ["stdout"])
    journal_out: str = ""

    def limits(self) -> Limits:
        return Limits(int(self.large_cents), int(self.receipt_cents))


def load_config(path: str | None, base: Path) -> Config:
    if not path:
        return Config()
    full = Path(path)
    if not full.is_absolute():
        full = base / full
    data = json.loads(full.read_text(encoding="utf-8"))
    known = set(Config.__dataclass_fields__)
    return Config(**{key: value for key, value in data.items() if key in known})


def _raw_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise Refused(f"{path.name} has no header")
        return [{(key or "").strip(): (value or "").strip() for key, value in row.items()} for row in reader if any((value or "").strip() for value in row.values())]


def _loaders(config: Config, base: Path) -> list:
    found = []
    for spec in config.extra_loaders:
        obj = load_object(spec, base)

        def _plugin(rows, obj=obj):
            if hasattr(obj, "run"):
                return obj.run(rows)
            return obj(rows)

        found.append(_plugin)
    return found


def run(config: Config, base: Path, *, rows=None, txns=None, rules=None, receipts=None, statement=None, complete=None) -> dict:
    as_of = parse_date(config.as_of)
    if as_of is None:
        raise Refused("as_of must be YYYY-MM-DD")
    if rules is None:
        rules = load_rules(base / config.rules)
    if receipts is None:
        receipts = load_receipts(base / config.receipts)
    if statement is None:
        statement = load_statement(base / config.statement)
    if txns is None:
        if rows is None:
            rows = _raw_rows(base / config.bank)
        for plugin in _loaders(config, base):
            rows = plugin(rows)
        txns = txns_from_rows(rows)
    sheet = evaluate(txns, rules, receipts, statement, as_of, config.limits())
    ordered = sort_flags(sheet.flags)
    note = explain(ordered, statement["closing_cents"], config.reasoner, complete=complete)
    report = {
        "as_of": as_of.isoformat(),
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "account": mask_account(statement["account"]),
        "opening_cents": statement["opening_cents"],
        "closing_cents": statement["closing_cents"],
        "expense_cents": sheet.expense_cents,
        "income_cents": sheet.income_cents,
        "bank_delta_cents": sheet.bank_delta_cents,
        "flags": [item.to_dict() for item in ordered],
        "lines": sheet.lines,
        "journal": sheet.journal,
        "limits": config.limits().to_dict(),
        "reasoner": note["reasoner"],
        "reasoner_note": note["reasoner_note"],
        "guard_notes": note["guard_notes"],
        "cost": note["cost"],
    }
    report = redact(report)
    if note["verdict"] != verdict_for(ordered):
        raise Refused("the verdict drifted from the flags")
    digits = "".join(ch for ch in statement["account"] if ch.isdigit())
    if len(digits) > 4 and digits in json.dumps(report):
        raise Refused("the full account number was published")
    notes = emit(report, config.sinks, base)
    if notes:
        report = dict(report)
        report["guard_notes"] = list(report["guard_notes"]) + notes
    if config.journal_out:
        _write_journal(report["journal"], base, config.journal_out)
    return report


def _write_journal(journal: list[dict], base: Path, target: str) -> None:
    path = Path(target)
    if not path.is_absolute():
        path = base / path
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["date,debit,credit,cents,external_id"]
    for row in journal:
        lines.append(f"{row['date']},{row['debit']},{row['credit']},{row['cents']},{row['external_id']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
