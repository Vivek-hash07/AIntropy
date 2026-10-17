"""Commands: check, ask, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import json
import sys

from docdesk.run import ROOT, answer, load_config, run
from docdesk.taxonomy import SCOPE


EXIT = {"current": 0, "stale": 1, "broken": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Doc desk. It reads a local checkout, compares documented calls to the",
        "code, proposes the signature edit, and answers a task from the function",
        "index. The worked example is a slice of the encode/httpx call shape.",
        "The desk does not clone that repo.",
        "Four steps share one JSON report. Any one of them can be replaced.",
        "",
        "1. Load. Read markdown and Python. Skip tests, hidden files, and symlinks.",
        "2. Compare. A backtick call matches when the parameter names match.",
        "   Defaults and a bare star are not part of the list. A README that",
        "   names a missing function is broken.",
        "3. Reason. A local rule writes the verdict. A cloud note can rewrite",
        "   the sentences. It cannot change the verdict or the symbols.",
        "4. Sink. Redact keys. Print the report, write a file, or POST it.",
        "   --write applies the signature edits to markdown only.",
        "",
        "Verdicts: current (exit 0), stale (1), broken (2), refused (3).",
        "A low item is listed and the docs can still be current.",
        "",
        "Flags:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:18} {text}")
    lines += [
        "",
        "ask ranks public functions by the signature and the docstring.",
        "That is the page a developer gets instead of a chapter.",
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
            "Rule. A file the operator trusts:",
            "  \"extra_rules\": [\"examples/custom_rule.py:MissingExample\"]",
            "  MissingExample.run(files) returns a Flag or None.",
            "  A low flag is listed. It does not, by itself, make the docs stale.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in the",
            "  environment. openrouter posts to api.openrouter.ai.",
            "",
            "Sink.",
            "  stdout                         print the report",
            "  file:results/last.json         write it",
            "  webhook                        POST to DOCDESK_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report)",
            "",
            "--write applies signature edits to markdown and rst files.",
            "It does not write a Python file.",
            "The webhook body is JSON. If DOCDESK_WEBHOOK_SECRET is set, the",
            "request carries X-Docdesk-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="docdesk")
    sub = parser.add_subparsers(dest="cmd", required=True)

    check_parser = sub.add_parser("check", help="compare docs to code")
    check_parser.add_argument("--config")
    check_parser.add_argument("--repo")
    check_parser.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    check_parser.add_argument("--sink", action="append", default=None)
    check_parser.add_argument("--write", action="store_true")

    ask_parser = sub.add_parser("ask", help="answer a task from the function index")
    ask_parser.add_argument("query")
    ask_parser.add_argument("--config")
    ask_parser.add_argument("--repo")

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
        from docdesk.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  updates {metrics['update_accuracy']:.3f}  "
            f"guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1
    if args.cmd == "ask":
        config = load_config(args.config, ROOT)
        if args.repo:
            config.repo = args.repo
        try:
            hit = answer(config, ROOT, args.query)
        except Exception as exc:
            print(getattr(exc, "reason", None) or str(exc), file=sys.stderr)
            return EXIT["refused"]
        if hit is None:
            print("no match")
            return 1
        print(json.dumps(hit, indent=2))
        return 0

    config = load_config(args.config, ROOT)
    if args.repo:
        config.repo = args.repo
    if args.reasoner:
        config.reasoner = args.reasoner
    if args.sink is not None:
        config.sinks = args.sink
    if args.write:
        config.write = True
    try:
        report = run(config, ROOT)
    except Exception as exc:
        print(getattr(exc, "reason", None) or str(exc), file=sys.stderr)
        return EXIT["refused"]
    print(f"{report['verdict']}  flags {len(report['flags'])}  updates {len(report['updates'])}")
    return EXIT[report["verdict"]]
