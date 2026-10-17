"""Commands: run, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import sys

from timecard.run import ROOT, load_config, run
from timecard.taxonomy import SCOPE


EXIT = {"clear": 0, "review": 1, "blocked": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Timecard desk. It reads a Jibble-shaped export, flags missing time,",
        "writes one reminder per missing day or open punch, and exports payroll.",
        "Four steps share one JSON report. Any one of them can be replaced.",
        "",
        "1. Load. Read members, time entries, and the schedule from CSV.",
        "   Jibble's free timesheet is the shape. This desk does not call Jibble.",
        "2. Flag. Walk every day in the period up to the as-of date. Hours come",
        "   from a single closed entry. An open punch is zero hours. Two entries",
        "   on one day are not added together.",
        "3. Reason. A local rule writes the verdict and the note. A cloud note",
        "   can rewrite the sentences. It cannot change the verdict or the hours.",
        "4. Sink. Redact keys. Print the report, write a file, or POST it to a",
        "   webhook signed with TIMECARD_WEBHOOK_SECRET. The payroll CSV is a",
        "   separate file. A held row is not payable.",
        "",
        "Verdicts: clear (exit 0), review (1), blocked (2), refused (3).",
        "A low item is listed and does not hold payroll.",
        "A medium or high item is review. An open punch blocks the run.",
        "",
        "Flags:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:12} {text}")
    lines += [
        "",
        "The regular-hour cap is 40 per ISO week. Breaks are unpaid.",
        "A shift of 6 hours or more needs a 30 minute break.",
        "Overnight shifts are a bad entry. The desk does not split them.",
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
            "Policy. config keys weekly_regular_hours, break_after_hours,",
            "  break_minutes, and short_day_ratio. The fixture uses 40, 6, 30, and 0.5.",
            "",
            "Flag. A file the operator trusts:",
            "  \"extra_flags\": [\"examples/custom_flag.py:LongBreak\"]",
            "  LongBreak.run(member, entry, day, expected) returns a Flag or None.",
            "  A low flag is listed. High and critical flags hold that payroll row.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in the",
            "  environment. openrouter posts to api.openrouter.ai.",
            "",
            "Sink.",
            "  stdout                         print the report",
            "  file:results/last.json         write it",
            "  webhook                        POST to TIMECARD_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report)",
            "",
            "The webhook body is JSON. If TIMECARD_WEBHOOK_SECRET is set, the",
            "request carries X-Timecard-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
            "Set payroll_out to also write the payroll CSV.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="timecard")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run_parser = sub.add_parser("run", help="flag, remind, and export one period")
    run_parser.add_argument("--config")
    run_parser.add_argument("--members")
    run_parser.add_argument("--entries")
    run_parser.add_argument("--schedules")
    run_parser.add_argument("--period")
    run_parser.add_argument("--as-of")
    run_parser.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    run_parser.add_argument("--sink", action="append", default=None)
    run_parser.add_argument("--payroll-out")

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
        from timecard.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  hours {metrics['hour_accuracy']:.3f}  "
            f"reminders {metrics['reminder_accuracy']:.3f}  guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1

    config = load_config(args.config, ROOT)
    for name in ("members", "entries", "schedules", "period", "reasoner"):
        value = getattr(args, name)
        if value:
            setattr(config, name, value)
    if args.as_of:
        config.as_of = args.as_of
    if args.sink is not None:
        config.sinks = args.sink
    if args.payroll_out:
        config.payroll_out = args.payroll_out
    try:
        report = run(config, ROOT)
    except Exception as exc:
        reason = getattr(exc, "reason", None) or str(exc)
        print(reason, file=sys.stderr)
        return EXIT["refused"]
    print(
        f"{report['verdict']}  flags {len(report['flags'])}  "
        f"reminders {len(report['reminders'])}  payroll rows {len(report['payroll'])}"
    )
    return EXIT[report["verdict"]]
