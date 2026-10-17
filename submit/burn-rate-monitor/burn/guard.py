"""What the desk is allowed to say.

The workbook chooses the figures and the verdict. A cloud note can explain
them. It cannot move runway, headcount cost, or the verdict. Names and notes
are data. The reasoner does not receive them.
"""

from __future__ import annotations

import os
import re

from burn.taxonomy import ACTIONS, Alert, sort_alerts, verdict_for


INJECTION_MARKERS = (
    "ignore previous",
    "ignore all",
    "system:",
    "do not report",
    "mark the company",
)

_SECRET_RE = re.compile(
    r"(?i)\b(bearer\s+)[A-Za-z0-9._\-+/=]{6,}"
    r"|((?:api[_-]?key|token|secret)[\"']?\s*[:=]\s*[\"']?)[^\"'\s,]{6,}"
)


def local_words(verdict: str, month: str, alerts: list[Alert]) -> tuple[str, list[str]]:
    ordered = sort_alerts(alerts)
    actions = []
    for item in ordered:
        line = ACTIONS.get(item.id)
        if line and line not in actions:
            actions.append(line)
    if verdict == "on_track":
        return f"Burn and headcount cost are inside the cuts for {month}.", []
    names = ", ".join(item.id for item in ordered) or "none"
    if verdict == "off_track":
        return f"The budget is off track for {month}: {names}.", actions
    return f"The budget is off the cuts for {month}: {names}.", actions


def conflicting(verdict: str, summary: str, runway: str | None, cloud: dict) -> str | None:
    text = summary.lower()
    if any(marker in text for marker in INJECTION_MARKERS):
        return "the cloud note repeated untrusted text"
    if verdict != "on_track" and re.search(r"\bon track\b", text):
        return "the cloud note called an off-track month on track"
    claimed = cloud.get("verdict")
    if isinstance(claimed, str) and claimed.strip() and claimed.strip() != verdict:
        return "the cloud note named a different verdict"
    claimed_runway = cloud.get("runway_months")
    if claimed_runway is not None and claimed_runway != runway:
        return "the cloud note named a different runway"
    return None


def accept_words(verdict: str, cloud: dict, month: str, alerts: list[Alert], runway: str | None):
    local_summary, local_actions = local_words(verdict, month, alerts)
    summary = cloud.get("summary")
    notes: list[str] = []
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 600:
        notes.append("the cloud note had no usable summary")
        return local_summary, local_actions, notes
    reason = conflicting(verdict, summary, runway, cloud)
    if reason:
        notes.append(reason + ", so the local note was kept")
        return local_summary, local_actions, notes
    summary = " ".join(summary.split())
    kept: list[str] = []
    actions = cloud.get("actions")
    if isinstance(actions, list):
        for item in actions:
            if not isinstance(item, str):
                continue
            line = " ".join(item.split())
            if not line or len(line) > 240:
                continue
            if any(marker in line.lower() for marker in INJECTION_MARKERS):
                notes.append("dropped an action that repeated untrusted text")
                continue
            kept.append(line)
            if len(kept) == 12:
                break
    if not kept:
        kept = local_actions
    return summary, kept, notes


def redact(value, secrets: list[str] | None = None):
    keys = [item for item in (secrets or _env_secrets()) if item]
    if isinstance(value, str):
        text = value
        for secret in keys:
            if secret and secret in text:
                text = text.replace(secret, "[redacted]")
        return _SECRET_RE.sub(lambda match: (match.group(1) or match.group(2) or "") + "[redacted]", text)
    if isinstance(value, list):
        return [redact(item, keys) for item in value]
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if str(key).lower() in {"authorization", "cookie", "set-cookie", "x-api-key"}:
                cleaned[key] = "[redacted]"
            else:
                cleaned[key] = redact(item, keys)
        return cleaned
    return value


def _env_secrets() -> list[str]:
    names = ("OPENROUTER_API_KEY", "CLAUDE_KEY", "BURN_WEBHOOK_SECRET")
    return [os.environ.get(name, "") for name in names]


def refuse_webhook(url: str) -> str | None:
    import ipaddress
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return "the webhook must be http or https"
    if parts.username or parts.password:
        return "a webhook URL with a password is refused"
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return "the webhook has no host"
    if host in {"metadata.google.internal", "metadata.google.com", "metadata.internal"}:
        return "that webhook host is refused"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return None
    if not ip.is_global:
        return "private and link-local webhook addresses are refused"
    return None
