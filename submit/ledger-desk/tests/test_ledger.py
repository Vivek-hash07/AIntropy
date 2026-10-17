"""Categories, the statement, and the fixture score."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from ledgerdesk.benchmark import RULES, run_benchmark
from ledgerdesk.guard import redact, refuse_webhook
from ledgerdesk.load import money_to_cents
from ledgerdesk.reason import sheet_prompt
from ledgerdesk.run import ROOT, Config, run
from ledgerdesk.taxonomy import Flag


class RulesTest(unittest.TestCase):
    def test_sample_month_needs_review_and_balances(self):
        report = run(Config(sinks=[]), ROOT)
        self.assertEqual(report["verdict"], "review")
        self.assertEqual(report["expense_cents"], 256900)
        self.assertEqual(report["income_cents"], 500000)
        self.assertEqual(report["opening_cents"] + report["bank_delta_cents"], report["closing_cents"])
        self.assertEqual(report["account"], "******4756")
        self.assertNotIn("1029384756", json.dumps(report))
        self.assertNotIn("team lunch", json.dumps(report))
        kinds = {item["kind"] for item in report["flags"]}
        self.assertEqual(kinds, {"uncategorized", "large"})

    def test_decimal_dollars_become_cents(self):
        self.assertEqual(money_to_cents("5000.00"), 500000)
        self.assertEqual(money_to_cents("-42.00"), -4200)
        self.assertEqual(money_to_cents("12.5"), 1250)

    def test_pending_loader_drops_the_line(self):
        report = run(
            Config(sinks=[], extra_loaders=["examples/custom_loader.py:DropPending"]),
            ROOT,
            rows=[
                {
                    "date": "2026-10-04",
                    "description": "PENDING Office lunch",
                    "amount": "-18.00",
                    "account": "1029384756",
                    "external_id": "pend",
                    "memo": "",
                },
                {
                    "date": "2026-10-02",
                    "description": "Client payment",
                    "amount": "50.00",
                    "account": "1029384756",
                    "external_id": "t1",
                    "memo": "",
                },
            ],
            rules=RULES,
            receipts={},
            statement={"opening_cents": 0, "closing_cents": 5000, "account": "1029384756"},
        )
        self.assertEqual(report["verdict"], "ready")
        self.assertEqual([item["id"] for item in report["lines"]], ["t1"])


class GuardTest(unittest.TestCase):
    def test_webhook_refuses_metadata_and_allows_loopback(self):
        self.assertIsNotNone(refuse_webhook("http://169.254.169.254/"))
        self.assertIsNone(refuse_webhook("http://127.0.0.1:9/hook"))
        self.assertIsNotNone(refuse_webhook("http://10.1.2.3/hook"))

    def test_prompt_does_not_carry_the_key_or_a_memo(self):
        flags = [Flag("lunch", "uncategorized", "high", "Office lunch")]
        with mock.patch.dict(os.environ, {"CLAUDE_KEY": "super-secret-claude"}):
            prompt = sheet_prompt("review", flags, 343100)
        self.assertNotIn("super-secret-claude", prompt)
        self.assertNotIn("Ignore previous", prompt)
        self.assertNotIn("team lunch", prompt)

    def test_redact_replaces_env_keys(self):
        with mock.patch.dict(os.environ, {"LEDGERDESK_WEBHOOK_SECRET": "hook-secret-value"}):
            self.assertEqual(redact("signed with hook-secret-value"), "signed with [redacted]")

    def test_webhook_signature(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen["body"] = self.rfile.read(length)
                seen["signature"] = self.headers.get("X-Ledgerdesk-Signature")
                self.send_response(204)
                self.end_headers()

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        try:
            report = run(Config(sinks=[]), ROOT)
            from ledgerdesk.hooks import post_webhook

            with mock.patch.dict(
                os.environ,
                {"LEDGERDESK_WEBHOOK": f"http://{host}:{port}/hook", "LEDGERDESK_WEBHOOK_SECRET": "abc"},
            ):
                post_webhook(report)
        finally:
            server.shutdown()
            server.server_close()
        digest = hmac.new(b"abc", seen["body"], hashlib.sha256).hexdigest()
        self.assertEqual(seen["signature"], "sha256=" + digest)
        self.assertEqual(json.loads(seen["body"])["verdict"], "review")


class FixtureTest(unittest.TestCase):
    def test_benchmark_ships(self):
        payload = run_benchmark()
        self.assertTrue(payload["shipped"], payload["metrics"])
        self.assertEqual(payload["metrics"]["balance_accuracy"], 1.0)
