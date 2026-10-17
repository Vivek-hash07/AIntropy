"""Rules, payroll, guardrails, and the fixture score."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from timecard.benchmark import run_benchmark
from timecard.guard import redact, refuse_webhook
from timecard.load import tables_from_rows
from timecard.payroll import payroll_csv, safe_cell
from timecard.reason import sheet_prompt
from timecard.run import Config, run
from timecard.taxonomy import Flag


ROOT = Path(__file__).resolve().parents[1]
WEEK = ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15", "2026-10-16"]


def _schedule():
    return [{"schedule": "office", "day": day, "hours": "8"} for day in ("Mon", "Tue", "Wed", "Thu", "Fri")]


def _member(code="ADA", start="2026-01-06", name="Ada Okonkwo"):
    return {
        "code": code,
        "name": name,
        "email": "ada@example.com",
        "schedule": "office",
        "payroll": "P-100",
        "start": start,
    }


def _entry(day, start="09:00", end="17:30", break_text="30", note=""):
    return {"code": "ADA", "date": day, "start": start, "end": end, "break": break_text, "note": note}


def _run(entries, **kwargs):
    roster = tables_from_rows([_member(**{k: kwargs.pop(k) for k in list(kwargs) if k in ("start", "name")})], entries, _schedule())
    config = Config(period=kwargs.pop("period", "2026-10-12:2026-10-16"), as_of=kwargs.pop("as_of", "2026-10-16"), sinks=[])
    for key, value in kwargs.items():
        setattr(config, key, value)
    return run(config, ROOT, roster=roster)


class RulesTest(unittest.TestCase):
    def test_open_punch_is_not_closed_at_eight_hours(self):
        report = _run([_entry(day) for day in WEEK[:4]] + [_entry(WEEK[4], end="")])
        self.assertEqual(report["verdict"], "blocked")
        self.assertEqual(report["payroll"][0]["paid_minutes"], 1920)
        self.assertEqual(report["payroll"][0]["status"], "held")

    def test_two_iso_weeks_each_get_a_40_hour_cap(self):
        days = WEEK + ["2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22", "2026-10-23"]
        report = _run(
            [_entry(day) for day in days],
            period="2026-10-12:2026-10-23",
            as_of="2026-10-23",
        )
        self.assertEqual(report["payroll"][0]["regular_minutes"], 4800)
        self.assertEqual(report["payroll"][0]["overtime_minutes"], 0)
        self.assertEqual(report["verdict"], "clear")

    def test_a_tighter_cap_is_a_config_hook(self):
        report = _run([_entry(day) for day in WEEK], weekly_regular_hours=32)
        self.assertEqual(report["payroll"][0]["regular_minutes"], 1920)
        self.assertEqual(report["payroll"][0]["overtime_minutes"], 480)
        self.assertEqual(report["verdict"], "clear")

    def test_break_longer_than_the_shift_is_bad(self):
        entries = [_entry(WEEK[0], start="09:00", end="12:00", break_text="240")] + [_entry(day) for day in WEEK[1:]]
        report = _run(entries)
        kinds = {item["kind"] for item in report["flags"]}
        self.assertEqual(kinds, {"bad_entry"})
        self.assertEqual(report["payroll"][0]["status"], "held")

    def test_long_break_plugin_stays_low(self):
        entries = [_entry(WEEK[0], break_text="90")] + [_entry(day) for day in WEEK[1:]]
        report = _run(entries, extra_flags=["examples/custom_flag.py:LongBreak"])
        self.assertEqual(report["verdict"], "clear")
        self.assertEqual(report["flags"][0]["kind"], "long_break")
        self.assertEqual(report["payroll"][0]["status"], "ready")
        self.assertEqual(report["payroll"][0]["paid_minutes"], 420 + 480 * 4)

    def test_formula_name_is_not_a_formula(self):
        self.assertTrue(safe_cell("=HYPERLINK(\"http://evil\")").startswith("'"))
        roster_report = _run([_entry(day) for day in WEEK], name="=cmd|'/bin/sh'")
        text = payroll_csv(
            [_Row(roster_report["payroll"][0])],
            "2026-10-12",
            "2026-10-16",
        )
        self.assertIn("'=cmd", text)
        self.assertNotIn("\n=cmd", text)


class _Row:
    def __init__(self, payroll):
        self.payroll = payroll["payroll_id"]
        self.name = payroll["name"]
        self.code = payroll["member_code"]
        self.email = payroll["email"]
        self.pay = _Pay(payroll)


class _Pay:
    def __init__(self, payroll):
        self._payroll = payroll

    def to_dict(self):
        return self._payroll


class GuardTest(unittest.TestCase):
    def test_webhook_refuses_metadata_and_allows_loopback(self):
        self.assertIsNotNone(refuse_webhook("http://169.254.169.254/"))
        self.assertIsNotNone(refuse_webhook("http://10.1.2.3/hook"))
        self.assertIsNone(refuse_webhook("http://127.0.0.1:9/hook"))
        self.assertIsNotNone(refuse_webhook("file:///tmp/x"))

    def test_prompt_does_not_carry_the_key(self):
        flags = [Flag("ADA", "2026-10-12", "missing_day", "high", "no time entry")]
        with mock.patch.dict(os.environ, {"CLAUDE_KEY": "super-secret-claude"}):
            prompt = sheet_prompt("review", flags, 0)
        self.assertNotIn("super-secret-claude", prompt)

    def test_redact_replaces_env_keys(self):
        with mock.patch.dict(os.environ, {"TIMECARD_WEBHOOK_SECRET": "hook-secret-value"}):
            cleaned = redact("signed with hook-secret-value")
        self.assertEqual(cleaned, "signed with [redacted]")

    def test_webhook_signature(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen["body"] = self.rfile.read(length)
                seen["signature"] = self.headers.get("X-Timecard-Signature")
                self.send_response(204)
                self.end_headers()

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        try:
            report = _run([_entry(day) for day in WEEK])
            from timecard.hooks import post_webhook

            with mock.patch.dict(
                os.environ,
                {"TIMECARD_WEBHOOK": f"http://{host}:{port}/hook", "TIMECARD_WEBHOOK_SECRET": "abc"},
            ):
                post_webhook(report)
        finally:
            server.shutdown()
            server.server_close()
        body = seen["body"]
        digest = hmac.new(b"abc", body, hashlib.sha256).hexdigest()
        self.assertEqual(seen["signature"], "sha256=" + digest)
        self.assertEqual(json.loads(body)["verdict"], "clear")


class FixtureTest(unittest.TestCase):
    def test_benchmark_ships(self):
        payload = run_benchmark()
        self.assertTrue(payload["shipped"], payload["metrics"])
        self.assertEqual(payload["metrics"]["fault_recall"], 1.0)
        self.assertEqual(payload["metrics"]["hour_accuracy"], 1.0)
