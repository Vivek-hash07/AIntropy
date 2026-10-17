"""Open hooks. A policy, a reasoner, and a sink can be swapped.

A policy file is trusted operator code. It is not loaded from a cell.
The webhook receives totals. It does not receive the per-person cost list.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import os
import urllib.request
from pathlib import Path

from burn.guard import refuse_webhook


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
        loaded = importlib.util.spec_from_file_location("burn_extra_" + full.stem, full)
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


def public_report(report: dict) -> dict:
    """Drop per-person pay before anything leaves the machine."""
    return {key: value for key, value in report.items() if key != "people"}


def emit(report: dict, sinks: list[str], base: Path) -> list[str]:
    notes: list[str] = []
    for sink in sinks:
        try:
            _emit_one(report, sink, base)
        except Exception as exc:
            notes.append(f"sink {sink.split(':', 1)[0]} failed ({type(exc).__name__})")
    return notes


def _emit_one(report: dict, sink: str, base: Path) -> None:
    body = report if sink.startswith("file:") else public_report(report)
    if sink == "stdout":
        print(json.dumps(body, indent=2))
        return
    if sink.startswith("file:"):
        path = Path(sink.split(":", 1)[1])
        if not path.is_absolute():
            path = base / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return
    if sink == "webhook":
        post_webhook(body)
        return
    if sink.endswith(".py") or ".py:" in sink:
        load_object(sink, base)(body)
        return
    raise ValueError(f"unknown sink {sink}")


def post_webhook(report: dict) -> None:
    url = os.environ.get("BURN_WEBHOOK", "")
    if not url:
        raise RuntimeError("BURN_WEBHOOK is not set")
    reason = refuse_webhook(url)
    if reason:
        raise RuntimeError(reason)
    payload = public_report(report)
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "burn-desk"}
    secret = os.environ.get("BURN_WEBHOOK_SECRET", "")
    if secret:
        digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        headers["X-Burn-Signature"] = "sha256=" + digest
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=5) as response:
        if response.status >= 300:
            raise RuntimeError(f"webhook returned HTTP {response.status}")
