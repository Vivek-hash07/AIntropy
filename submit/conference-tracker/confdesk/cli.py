"""Commands: run, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import sys

from confdesk.run import ROOT, load_config, run
from confdesk.taxonomy import SCOPE


EXIT = {"on_track": 0, "due": 1, "missed": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Conference desk. It reads a company profile and an event sheet,",
        "flags deadlines, talk slots, and sponsorships, fills the form fields",
        "it already knows, and writes one notice per deadline or blank field.",
        "Four steps share one JSON report. Any one of them can be replaced.",
        "",
        "1. Load. Read the profile JSON and the event CSV. Dates are YYYY-MM-DD.",
        "   A repeated id, a bad date, or a fee that is not a whole number is refused.",
        "2. Track. Keep events whose area is on the tracked list. The list defaults",
        "   to the company topics. Fill a form only from the profile. A blank stays blank.",
        "3. Reason. A local rule writes the verdict and the note. A cloud note can",
        "   rewrite the sentences. It cannot change the verdict or the next deadline.",
        "4. Sink. Redact keys. Print the report, write a file, or POST it to a",
        "   webhook signed with CONFDESK_WEBHOOK_SECRET.",
        "",
        "Verdicts: on_track (exit 0), due (1), missed (2), refused (3).",
        "A low item from a plugin is listed and does not move the verdict.",
        "A medium or high item is due. A watched deadline that has passed is missed.",
        "",
        "Alerts:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:16} {text}")
    lines += [
        "",
        "The notice window is 14 days. 7 days or fewer is urgent.",
        "The fee cap is 5000 dollars. A fee of 5000 is inside the cut.",
        "A deadline on the as-of date is still open. The day before is past.",
        "",
        "Keys: CLAUDE_KEY is for `claude -p` and is not sent to an Anthropic API.",
        "OpenRouter is the cloud path that can run when that binary is absent.",
        "The default reasoner is local and does not need a key.",
    ]
    return "\n".join(lines)


def hooks() -> str:
    return "\n".join(
        [
            "Four hooks.",
            "",
            "Areas. config key areas, a list of strings. Null uses the company topics.",
            "  An empty list tracks every area. The match is exact.",
            "",
            "Cuts. window_days, urgent_days, and fee_cap. The fixture uses 14, 7, and 5000.",
            "",
            "Alert. A file the operator trusts:",
            "  \"extra_alerts\": [\"examples/custom_alert.py:SponsorshipNeedsDeck\"]",
            "  SponsorshipNeedsDeck.run(event, company, as_of) returns an Alert or None.",
            "  A low alert is listed. It does not, by itself, make the calendar due.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in the",
            "  environment. openrouter posts to api.openrouter.ai.",
            "",
            "Sink.",
            "  stdout                         print the report",
            "  file:results/last.json         write it",
            "  webhook                        POST to CONFDESK_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report)",
            "",
            "The webhook body is JSON. If CONFDESK_WEBHOOK_SECRET is set, the",
            "request carries X-Confdesk-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="confdesk")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run_parser = sub.add_parser("run", help="track one sheet")
    run_parser.add_argument("--config")
    run_parser.add_argument("--company")
    run_parser.add_argument("--events")
    run_parser.add_argument("--as-of")
    run_parser.add_argument("--area", action="append", default=None)
    run_parser.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    run_parser.add_argument("--sink", action="append", default=None)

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
        from confdesk.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  forms {metrics['form_accuracy']:.3f}  "
            f"notices {metrics['notice_accuracy']:.3f}  guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1

    config = load_config(args.config, ROOT)
    for name in ("company", "events", "reasoner"):
        value = getattr(args, name)
        if value:
            setattr(config, name, value)
    if args.as_of:
        config.as_of = args.as_of
    if args.area is not None:
        config.areas = args.area
    if args.sink is not None:
        config.sinks = args.sink
    try:
        report = run(config, ROOT)
    except Exception as exc:
        reason = getattr(exc, "reason", None) or str(exc)
        print(reason, file=sys.stderr)
        return EXIT["refused"]
    print(
        f"{report['verdict']}  alerts {len(report['alerts'])}  "
        f"notices {len(report['notices'])}  forms {len(report['forms'])}"
    )
    return EXIT[report["verdict"]]
