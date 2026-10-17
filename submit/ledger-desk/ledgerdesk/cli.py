"""Commands: close, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import sys

from ledgerdesk.run import ROOT, load_config, run
from ledgerdesk.taxonomy import SCOPE


EXIT = {"ready": 0, "review": 1, "blocked": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Ledger desk. It reads a bank export, codes each line from a rule",
        "list, and says whether the period can close. The statement is the",
        "balance. A memo cannot move it.",
        "Four steps share one JSON report. Any one of them can be replaced.",
        "",
        "1. Load. Read the bank CSV, the rules, the receipts, and the statement.",
        "   The bank file is decimal dollars. The statement is integer cents.",
        "   The memo column is discarded.",
        "2. Code. The first matching rule wins. Reconcile opening plus the",
        "   lines against the closing balance. Mask the account to the last four.",
        "3. Reason. A local rule writes the verdict. A cloud note can rewrite",
        "   the sentences. It cannot change the verdict or the closing balance.",
        "4. Sink. Redact keys. Print the report, write a file, or POST it.",
        "   The journal CSV is a separate file.",
        "",
        "Verdicts: ready (exit 0), review (1), blocked (2), refused (3).",
        "A transfer is listed and the period can still close.",
        "A statement that does not balance is blocked.",
        "",
        "Flags:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:18} {text}")
    lines += [
        "",
        "A receipt is required over 75 dollars. A large expense is over 1000.",
        "The figure at the cap is inside. The comparisons are strict.",
        "",
        "Keys: CLAUDE_KEY is for `claude -p` and is not sent to an Anthropic API.",
        "OpenRouter is the cloud path that can run when that binary is absent.",
        "The default reasoner is local and does not need a key.",
    ]
    return "\n".join(lines)


def hooks() -> str:
    return "\n".join(
        [
            "Three hooks.",
            "",
            "Loader. A file the operator trusts:",
            "  \"extra_loaders\": [\"examples/custom_loader.py:DropPending\"]",
            "  DropPending.run(rows) returns the rows to keep.",
            "  It runs before the amounts are parsed. The example drops a",
            "  description that contains PENDING.",
            "",
            "Cuts. large_cents and receipt_cents. The fixture uses 100000 and 7500.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in the",
            "  environment. openrouter posts to api.openrouter.ai.",
            "",
            "Sink.",
            "  stdout                         print the report",
            "  file:results/last.json         write it",
            "  webhook                        POST to LEDGERDESK_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report)",
            "",
            "Set journal_out to also write the journal CSV.",
            "The webhook body is JSON. If LEDGERDESK_WEBHOOK_SECRET is set, the",
            "request carries X-Ledgerdesk-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ledgerdesk")
    sub = parser.add_subparsers(dest="cmd", required=True)

    close_parser = sub.add_parser("close", help="categorize and reconcile one period")
    close_parser.add_argument("--config")
    close_parser.add_argument("--as-of")
    close_parser.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    close_parser.add_argument("--sink", action="append", default=None)
    close_parser.add_argument("--journal-out")

    sub.add_parser("benchmark", help="run the fixture and write results/")
    sub.add_parser("explain", help="print the workflow")
    sub.add_parser("hooks", help="print the extension points")

    args = parser.parse_args(argv)
    if args.cmd == "explain":
        print(explain())
        return 0
    if args.cmd == "hooks":
        print(hooks())
        return 0
    if args.cmd == "benchmark":
        from ledgerdesk.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  balance {metrics['balance_accuracy']:.3f}  "
            f"guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1

    config = load_config(args.config, ROOT)
    if args.as_of:
        config.as_of = args.as_of
    if args.reasoner:
        config.reasoner = args.reasoner
    if args.sink is not None:
        config.sinks = args.sink
    if args.journal_out:
        config.journal_out = args.journal_out
    try:
        report = run(config, ROOT)
    except Exception as exc:
        print(getattr(exc, "reason", None) or str(exc), file=sys.stderr)
        return EXIT["refused"]
    print(
        f"{report['verdict']}  flags {len(report['flags'])}  "
        f"expense {report['expense_cents']}  income {report['income_cents']}"
    )
    return EXIT[report["verdict"]]
