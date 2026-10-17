"""Read a bank export, a rule list, receipts, and a statement.

The bank file is decimal dollars. The statement is integer cents. The memo
column is read and discarded. It cannot choose a category.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path

from ledgerdesk.taxonomy import Rule, Txn


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


MONEY = re.compile(r"\d+(\.\d{1,2})?")


def parse_date(text: str):
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def money_to_cents(text: str) -> int:
    raw = (text or "").strip().replace(",", "")
    sign = 1
    if raw.startswith("-"):
        sign = -1
        raw = raw[1:]
    elif raw.startswith("+"):
        raw = raw[1:]
    if not MONEY.fullmatch(raw):
        raise Refused(f"amount is not decimal dollars: {text}")
    whole, _, frac = raw.partition(".")
    frac = (frac + "00")[:2]
    return sign * (int(whole) * 100 + int(frac))


def mask_account(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) <= 4:
        return "****"
    return ("*" * (len(digits) - 4)) + digits[-4:]


def _rows(path: Path) -> list[dict]:
    if not path.is_file():
        raise Refused(f"missing file: {path.name}")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise Refused(f"{path.name} has no header")
        return [{(key or "").strip(): (value or "").strip() for key, value in row.items()} for row in reader if any((value or "").strip() for value in row.values())]


def load_bank(path: Path) -> list[Txn]:
    rows = _rows(path)
    return txns_from_rows(rows)


def txns_from_rows(rows: list[dict]) -> list[Txn]:
    found = []
    seen = set()
    for index, row in enumerate(rows, start=2):
        for key in ("date", "description", "amount", "account", "external_id"):
            if key not in row or not str(row.get(key) or "").strip():
                raise Refused(f"line {index} is missing {key}")
        when = parse_date(row["date"])
        if when is None:
            raise Refused(f"line {index} has a date that is not YYYY-MM-DD")
        txn_id = row["external_id"].strip()
        if txn_id in seen or "|" in txn_id or any(ch.isspace() for ch in txn_id):
            raise Refused(f"line {index} has an id the desk cannot use")
        seen.add(txn_id)
        found.append(
            Txn(
                id=txn_id,
                date=when,
                description=row["description"].strip(),
                amount=money_to_cents(row["amount"]),
                account=row["account"].strip(),
            )
        )
    return found


def load_rules(path: Path) -> list[Rule]:
    rules = []
    for index, row in enumerate(_rows(path), start=2):
        for key in ("keyword", "category", "side"):
            if not (row.get(key) or "").strip():
                raise Refused(f"rule line {index} is missing {key}")
        side = row["side"].strip()
        if side not in {"expense", "income", "any"}:
            raise Refused(f"rule line {index} has a side the desk does not know")
        rules.append(Rule(row["keyword"].strip().lower(), row["category"].strip(), side))
    return rules


def load_receipts(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    found = {}
    for row in _rows(path):
        txn_id = (row.get("external_id") or "").strip()
        receipt = (row.get("receipt_id") or "").strip()
        if txn_id and receipt:
            found[txn_id] = receipt
    return found


def load_statement(path: Path) -> dict:
    if not path.is_file():
        raise Refused(f"statement is missing: {path.name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refused("statement is not JSON") from exc
    for key in ("opening_cents", "closing_cents", "account"):
        if key not in data:
            raise Refused(f"statement is missing {key}")
    if not isinstance(data["opening_cents"], int) or not isinstance(data["closing_cents"], int):
        raise Refused("statement balances must be integer cents")
    return {
        "opening_cents": data["opening_cents"],
        "closing_cents": data["closing_cents"],
        "account": str(data["account"]).strip(),
    }
