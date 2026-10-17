"""Commands: run, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import sys

from devreel.run import ROOT, load_config, run
from devreel.taxonomy import SCOPE


EXIT = {"ready": 0, "thin": 1, "ungrounded": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Developer reel. It reads a local checkout, retrieves passages with BM25,",
        "and writes a developer video as timed shots. The five beats sum to 57",
        "seconds. The cap is 60. The desk does not render pixels.",
        "Four steps share one JSON report. Any one of them can be replaced.",
        "",
        "1. Load. Read README.md and the markdown and Python beside it.",
        "   A missing README is refused. The desk does not call GitHub.",
        "2. Retrieve. Split the README on headings. Rank passages for four",
        "   questions: what it is, how to run it, the call, the limit.",
        "   Narration is copied from a retrieved passage.",
        "3. Reason. A local rule writes the verdict. A cloud note can rewrite",
        "   the sentences. It cannot change the verdict or the length.",
        "4. Sink. Redact keys. Print the report, write a file, or POST it.",
        "   The player is an HTML file and a WebVTT caption track.",
        "",
        "Verdicts: ready (exit 0), thin (1), ungrounded (2), refused (3).",
        "A missing command, or a command the desk will not show, is ungrounded.",
        "A missing call, a missing limit, or a reel over 60 seconds is thin.",
        "",
        "Flags:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:22} {text}")
    lines += [
        "",
        "Shot lengths: identity 8s, run 16s, api 18s, limit 10s, close 5s.",
        "A command must start with python, pip, make, or uv.",
        "The fence needs a bash tag or a python tag. A bare fence is not read.",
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
            "Shot. A file the operator trusts:",
            "  \"extra_shots\": [\"examples/custom_shot.py:Credits\"]",
            "  Credits.run(passages) returns a list of shots.",
            "  A cite that is not a retrieved passage is dropped.",
            "  Seconds are added to the reel. Over 60 is over_time.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in the",
            "  environment. openrouter posts to api.openrouter.ai.",
            "",
            "Sink.",
            "  stdout                         print the report",
            "  file:results/last.json         write it",
            "  webhook                        POST to DEVREEL_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report)",
            "",
            "Set player_out and captions_out to also write the HTML player and the VTT.",
            "The webhook body is JSON. If DEVREEL_WEBHOOK_SECRET is set, the",
            "request carries X-Devreel-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="devreel")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run_parser = sub.add_parser("run", help="cut a reel from a local repo")
    run_parser.add_argument("--config")
    run_parser.add_argument("--repo")
    run_parser.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    run_parser.add_argument("--sink", action="append", default=None)
    run_parser.add_argument("--player-out")
    run_parser.add_argument("--captions-out")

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
        from devreel.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  seconds {metrics['second_accuracy']:.3f}  "
            f"cites {metrics['cite_accuracy']:.3f}  guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1

    config = load_config(args.config, ROOT)
    if args.repo:
        config.repo = args.repo
    if args.reasoner:
        config.reasoner = args.reasoner
    if args.sink is not None:
        config.sinks = args.sink
    if args.player_out:
        config.player_out = args.player_out
    if args.captions_out:
        config.captions_out = args.captions_out
    try:
        report = run(config, ROOT)
    except Exception as exc:
        reason = getattr(exc, "reason", None) or str(exc)
        print(reason, file=sys.stderr)
        return EXIT["refused"]
    print(f"{report['verdict']}  shots {len(report['shots'])}  seconds {report['total_seconds']}")
    return EXIT[report["verdict"]]
