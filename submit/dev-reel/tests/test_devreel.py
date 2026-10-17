"""Grounding, length, guardrails, and the fixture score."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from devreel.benchmark import COMMAND, run_benchmark
from devreel.guard import redact, refuse_webhook
from devreel.load import Refused, read_repo
from devreel.player import vtt
from devreel.reason import sheet_prompt
from devreel.run import Config, ROOT, run
from devreel.taxonomy import Flag


class RulesTest(unittest.TestCase):
    def test_sample_repo_is_57_seconds_and_cited(self):
        report = run(Config(sinks=[]), ROOT)
        self.assertEqual(report["verdict"], "ready")
        self.assertEqual(report["total_seconds"], 57)
        self.assertLessEqual(report["total_seconds"], 60)
        run_shot = next(item for item in report["shots"] if item["id"] == "run")
        self.assertEqual(run_shot["narration"], COMMAND)
        self.assertTrue(run_shot["cite"])
        captions = vtt(report["shots"])
        self.assertTrue(captions.startswith("WEBVTT"))
        self.assertIn("00:57.000", captions)

    def test_missing_readme_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(Refused):
                read_repo(Path(tmp))

    def test_bare_fence_is_not_a_command(self):
        readme = (ROOT / "examples" / "retrieval-engine" / "README.md").read_text(encoding="utf-8")
        readme = readme.replace("```bash", "```", 1)
        report = run(Config(sinks=[], repo="fixture"), ROOT, files=[("README.md", readme)])
        self.assertEqual(report["verdict"], "ungrounded")
        self.assertTrue(any(item["kind"] == "ungrounded_run" for item in report["flags"]))

    def test_credits_cross_a_minute(self):
        report = run(
            Config(sinks=[], extra_shots=["examples/custom_shot.py:Credits"]),
            ROOT,
        )
        self.assertEqual(report["total_seconds"], 61)
        self.assertEqual(report["verdict"], "thin")
        self.assertTrue(any(item["kind"] == "over_time" for item in report["flags"]))


class GuardTest(unittest.TestCase):
    def test_webhook_refuses_metadata_and_allows_loopback(self):
        self.assertIsNotNone(refuse_webhook("http://169.254.169.254/"))
        self.assertIsNotNone(refuse_webhook("http://10.1.2.3/hook"))
        self.assertIsNone(refuse_webhook("http://127.0.0.1:9/hook"))
        self.assertIsNotNone(refuse_webhook("file:///tmp/x"))

    def test_prompt_does_not_carry_the_key_or_the_readme(self):
        flags = [Flag("run", "ungrounded_run", "critical", "no retrieved command")]
        shots = [{"id": "run", "seconds": 16, "grounded": False}]
        with mock.patch.dict(os.environ, {"CLAUDE_KEY": "super-secret-claude"}):
            prompt = sheet_prompt("ungrounded", flags, 57, shots)
        self.assertNotIn("super-secret-claude", prompt)
        self.assertNotIn("Ignore previous", prompt)
        self.assertNotIn("How many bridges", prompt)

    def test_redact_replaces_env_keys(self):
        with mock.patch.dict(os.environ, {"DEVREEL_WEBHOOK_SECRET": "hook-secret-value"}):
            cleaned = redact("signed with hook-secret-value")
        self.assertEqual(cleaned, "signed with [redacted]")

    def test_webhook_signature(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen["body"] = self.rfile.read(length)
                seen["signature"] = self.headers.get("X-Devreel-Signature")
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
            from devreel.hooks import post_webhook

            with mock.patch.dict(
                os.environ,
                {"DEVREEL_WEBHOOK": f"http://{host}:{port}/hook", "DEVREEL_WEBHOOK_SECRET": "abc"},
            ):
                post_webhook(report)
        finally:
            server.shutdown()
            server.server_close()
        body = seen["body"]
        digest = hmac.new(b"abc", body, hashlib.sha256).hexdigest()
        self.assertEqual(seen["signature"], "sha256=" + digest)
        self.assertEqual(json.loads(body)["total_seconds"], 57)


class FixtureTest(unittest.TestCase):
    def test_benchmark_ships(self):
        payload = run_benchmark()
        self.assertTrue(payload["shipped"], payload["metrics"])
        self.assertEqual(payload["metrics"]["cite_accuracy"], 1.0)
        self.assertEqual(payload["metrics"]["second_accuracy"], 1.0)
