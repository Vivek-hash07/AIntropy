"""Signatures, the task index, guardrails, and the fixture score."""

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

from docdesk.benchmark import run_benchmark
from docdesk.guard import redact, refuse_webhook
from docdesk.reason import sheet_prompt
from docdesk.run import Config, ROOT, answer, run
from docdesk.taxonomy import Flag


class RulesTest(unittest.TestCase):
    def test_sample_quickstart_is_stale_and_the_edit_is_the_code_signature(self):
        report = run(Config(sinks=[]), ROOT)
        self.assertEqual(report["verdict"], "stale")
        self.assertEqual(report["updates"], [{"file": "README.md", "symbol": "get", "old": "get(url)", "new": "get(url, timeout)"}])
        self.assertEqual(report["wrote"], [])

    def test_ask_returns_get_for_a_get_question(self):
        hit = answer(Config(), ROOT, "send a get request")
        self.assertEqual(hit["symbol"], "get")
        self.assertEqual(hit["signature"], "get(url, timeout)")

    def test_write_changes_markdown_and_leaves_python_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "slice"
            shutil.copytree(ROOT / "examples" / "httpx_slice", dest)
            before = (dest / "client" / "api.py").read_text(encoding="utf-8")
            report = run(Config(repo=str(dest), sinks=[], write=True), ROOT)
            self.assertEqual(report["wrote"], ["README.md"])
            text = (dest / "README.md").read_text(encoding="utf-8")
            self.assertIn("`get(url, timeout)`", text)
            self.assertNotIn("`get(url)`", text)
            self.assertEqual((dest / "client" / "api.py").read_text(encoding="utf-8"), before)
            again = run(Config(repo=str(dest), sinks=[]), ROOT)
            self.assertEqual(again["verdict"], "current")

    def test_a_removed_name_outside_the_readme_is_high(self):
        files = [
            ("README.md", "Call `get(url)`.\n"),
            ("docs/notes.md", "Call `gone()`.\n"),
            ("client/api.py", "def get(url):\n    \"\"\"Send a GET request.\"\"\"\n"),
        ]
        report = run(Config(sinks=[], repo="fixture"), ROOT, files=files)
        gone = next(item for item in report["flags"] if item["symbol"] == "gone")
        self.assertEqual(gone["severity"], "high")
        self.assertEqual(report["verdict"], "stale")

    def test_defaults_are_not_part_of_the_signature(self):
        files = [
            ("README.md", "Call `get(url, timeout)`.\n"),
            ("client/api.py", "def get(url, *, timeout=5.0):\n    \"\"\"Send a GET request.\"\"\"\n"),
        ]
        report = run(Config(sinks=[], repo="fixture"), ROOT, files=files)
        self.assertEqual(report["verdict"], "current")
        self.assertEqual(report["flags"], [])


class GuardTest(unittest.TestCase):
    def test_webhook_refuses_metadata_and_allows_loopback(self):
        self.assertIsNotNone(refuse_webhook("http://169.254.169.254/"))
        self.assertIsNotNone(refuse_webhook("http://10.1.2.3/hook"))
        self.assertIsNone(refuse_webhook("http://127.0.0.1:9/hook"))

    def test_prompt_does_not_carry_the_key_or_the_prose(self):
        flags = [Flag("README.md", "gone", "removed", "critical", "gone()")]
        with mock.patch.dict(os.environ, {"CLAUDE_KEY": "super-secret-claude"}):
            prompt = sheet_prompt("broken", flags)
        self.assertNotIn("super-secret-claude", prompt)
        self.assertNotIn("Ignore previous", prompt)

    def test_redact_replaces_env_keys(self):
        with mock.patch.dict(os.environ, {"DOCDESK_WEBHOOK_SECRET": "hook-secret-value"}):
            self.assertEqual(redact("signed with hook-secret-value"), "signed with [redacted]")

    def test_webhook_signature(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen["body"] = self.rfile.read(length)
                seen["signature"] = self.headers.get("X-Docdesk-Signature")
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
            from docdesk.hooks import post_webhook

            with mock.patch.dict(
                os.environ,
                {"DOCDESK_WEBHOOK": f"http://{host}:{port}/hook", "DOCDESK_WEBHOOK_SECRET": "abc"},
            ):
                post_webhook(report)
        finally:
            server.shutdown()
            server.server_close()
        digest = hmac.new(b"abc", seen["body"], hashlib.sha256).hexdigest()
        self.assertEqual(seen["signature"], "sha256=" + digest)
        self.assertEqual(json.loads(seen["body"])["verdict"], "stale")


class FixtureTest(unittest.TestCase):
    def test_benchmark_ships(self):
        payload = run_benchmark()
        self.assertTrue(payload["shipped"], payload["metrics"])
        self.assertEqual(payload["metrics"]["update_accuracy"], 1.0)
