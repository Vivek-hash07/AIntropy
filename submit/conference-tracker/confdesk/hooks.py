"""Open hooks. An alert, a reasoner, and a sink can be swapped.

An alert plugin is a Python file the operator names. It is trusted code.
It is not loaded from a cell on the event sheet. The webhook URL comes from
the environment, not from the note on a row.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import os
import urllib.request
from pathlib import Path


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def load_object(spec: str, base: Path):
    file_part, sep, attr = spec.partition(":")
    if not sep or not attr:
        raise ValueError(f"expected path.py:Name, got {spec}")
    path = Path(file_part)
    if path.suffix == ".py":
        full = path if path.is_absolute() else base / path
        module_name = "confdesk_extra_" + full.stem
        loaded = importlib.util.spec_from_file_location(module_name, full)
        if loaded is None or loaded.loader is None:
            raise ImportError(f"could not load {full}")
        module = importlib.util.module_from_spec(loaded)
        loaded.loader.exec_module(module)
    else:
        module = __import__(file_part, fromlist=[attr])
    obj = getattr(module, attr)
    if isinstance(obj, type):
        obj = obj()
    return obj


def emit(report: dict, sinks: list[str], base: Path) -> list[str]:
    notes: list[str] = []
    for sink in sinks:
        try:
            _emit_one(report, sink, base)
        except Exception as exc:
            notes.append(f"sink {sink.split(':', 1)[0]} failed ({type(exc).__name__})")
    return notes


def _emit_one(report: dict, sink: str, base: Path) -> None:
    if sink == "stdout":
        print(json.dumps(report, indent=2))
        return
    if sink.startswith("file:"):
        path = Path(sink.split(":", 1)[1])
        if not path.is_absolute():
            path = base / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return
    if sink == "webhook":
        post_webhook(report)
        return
    if sink.endswith(".py") or ".py:" in sink:
        load_object(sink, base)(report)
        return
    raise ValueError(f"unknown sink {sink}")


def post_webhook(report: dict) -> None:
    url = os.environ.get("CONFDESK_WEBHOOK", "")
    if not url:
        raise RuntimeError("CONFDESK_WEBHOOK is not set")
    from confdesk.guard import refuse_webhook

    reason = refuse_webhook(url)
    if reason:
        raise RuntimeError(reason)
    body = json.dumps(report, separators=(",", ":"), sort_keys=True).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "conference-desk"}
    secret = os.environ.get("CONFDESK_WEBHOOK_SECRET", "")
    if secret:
        digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        headers["X-Confdesk-Signature"] = "sha256=" + digest
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=5) as response:
        if response.status >= 300:
            raise RuntimeError(f"webhook returned HTTP {response.status}")
