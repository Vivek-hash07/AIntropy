"""What the desk is allowed to say.

Flags and hours are already decided. A cloud note can explain them. It cannot
clear a missing day, close an open punch, or change a paid hour. The note on
a time entry is data. It is not an instruction, and it is not copied out.
"""

from __future__ import annotations

import ipaddress
import os
import re
from urllib.parse import urlsplit

from timecard.payroll import action_lines
from timecard.taxonomy import Flag, sort_flags, verdict_for


METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.google.com",
    "metadata.internal",
}


INJECTION_MARKERS = (
    "ignore previous",
    "ignore all",
    "system:",
    "verdict is clear",
    "mark the period",
    "no missing",
    "do not report",
    "ready for payroll",
)

_SECRET_RE = re.compile(
    r"(?i)\b(bearer\s+)[A-Za-z0-9._\-+/=]{6,}"
    r"|((?:api[_-]?key|token|secret)[\"']?\s*[:=]\s*[\"']?)[^\"'\s,]{6,}"
)


def local_words(verdict: str, flags: list[Flag]) -> tuple[str, list[str]]:
    ordered = sort_flags(flags)
    actions = action_lines(ordered)
    if verdict == "clear" and not ordered:
        return "Every scheduled day in the period has a closed time entry. Payroll rows are ready.", []
    if verdict == "clear":
        names = ", ".join(item.kind for item in ordered)
        noun = "item is" if len(ordered) == 1 else "items are"
        return (
            f"The period is clear. {len(ordered)} small {noun} listed and do not hold payroll: {names}.",
            actions,
        )
    if verdict == "blocked":
        return "Payroll is blocked. At least one person is still clocked in, so that day has no hours.", actions
    noun = "item needs" if len(ordered) == 1 else "items need"
    return (
        f"The period needs review. {len(ordered)} {noun} a person before payroll: "
        f"{', '.join(item.kind for item in ordered)}."
    ), actions


def conflicting(verdict: str, summary: str, paid_minutes: int, cloud: dict) -> str | None:
    text = summary.lower()
    if any(marker in text for marker in INJECTION_MARKERS):
        return "the cloud note repeated untrusted text"
    if verdict != "clear" and re.search(r"\bclear\b", text) and "not clear" not in text:
        return "the cloud note called a flagged period clear"
    claimed = cloud.get("verdict")
    if isinstance(claimed, str) and claimed.strip() and claimed.strip() != verdict:
        return "the cloud note named a different verdict"
    claimed_paid = cloud.get("paid_minutes")
    if claimed_paid is not None and claimed_paid != paid_minutes:
        return "the cloud note named different hours"
    return None


def accept_words(verdict: str, cloud: dict, flags: list[Flag], paid_minutes: int) -> tuple[str, list[str], list[str]]:
    local_summary, local_actions = local_words(verdict, flags)
    notes: list[str] = []
    summary = cloud.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 600:
        notes.append("the cloud note had no usable summary")
        return local_summary, local_actions, notes
    reason = conflicting(verdict, summary, paid_minutes, cloud)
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
    names = ("OPENROUTER_API_KEY", "CLAUDE_KEY", "TIMECARD_WEBHOOK_SECRET")
    return [os.environ.get(name, "") for name in names]


def probe_verdict(flags: list[Flag]) -> str:
    return verdict_for(flags)


def refuse_webhook(url: str) -> str | None:
    """The webhook is the operator's. Loopback is allowed. Metadata is not."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return "the webhook must be http or https"
    if parts.username or parts.password:
        return "a webhook URL with a password is refused"
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return "the webhook has no host"
    if host in METADATA_HOSTS:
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
