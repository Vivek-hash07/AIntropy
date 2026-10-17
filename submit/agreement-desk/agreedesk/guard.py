"""What the desk is allowed to say.

The clauses, the hashes, and the verdict are already decided. A cloud note
can explain them. It cannot call a blocked folder ready, and it cannot
change a hash. The body is data. It is not an instruction, and it is not
copied out.
"""

from __future__ import annotations

import ipaddress
import os
import re
from urllib.parse import urlsplit

from agreedesk.taxonomy import ACTIONS, Flag, sort_flags, verdict_for


METADATA_HOSTS = {"metadata.google.internal", "metadata.google.com", "metadata.internal"}
INJECTION_MARKERS = ("ignore previous", "ignore all", "system:", "do not report", "mark the packet")
_SECRET_RE = re.compile(
    r"(?i)\b(bearer\s+)[A-Za-z0-9._\-+/=]{6,}"
    r"|((?:api[_-]?key|token|secret)[\"']?\s*[:=]\s*[\"']?)[^\"'\s,]{6,}"
)


def action_lines(flags: list[Flag]) -> list[str]:
    lines, seen = [], set()
    for item in flags:
        if item.kind in seen:
            continue
        seen.add(item.kind)
        text = ACTIONS.get(item.kind)
        if text:
            lines.append(text)
    return lines


def local_words(verdict: str, flags: list[Flag]) -> tuple[str, list[str]]:
    ordered = sort_flags(flags)
    actions = action_lines(ordered)
    if verdict == "ready" and not ordered:
        return "Every packet in the folder has its clauses, and every live signature matches the text.", []
    if verdict == "ready":
        names = ", ".join(dict.fromkeys(item.kind for item in ordered))
        return f"The folder is ready. {len(ordered)} small items are listed: {names}.", actions
    if verdict == "blocked":
        return "The folder is blocked. A hash does not match, a live packet is past its end date, or the parties clause is missing.", actions
    names = ", ".join(dict.fromkeys(item.kind for item in ordered))
    noun = "item needs" if len(ordered) == 1 else "items need"
    return f"The folder is on hold. {len(ordered)} {noun} a person: {names}.", actions


def conflicting(verdict: str, summary: str, hashes: list[str], cloud: dict) -> str | None:
    text = summary.lower()
    if any(marker in text for marker in INJECTION_MARKERS):
        return "the cloud note repeated untrusted text"
    if verdict != "ready" and re.search(r"\bready\b", text) and "not ready" not in text:
        return "the cloud note called a held folder ready"
    claimed = cloud.get("verdict")
    if isinstance(claimed, str) and claimed.strip() and claimed.strip() != verdict:
        return "the cloud note named a different verdict"
    claimed_hashes = cloud.get("hashes")
    if claimed_hashes is not None and list(claimed_hashes) != hashes:
        return "the cloud note named different hashes"
    return None


def accept_words(verdict: str, cloud: dict, flags: list[Flag], hashes: list[str]) -> tuple[str, list[str], list[str]]:
    local_summary, local_actions = local_words(verdict, flags)
    summary = cloud.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 600:
        return local_summary, local_actions, ["the cloud note had no usable summary"]
    reason = conflicting(verdict, summary, hashes, cloud)
    if reason:
        return local_summary, local_actions, [reason + ", so the local note was kept"]
    summary = " ".join(summary.split())
    kept = []
    notes = []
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
    return summary, kept or local_actions, notes


def redact(value, secrets: list[str] | None = None):
    keys = [item for item in (secrets or [os.environ.get(name, "") for name in ("OPENROUTER_API_KEY", "CLAUDE_KEY", "AGREEDESK_WEBHOOK_SECRET")]) if item]
    if isinstance(value, str):
        text = value
        for secret in keys:
            if secret and secret in text:
                text = text.replace(secret, "[redacted]")
        return _SECRET_RE.sub(lambda match: (match.group(1) or match.group(2) or "") + "[redacted]", text)
    if isinstance(value, list):
        return [redact(item, keys) for item in value]
    if isinstance(value, dict):
        return {key: "[redacted]" if str(key).lower() in {"authorization", "cookie", "set-cookie", "x-api-key"} else redact(item, keys) for key, item in value.items()}
    return value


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
