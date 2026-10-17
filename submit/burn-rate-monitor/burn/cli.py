"""Commands: check, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import sys

from burn.run import ROOT, load_config, run
from burn.taxonomy import SCOPE


EXIT = {"on_track": 0, "watch": 1, "off_track": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Burn desk. It reads an Excel workbook and says whether burn and",
        "headcount cost are inside the cuts. Four steps share one JSON report.",
        "",
        "1. Load. Read cash, budget, and people. Months are YYYY-MM text.",
        "   Dates are YYYY-MM-DD text. Formulas are refused.",
        "2. Measure. Net burn is cash out minus cash in. Headcount cost is the",
        "   roster, prorated by the days employed. Runway is ending cash over",
        "   the mean net burn of up to three months.",
        "3. Reason. A local rule writes the verdict. A cloud note can rewrite",
        "   the sentences. It cannot change the verdict or the figures.",
        "4. Sink. The file keeps per-person cost. stdout, a webhook, and a",
        "   Python sink get totals only. Keys are redacted.",
        "",
        "Verdicts: on_track (exit 0), watch (1), off_track (2), refused (3).",
        "",
        "Alerts:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:22} {text}")
    lines += [
        "",
        "Cuts, fixed first: 10% over budget is high, 25% is critical,",
        "runway under 9 months is high, under 6 is critical,",
        "headcount cost 10% over budget is medium, headcount above plan is medium.",
        "A blank burden is 0.20. The trailing window is 3 months.",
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
            "Policy. A file the operator trusts:",
            "  \"policy\": \"examples/custom_policy.py:tighten\"",
            "  tighten(limits) returns a Limits object. The fixture uses the",
            "  defaults in burn/taxonomy.py and does not load this file.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in",
            "  the environment. openrouter posts to api.openrouter.ai.",
            "",
            "Sink.",
            "  stdout                         print totals",
            "  file:results/last.json         write the full report, including people",
            "  webhook                        POST totals to BURN_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report) with totals",
            "",
            "The webhook body is JSON without the people list. If",
            "BURN_WEBHOOK_SECRET is set, the request carries",
            "X-Burn-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="burn")
    sub = parser.add_subparsers(dest="cmd", required=True)

    check = sub.add_parser("check", help="score one workbook")
    check.add_argument("workbook", nargs="?")
    check.add_argument("--config")
    check.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    check.add_argument("--policy")
    check.add_argument("--sink", action="append", default=None)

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
        from burn.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  figures {metrics['figure_accuracy']:.3f}  "
            f"guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1

    config = load_config(args.config, ROOT)
    if args.workbook:
        config.workbook = args.workbook
    if args.reasoner:
        config.reasoner = args.reasoner
    if args.policy:
        config.policy = args.policy
    if args.sink is not None:
        config.sinks = args.sink
    try:
        report = run(config, ROOT)
    except Exception as exc:
        reason = getattr(exc, "reason", None) or str(exc)
        print(reason, file=sys.stderr)
        return EXIT["refused"]
    figures = report["figures"]
    print(
        f"{report['verdict']}  {report['month']}  "
        f"net {figures['net_burn']}  runway {figures['runway_months']}  "
        f"headcount {figures['headcount']}  cost {figures['headcount_cost']}  "
        f"alerts {len(report['alerts'])}"
    )
    return EXIT[report["verdict"]]
