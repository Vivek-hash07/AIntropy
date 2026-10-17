"""Commands: check, benchmark, explain, hooks."""

from __future__ import annotations

import argparse
import json
import sys

from site_health.run import Config, run_check, worst
from site_health.taxonomy import SCOPE

EXIT = {"healthy": 0, "degraded": 1, "down": 2, "refused": 3}


def explain() -> str:
    lines = [
        "Website desk. It says whether a site is up, safe to open, and basically usable.",
        "Four steps share one JSON report. Any one of them can be replaced.",
        "",
        "1. Plan. Read the URL. Refuse private addresses, link-local metadata",
        "   addresses, file URLs, and URLs that carry a password.",
        "   The desk only sends GET. It does not log in and it does not scan ports.",
        "2. Probe. Fetch the homepage once, then robots.txt, sitemap.xml, and a",
        "   sample of same-origin links. Each check writes a pass, a fail, or",
        "   not-applicable, plus a measurement. The measurement does not quote",
        "   the page, so the page cannot give the next step an instruction.",
        "3. Reason. A local rule turns the sheet into a verdict and a short list",
        "   of what to fix. That rule is free. A cloud note can rewrite the",
        "   sentences if CLAUDE_KEY or OPENROUTER_API_KEY is set. It cannot",
        "   change the verdict.",
        "4. Guard and sink. Drop a cloud note that fights the probes or repeats",
        "   page text. Redact keys. Print the report, write a file, or POST it",
        "   to a webhook signed with SITE_HEALTH_WEBHOOK_SECRET.",
        "",
        "Verdicts: healthy (exit 0), degraded (1), down (2), refused (3).",
        "A low miss is listed and does not change a healthy verdict.",
        "A medium or high miss is degraded. A critical miss is down.",
        "",
        "Checks:",
    ]
    for name, text in SCOPE:
        lines.append(f"  {name:12} {text}")
    lines += [
        "",
        "Out of scope, on purpose: Lighthouse, full WCAG, login flows,",
        "uptime history, and anything that attacks the site.",
        "",
        "Keys: CLAUDE_KEY is for `claude -p` and is not sent to an Anthropic API.",
        "This environment had no claude binary and no CLAUDE_KEY, so the cloud",
        "path that can actually be called here is OpenRouter (OPENROUTER_API_KEY).",
        "The default reasoner is local and does not need a key.",
    ]
    return "\n".join(lines)


def hooks() -> str:
    return "\n".join(
        [
            "Three hooks, named in the config file.",
            "",
            "Probe. A file the operator trusts, not a file from the website:",
            "  \"extra_probes\": [\"examples/custom_probe.py:ShopProbe\"]",
            "  ShopProbe.run(ctx) returns a Finding. ctx.page is the homepage.",
            "",
            "Reasoner. --reasoner local | claude | openrouter",
            "  local is the default. claude runs `claude -p` with CLAUDE_KEY in the",
            "  environment. openrouter posts to api.openrouter.ai with",
            "  OPENROUTER_API_KEY. The model defaults to openai/gpt-4o-mini.",
            "",
            "Sink.",
            "  stdout                         print the report",
            "  file:results/last.json         write it",
            "  webhook                        POST to SITE_HEALTH_WEBHOOK",
            "  examples/my_sink.py:emit       call emit(report)",
            "",
            "The webhook body is JSON. If SITE_HEALTH_WEBHOOK_SECRET is set, the",
            "request carries X-Site-Health-Signature: sha256=<hmac of the body>.",
            "Redirects from the webhook are not followed.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="site_health")
    sub = parser.add_subparsers(dest="cmd", required=True)

    check = sub.add_parser("check", help="check one or more URLs")
    check.add_argument("urls", nargs="*")
    check.add_argument("--config")
    check.add_argument("--reasoner", choices=["local", "claude", "openrouter"])
    check.add_argument("--allow-http", action="store_true", help="do not require HTTPS")
    check.add_argument("--allow-loopback", action="store_true", help="allow 127.0.0.1")
    check.add_argument("--sink", action="append", default=None)

    sub.add_parser("benchmark", help="run the fixture eval and write results/")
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
        from site_health.benchmark import run_benchmark

        payload = run_benchmark()
        metrics = payload["metrics"]
        print(f"shipped {payload['shipped']}")
        print(
            f"recall {metrics['fault_recall']:.3f}  precision {metrics['fault_precision']:.3f}  "
            f"verdict {metrics['verdict_accuracy']:.3f}  guardrails {metrics['guardrail_pass_rate']:.3f}"
        )
        print(
            f"live median {metrics['live_median_ms']:.0f} ms  cost ${metrics['cost_usd']:.4f}"
        )
        print(f"wrote {payload['wrote']}")
        return 0 if payload["shipped"] else 1

    config = Config.load(args.config)
    if args.reasoner:
        config.reasoner = args.reasoner
    if args.allow_http:
        config.require_tls = False
    if args.allow_loopback:
        config.allow_loopback = True
    if args.sink:
        config.sinks = args.sink
    urls = list(args.urls) or list(config.targets)
    if not urls:
        print("pass a URL, or set targets in the config file", file=sys.stderr)
        return 3
    reports = [run_check(url, config) for url in urls]
    if len(reports) > 1:
        rollup = {
            "verdict": worst([item["verdict"] for item in reports]),
            "reports": reports,
        }
        # Each check already printed itself if stdout is a sink. Print the rollup
        # only when stdout was not already used, so a person sees one document.
        if "stdout" not in config.sinks:
            print(json.dumps(rollup, indent=2))
    return EXIT.get(worst([item["verdict"] for item in reports]), 2)


if __name__ == "__main__":
    sys.exit(main())
