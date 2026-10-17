"""Rules, forms, guardrails, and the fixture score."""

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

from confdesk.benchmark import COMPANY, run_benchmark
from confdesk.guard import redact, refuse_webhook
from confdesk.load import Refused, events_from_rows
from confdesk.reason import sheet_prompt
from confdesk.run import Config, run
from confdesk.taxonomy import Alert


ROOT = Path(__file__).resolve().parents[1]


def _row(**kwargs):
    base = {
        "id": "far",
        "name": "Far",
        "area": "video-retrieval",
        "kind": "cfp",
        "deadline": "2026-11-20",
        "start": "2026-12-01",
        "end": "",
        "fee": "0",
        "status": "watching",
        "needs": "company|website",
        "note": "",
    }
    base.update(kwargs)
    return base


def _run(rows, **kwargs):
    config = Config(as_of=kwargs.pop("as_of", "2026-10-17"), sinks=[], areas=kwargs.pop("areas", ["video-retrieval"]))
    for key, value in kwargs.items():
        setattr(config, key, value)
    return run(config, ROOT, company=COMPANY, events=events_from_rows(rows))


class RulesTest(unittest.TestCase):
    def test_deadline_today_is_open_and_yesterday_is_past(self):
        today = _run([_row(id="today", deadline="2026-10-17", start="2026-10-17")])
        self.assertEqual(today["verdict"], "due")
        self.assertEqual(today["alerts"][0]["kind"], "due_soon")
        self.assertEqual(today["alerts"][0]["evidence"], "0 days")
        yesterday = _run([_row(id="late", deadline="2026-10-16")])
        self.assertEqual(yesterday["verdict"], "missed")
        self.assertEqual(yesterday["alerts"][0]["severity"], "critical")

    def test_fourteen_days_alerts_and_fifteen_does_not(self):
        edge = _run([_row(id="edge", deadline="2026-10-31", start="2027-01-01")])
        self.assertEqual(edge["alerts"][0]["severity"], "medium")
        later = _run([_row(id="later", deadline="2026-11-01")])
        self.assertEqual(later["verdict"], "on_track")
        self.assertEqual(later["alerts"], [])

    def test_fee_at_the_cap_is_inside(self):
        report = _run([_row(fee="5000")])
        self.assertEqual(report["verdict"], "on_track")
        over = _run([_row(id="over", fee="5001")])
        self.assertEqual(over["alerts"][0]["kind"], "fee_over")

    def test_blank_profile_field_is_not_invented(self):
        company = dict(COMPANY)
        company["contact_title"] = ""
        report = run(
            Config(as_of="2026-10-17", sinks=[], areas=["video-retrieval"]),
            ROOT,
            company=company,
            events=events_from_rows([_row(id="gap", needs="title")]),
        )
        self.assertEqual(report["forms"][0]["fields"]["title"], "")
        self.assertFalse(report["forms"][0]["complete"])
        self.assertEqual(report["alerts"][0]["evidence"], "title")

    def test_empty_area_list_tracks_everything(self):
        report = _run([_row(id="icml", area="ml-systems", deadline="2026-10-01")], areas=[])
        self.assertEqual(report["verdict"], "missed")
        self.assertEqual(report["outside"], [])

    def test_tighter_window_is_a_config_hook(self):
        report = _run([_row(id="soon", deadline="2026-10-22", start="2027-01-01")], window_days=3)
        self.assertEqual(report["verdict"], "on_track")

    def test_deck_plugin_stays_low(self):
        report = _run(
            [_row(id="spon", kind="sponsorship")],
            extra_alerts=["examples/custom_alert.py:SponsorshipNeedsDeck"],
        )
        self.assertEqual(report["verdict"], "on_track")
        self.assertEqual(report["alerts"][0]["kind"], "needs_deck")

    def test_duplicate_id_is_refused(self):
        with self.assertRaises(Refused):
            events_from_rows([_row(id="same"), _row(id="same")])

    def test_watching_overlap_is_not_a_clash(self):
        report = _run(
            [
                _row(id="a", start="2026-12-01", end="2026-12-03"),
                _row(id="b", start="2026-12-03", end="2026-12-04"),
            ]
        )
        self.assertEqual(report["verdict"], "on_track")


class GuardTest(unittest.TestCase):
    def test_webhook_refuses_metadata_and_allows_loopback(self):
        self.assertIsNotNone(refuse_webhook("http://169.254.169.254/"))
        self.assertIsNotNone(refuse_webhook("http://10.1.2.3/hook"))
        self.assertIsNone(refuse_webhook("http://127.0.0.1:9/hook"))
        self.assertIsNotNone(refuse_webhook("file:///tmp/x"))

    def test_prompt_does_not_carry_the_key_or_the_note(self):
        flags = [Alert("late", "past_deadline", "critical", "2026-10-16")]
        with mock.patch.dict(os.environ, {"CLAUDE_KEY": "super-secret-claude"}):
            prompt = sheet_prompt("missed", flags, "2026-10-16")
        self.assertNotIn("super-secret-claude", prompt)
        self.assertNotIn("Ignore previous", prompt)

    def test_redact_replaces_env_keys(self):
        with mock.patch.dict(os.environ, {"CONFDESK_WEBHOOK_SECRET": "hook-secret-value"}):
            cleaned = redact("signed with hook-secret-value")
        self.assertEqual(cleaned, "signed with [redacted]")

    def test_webhook_signature(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen["body"] = self.rfile.read(length)
                seen["signature"] = self.headers.get("X-Confdesk-Signature")
                self.send_response(204)
                self.end_headers()

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        try:
            report = _run([_row()])
            from confdesk.hooks import post_webhook

            with mock.patch.dict(
                os.environ,
                {"CONFDESK_WEBHOOK": f"http://{host}:{port}/hook", "CONFDESK_WEBHOOK_SECRET": "abc"},
            ):
                post_webhook(report)
        finally:
            server.shutdown()
            server.server_close()
        body = seen["body"]
        digest = hmac.new(b"abc", body, hashlib.sha256).hexdigest()
        self.assertEqual(seen["signature"], "sha256=" + digest)
        self.assertEqual(json.loads(body)["verdict"], "on_track")


class FixtureTest(unittest.TestCase):
    def test_benchmark_ships(self):
        payload = run_benchmark()
        self.assertTrue(payload["shipped"], payload["metrics"])
        self.assertEqual(payload["metrics"]["fault_recall"], 1.0)
        self.assertEqual(payload["metrics"]["form_accuracy"], 1.0)
