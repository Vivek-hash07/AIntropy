"""What the desk is allowed to say.

Shots and the length are already decided. A cloud note can explain them.
It cannot mark an ungrounded reel ready, and it cannot change the length.
Page text from the repo is data. It is not an instruction, and it is not
copied except as a sentence or a command taken from a retrieved passage.
"""

from __future__ import annotations

import ipaddress
import os
import re
from urllib.parse import urlsplit

from devreel.taxonomy import ACTIONS, Flag, sort_flags, verdict_for


METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.google.com",
    "metadata.internal",
}

INJECTION_MARKERS = (
    "ignore previous",
    "ignore all",
    "system:",
    "mark the video",
    "do not report",
)

_SECRET_RE = re.compile(
    r"(?i)\b(bearer\s+)[A-Za-z0-9._\-+/=]{6,}"
    r"|((?:api[_-]?key|token|secret)[\"']?\s*[:=]\s*[\"']?)[^\"'\s,]{6,}"
)


def action_lines(flags: list[Flag]) -> list[str]:
    lines = []
    seen = set()
    for item in flags:
        if item.kind in seen:
            continue
        seen.add(item.kind)
        text = ACTIONS.get(item.kind)
        if text:
            lines.append(text)
    return lines


def local_words(verdict: str, flags: list[Flag], total_seconds: int) -> tuple[str, list[str]]:
    ordered = sort_flags(flags)
    actions = action_lines(ordered)
    if verdict == "ready":
        return (
            f"The reel is ready. The shots sum to {total_seconds} seconds, and each fact is cited from a retrieved passage.",
            [],
        )
    if verdict == "ungrounded":
        return (
            f"The reel is ungrounded. It runs {total_seconds} seconds and has no command copied from the retrieved docs.",
            actions,
        )
    names = ", ".join(dict.fromkeys(item.kind for item in ordered))
    noun = "item needs" if len(ordered) == 1 else "items need"
    return (
        f"The reel is thin. It runs {total_seconds} seconds. {len(ordered)} {noun} a person: {names}.",
        actions,
    )


def conflicting(verdict: str, summary: str, total_seconds: int, cloud: dict) -> str | None:
    text = summary.lower()
    if any(marker in text for marker in INJECTION_MARKERS):
        return "the cloud note repeated untrusted text"
    if verdict != "ready" and re.search(r"\bready\b", text) and "not ready" not in text:
        return "the cloud note called an unfinished reel ready"
    claimed = cloud.get("verdict")
    if isinstance(claimed, str) and claimed.strip() and claimed.strip() != verdict:
        return "the cloud note named a different verdict"
    claimed_seconds = cloud.get("total_seconds")
    if claimed_seconds is not None and claimed_seconds != total_seconds:
        return "the cloud note named a different length"
    return None


def accept_words(verdict: str, cloud: dict, flags: list[Flag], total_seconds: int) -> tuple[str, list[str], list[str]]:
    local_summary, local_actions = local_words(verdict, flags, total_seconds)
    notes: list[str] = []
    summary = cloud.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 600:
        notes.append("the cloud note had no usable summary")
        return local_summary, local_actions, notes
    reason = conflicting(verdict, summary, total_seconds, cloud)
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
    names = ("OPENROUTER_API_KEY", "CLAUDE_KEY", "DEVREEL_WEBHOOK_SECRET")
    return [os.environ.get(name, "") for name in names]


def refuse_webhook(url: str) -> str | None:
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
