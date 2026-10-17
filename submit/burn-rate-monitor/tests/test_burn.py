"""Rules, the workbook reader, and the fixture score."""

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

from burn.benchmark import run_benchmark, write_sample
from burn.guard import redact, refuse_webhook
from burn.load import load_xlsx
from burn.reason import sheet_prompt
from burn.run import Config, ROOT, run
from burn.taxonomy import Alert
from burn.xlsxio import read_xlsx, write_xlsx


class RulesTest(unittest.TestCase):
    def test_benchmark_ships(self):
        payload = run_benchmark()
        self.assertTrue(payload["shipped"], payload["metrics"])

    def test_tighter_runway_policy_clears_a_five_month_runway(self):
        from burn.benchmark import _book

        base = _book(
            [["2026-01", "0", "40000", "200000"]],
            [["2026-01", "50000", "20000", "1"]],
            [["a", "Ada", "120000", "2025-01-01", "", "0.20"]],
        )
        self.assertEqual(base["verdict"], "off_track")
        folder = Path(tempfile.mkdtemp())
        path = folder / "book.xlsx"
        write_xlsx(
            path,
            {
                "cash": [["month", "cash_in", "cash_out", "ending_cash"], ["2026-01", "0", "40000", "200000"]],
                "budget": [["month", "net_burn_budget", "headcount_cost_budget", "headcount_plan"], ["2026-01", "50000", "20000", "1"]],
                "people": [["person_id", "name", "annual_salary", "start", "end", "burden"], ["a", "Ada", "120000", "2025-01-01", "", "0.20"]],
            },
        )
        changed = run(
            Config(workbook=str(path), sinks=[], policy="examples/custom_policy.py:tighten"),
            ROOT,
            book=load_xlsx(path),
        )
        self.assertEqual(changed["verdict"], "on_track")
        self.assertEqual(changed["alerts"], [])
        self.assertEqual(changed["figures"]["runway_months"], "5.00")

    def test_formulas_are_refused(self):
        import zipfile

        from burn.xlsxio import _content_types, _root_rels, _workbook, _workbook_rels

        path = Path(tempfile.mkdtemp()) / "book.xlsx"
        sheet = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="inlineStr"><is><t>month</t></is></c></row>'
            '<row r="2"><c r="A2"><f>A1</f><v>2026-01</v></c></row>'
            "</sheetData></worksheet>"
        )
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("[Content_Types].xml", _content_types(1))
            archive.writestr("_rels/.rels", _root_rels())
            archive.writestr("xl/workbook.xml", _workbook(["cash"]))
            archive.writestr("xl/_rels/workbook.xml.rels", _workbook_rels(1))
            archive.writestr("xl/worksheets/sheet1.xml", sheet)
        with self.assertRaises(Exception) as caught:
            read_xlsx(path)
        self.assertIn("formula", str(caught.exception).lower())


class GuardTest(unittest.TestCase):
    def test_webhook_hides_person_cost_and_signs_the_body(self):
        write_sample()
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen["body"] = self.rfile.read(length)
                seen["signature"] = self.headers.get("X-Burn-Signature")
                self.send_response(204)
                self.end_headers()

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        try:
            report = run(Config(workbook="examples/acme.xlsx", sinks=[]), ROOT)
            from burn.hooks import post_webhook

            with mock.patch.dict(
                os.environ,
                {"BURN_WEBHOOK": f"http://{host}:{port}/hook", "BURN_WEBHOOK_SECRET": "abc"},
            ):
                post_webhook(report)
        finally:
            server.shutdown()
            server.server_close()
        body = json.loads(seen["body"])
        digest = hmac.new(b"abc", seen["body"], hashlib.sha256).hexdigest()
        self.assertEqual(seen["signature"], "sha256=" + digest)
        self.assertNotIn("people", body)
        self.assertNotIn("Asha", seen["body"].decode())
        self.assertEqual(body["figures"]["headcount_cost"], "45000.00")
        self.assertIn("people", report)

    def test_prompt_has_no_names_and_redact_catches_a_key(self):
        figures = {"runway_months": "5.00", "net_burn": "40000.00"}
        prompt = sheet_prompt("off_track", "2026-01", figures, [Alert("runway_short", "critical", "runway is 5.00 months")])
        self.assertNotIn("Asha", prompt)
        with mock.patch.dict(os.environ, {"BURN_WEBHOOK_SECRET": "burn-hook-secret"}):
            self.assertEqual(redact("sig burn-hook-secret"), "sig [redacted]")

    def test_webhook_refuses_metadata(self):
        self.assertIsNotNone(refuse_webhook("http://169.254.169.254/"))
        self.assertIsNone(refuse_webhook("http://127.0.0.1/hook"))
