"""Open hooks. A probe, a reasoner, and a sink can be swapped without editing the desk.

A probe is a Python file the operator names in config. It is trusted code.
It is not loaded from the website under test. A sink is where the report goes.
The webhook URL comes from the environment, not from the page.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import os
import urllib.request
from pathlib import Path

from site_health.fetch import USER_AGENT
from site_health.guard import refuse_target


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def load_object(spec: str, base: Path):
    """Load `path.py:Name` or `package.module:Name`."""
    file_part, sep, attr = spec.partition(":")
    if not sep or not attr:
        raise ValueError(f"expected path.py:Name, got {spec}")
    path = Path(file_part)
    if path.suffix == ".py":
        full = path if path.is_absolute() else base / path
        module_name = "site_health_extra_" + full.stem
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


def run_probe(spec: str, ctx, base: Path):
    obj = load_object(spec, base)
    if hasattr(obj, "run"):
        return obj.run(ctx)
    return obj(ctx)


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
        obj = load_object(sink, base)
        obj(report)
        return
    raise ValueError(f"unknown sink {sink}")


def post_webhook(report: dict) -> None:
    url = os.environ.get("SITE_HEALTH_WEBHOOK", "")
    if not url:
        raise RuntimeError("SITE_HEALTH_WEBHOOK is not set")
    # The URL is the operator's. Loopback is allowed so a local collector works.
    # Link-local and metadata addresses are still refused.
    reason = refuse_target(url, allow_loopback=True)
    if reason:
        raise RuntimeError(reason)
    body = json.dumps(report, separators=(",", ":"), sort_keys=True).encode()
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    secret = os.environ.get("SITE_HEALTH_WEBHOOK_SECRET", "")
    if secret:
        digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        headers["X-Site-Health-Signature"] = "sha256=" + digest
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=5) as response:
        if response.status >= 300:
            raise RuntimeError(f"webhook returned HTTP {response.status}")
