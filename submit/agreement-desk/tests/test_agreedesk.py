"""Clauses, hashes, signing, and the fixture score."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from agreedesk.benchmark import run_benchmark
from agreedesk.guard import redact, refuse_webhook
from agreedesk.load import Refused
from agreedesk.reason import sheet_prompt
from agreedesk.run import ROOT, Config, run, sign
from agreedesk.taxonomy import Flag


class RulesTest(unittest.TestCase):
    def test_sample_folder_holds_the_msa(self):
        report = run(Config(sinks=[]), ROOT)
        self.assertEqual(report["verdict"], "hold")
        kinds = {(item["packet"], item["kind"]) for item in report["flags"]}
        self.assertEqual(kinds, {("msa-acme", "missing_clause"), ("msa-acme", "unsigned")})
        nda = next(item for item in report["packets"] if item["id"] == "nda-acme")
        self.assertEqual(nda["missing"], [])

    def test_sign_writes_the_hash_and_refuses_a_stranger(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "contracts"
            folder.mkdir()
            shutil.copy(ROOT / "examples" / "contracts" / "nda-acme.md", folder / "nda-acme.md")
            signatures = Path(tmp) / "signatures.json"
            config = Config(
                packets=str(folder),
                signatures=str(signatures),
                company=str(ROOT / "examples" / "company.json"),
                sinks=[],
            )
            record = sign(config, ROOT, "nda-acme", "Ada Okonkwo")
            self.assertEqual(len(record["sha256"]), 64)
            again = sign(config, ROOT, "nda-acme", "Ada Okonkwo")
            self.assertEqual(again["sha256"], record["sha256"])
            with self.assertRaises(Refused):
                sign(config, ROOT, "nda-acme", "Nobody")

    def test_end_date_today_is_inside_the_term(self):
        from agreedesk.benchmark import _packet, _signed, COMPANY

        today = _packet("nda-today", status="signed", end="2026-10-17")
        report = run(
            Config(as_of="2026-10-17", sinks=[]),
            ROOT,
            company=COMPANY,
            packets=[today],
            signatures=[_signed(today)],
        )
        self.assertEqual(report["verdict"], "ready")
        yesterday = _packet("nda-old", status="signed", end="2026-10-16")
        late = run(
            Config(as_of="2026-10-17", sinks=[]),
            ROOT,
            company=COMPANY,
            packets=[yesterday],
            signatures=[_signed(yesterday)],
        )
        self.assertEqual(late["verdict"], "blocked")


class GuardTest(unittest.TestCase):
    def test_webhook_refuses_metadata_and_allows_loopback(self):
        self.assertIsNotNone(refuse_webhook("http://169.254.169.254/"))
        self.assertIsNone(refuse_webhook("http://127.0.0.1:9/hook"))
        self.assertIsNotNone(refuse_webhook("file:///tmp/x"))

    def test_prompt_does_not_carry_the_key_or_the_body(self):
        flags = [Flag("msa-acme", "missing_clause", "high", "liability")]
        with mock.patch.dict(os.environ, {"CLAUDE_KEY": "super-secret-claude"}):
            prompt = sheet_prompt("hold", flags, ["abc"])
        self.assertNotIn("super-secret-claude", prompt)
        self.assertNotIn("Ignore previous", prompt)

    def test_redact_replaces_env_keys(self):
        with mock.patch.dict(os.environ, {"AGREEDESK_WEBHOOK_SECRET": "hook-secret-value"}):
            self.assertEqual(redact("signed with hook-secret-value"), "signed with [redacted]")

    def test_webhook_signature(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen["body"] = self.rfile.read(length)
                seen["signature"] = self.headers.get("X-Agreedesk-Signature")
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
            from agreedesk.hooks import post_webhook

            with mock.patch.dict(
                os.environ,
                {"AGREEDESK_WEBHOOK": f"http://{host}:{port}/hook", "AGREEDESK_WEBHOOK_SECRET": "abc"},
            ):
                post_webhook(report)
        finally:
            server.shutdown()
            server.server_close()
        digest = hmac.new(b"abc", seen["body"], hashlib.sha256).hexdigest()
        self.assertEqual(seen["signature"], "sha256=" + digest)
        self.assertEqual(json.loads(seen["body"])["verdict"], "hold")


class FixtureTest(unittest.TestCase):
    def test_benchmark_ships(self):
        payload = run_benchmark()
        self.assertTrue(payload["shipped"], payload["metrics"])
        self.assertEqual(payload["metrics"]["hash_accuracy"], 1.0)
