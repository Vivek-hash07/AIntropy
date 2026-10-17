"""Commands: audit, sign, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import sys

from agreedesk.run import ROOT, load_config, run, sign
from agreedesk.taxonomy import SCOPE


EXIT = {"ready": 0, "hold": 1, "blocked": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Agreement desk. It reads a folder of markdown packets, fills the",
        "tokens it already knows, checks the clauses a type requires, and",
        "treats a signature as the sha256 of that filled text.",
        "Four steps share one JSON report. Any one of them can be replaced.",
        "",
        "1. Load. Read the profile, the packets, and the signature file.",
        "   A packet without front matter is refused.",
        "2. Score. A clause counts only as [[clause:name]]. Fill company,",
        "   address, signatory, product, and counterparty. Leave every other",
        "   token. Hash the filled text. Drop the body.",
        "3. Reason. A local rule writes the verdict. A cloud note can rewrite",
        "   the sentences. It cannot change the verdict or a hash.",
        "4. Sink. Redact keys. Print the report, write a file, or POST it.",
        "   sign appends one hash. It refuses a signer who is not listed,",
        "   an open placeholder, and a packet with no parties clause.",
        "",
        "Verdicts: ready (exit 0), hold (1), blocked (2), refused (3).",
        "A low item is not in the catalog. A medium or high item is hold.",
        "A bad hash, a past end date, or missing parties is blocked.",
        "",
        "Flags:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:16} {text}")
    lines += [
        "",
        "Types: nda, msa, order, dpa, contractor, offer. A hook can add one.",
        "The end date on the as-of date is still inside the term.",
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
            "Type. A file the operator trusts:",
            "  \"extra_types\": \"examples/custom_type.py:clauses\"",
            "  clauses() returns {type: [required clause names]}.",
            "  The example adds sow, which requires fees.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in the",
            "  environment. openrouter posts to api.openrouter.ai.",
            "",
            "Sink.",
            "  stdout                         print the report",
            "  file:results/last.json         write it",
            "  webhook                        POST to AGREEDESK_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report)",
            "",
            "sign --id nda-acme --signer \"Ada Okonkwo\" appends a hash.",
            "The webhook body is JSON. If AGREEDESK_WEBHOOK_SECRET is set, the",
            "request carries X-Agreedesk-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agreedesk")
    sub = parser.add_subparsers(dest="cmd", required=True)

    audit_parser = sub.add_parser("audit", help="score the packet folder")
    audit_parser.add_argument("--config")
    audit_parser.add_argument("--as-of")
    audit_parser.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    audit_parser.add_argument("--sink", action="append", default=None)

    sign_parser = sub.add_parser("sign", help="append one signature hash")
    sign_parser.add_argument("--config")
    sign_parser.add_argument("--id", required=True)
    sign_parser.add_argument("--signer", required=True)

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
        from agreedesk.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  hashes {metrics['hash_accuracy']:.3f}  "
            f"guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1
    if args.cmd == "sign":
        config = load_config(args.config, ROOT)
        try:
            record = sign(config, ROOT, args.id, args.signer)
        except Exception as exc:
            print(getattr(exc, "reason", None) or str(exc), file=sys.stderr)
            return EXIT["refused"]
        print(f"signed {record['id']} {record['signer']}")
        return 0

    config = load_config(args.config, ROOT)
    if args.as_of:
        config.as_of = args.as_of
    if args.reasoner:
        config.reasoner = args.reasoner
    if args.sink is not None:
        config.sinks = args.sink
    try:
        report = run(config, ROOT)
    except Exception as exc:
        print(getattr(exc, "reason", None) or str(exc), file=sys.stderr)
        return EXIT["refused"]
    print(f"{report['verdict']}  flags {len(report['flags'])}  packets {len(report['packets'])}")
    return EXIT[report["verdict"]]
