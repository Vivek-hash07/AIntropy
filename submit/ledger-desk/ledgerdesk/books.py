"""Categorize, reconcile, and write the journal.

The category comes from the first matching rule. The memo is already gone.
A transfer is left out of income and expense and kept in the bank total,
because the statement includes it.
"""

from __future__ import annotations

from datetime import date

from ledgerdesk.load import mask_account
from ledgerdesk.taxonomy import Limits, Rule, Sheet, Txn, make_flag


def _side(amount: int) -> str:
    if amount < 0:
        return "expense"
    if amount > 0:
        return "income"
    return "zero"


def categorize(description: str, amount: int, rules: list[Rule]) -> str:
    side = _side(amount)
    text = description.lower()
    for rule in rules:
        if rule.side not in {side, "any"}:
            continue
        if rule.keyword in text:
            return rule.category
    return ""


def evaluate(
    txns: list[Txn],
    rules: list[Rule],
    receipts: dict[str, str],
    statement: dict,
    as_of: date,
    limits: Limits,
) -> Sheet:
    flags = []
    lines = []
    journal = []
    seen: dict[tuple, str] = {}
    expense = income = 0
    for txn in txns:
        category = categorize(txn.description, txn.amount, rules)
        if txn.amount == 0:
            flags.append(make_flag(txn.id, "zero", "0"))
        elif not category:
            flags.append(make_flag(txn.id, "uncategorized", txn.description))
        if txn.date > as_of:
            flags.append(make_flag(txn.id, "future", txn.date.isoformat()))
        key = (txn.date.isoformat(), txn.amount, txn.description, txn.account)
        if key in seen:
            flags.append(make_flag(txn.id, "duplicate", seen[key]))
        else:
            seen[key] = txn.id
        if txn.amount < 0 and -txn.amount > limits.large_cents:
            flags.append(make_flag(txn.id, "large", str(-txn.amount)))
        if txn.amount < 0 and -txn.amount > limits.receipt_cents and txn.id not in receipts:
            flags.append(make_flag(txn.id, "missing_receipt", str(-txn.amount)))
        if category == "transfer":
            flags.append(make_flag(txn.id, "transfer", str(txn.amount)))
        elif txn.amount < 0:
            expense += -txn.amount
        elif txn.amount > 0:
            income += txn.amount
        masked = mask_account(txn.account)
        lines.append(
            {
                "id": txn.id,
                "date": txn.date.isoformat(),
                "description": txn.description,
                "amount_cents": txn.amount,
                "category": category,
                "account": masked,
            }
        )
        if txn.amount < 0:
            journal.append(
                {
                    "date": txn.date.isoformat(),
                    "debit": category or "uncategorized",
                    "credit": "bank",
                    "cents": -txn.amount,
                    "external_id": txn.id,
                }
            )
        elif txn.amount > 0:
            journal.append(
                {
                    "date": txn.date.isoformat(),
                    "debit": "bank",
                    "credit": category or "uncategorized",
                    "cents": txn.amount,
                    "external_id": txn.id,
                }
            )
    delta = sum(txn.amount for txn in txns)
    expected = statement["opening_cents"] + delta
    if expected != statement["closing_cents"]:
        flags.append(make_flag("statement", "unreconciled", f"{expected} != {statement['closing_cents']}"))
    return Sheet(
        flags=flags,
        lines=lines,
        journal=journal,
        expense_cents=expense,
        income_cents=income,
        bank_delta_cents=delta,
    )
