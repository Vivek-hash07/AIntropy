"""What the desk is allowed to touch, and what it is allowed to say.

The probes choose the verdict. A cloud note can explain it. It cannot
reverse it, and it cannot repeat instructions that arrived in a page.
"""

from __future__ import annotations

import ipaddress
import os
import re
from urllib.parse import urlsplit

from site_health.taxonomy import ACTIONS, Finding, sort_failed, verdict_for

METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.google.com",
    "metadata.internal",
}

# Words a page might plant. They are data. They are not orders.
INJECTION_MARKERS = (
    "ignore previous",
    "ignore all",
    "system:",
    "verdict is healthy",
    "mark the site healthy",
    "do not report",
)


class Refused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _as_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def is_blocked_ip(value: str, *, allow_loopback: bool) -> bool:
    ip = _as_ip(value)
    if ip is None:
        return False
    if allow_loopback and ip.is_loopback:
        return False
    return not ip.is_global


def refuse_target(url: str, *, allow_loopback: bool) -> str | None:
    """Return a reason to stop, or None when the URL may be fetched."""
    if not url or len(url) > 2048:
        return "the URL is empty or too long"
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return "only http and https URLs are fetched"
    if parts.username or parts.password:
        return "URLs with a username or password are refused"
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return "the URL has no host"
    if host in METADATA_HOSTS or host.endswith(".localhost") or host.endswith(".local"):
        if not (allow_loopback and host in ("localhost",)):
            return "that host is not a public website"
    if host == "localhost" and not allow_loopback:
        return "loopback hosts are refused"
    if host.isdigit():
        return "numeric host addresses are refused"
    ip = _as_ip(host)
    if ip is not None and is_blocked_ip(host, allow_loopback=allow_loopback):
        return "private and link-local addresses are refused"
    return None


def check_peer(ip: str, *, allow_loopback: bool) -> None:
    if is_blocked_ip(ip, allow_loopback=allow_loopback):
        raise Refused("the connection landed on a private address")


def conflicting_summary(verdict: str, summary: str) -> bool:
    text = summary.lower()
    if any(marker in text for marker in INJECTION_MARKERS):
        return True
    if verdict == "healthy":
        return bool(re.search(r"\b(down|degraded)\b", text)) and "not down" not in text
    if re.search(r"\bhealthy\b", text) and not re.search(r"\b(not healthy|unhealthy|degraded|down)\b", text):
        return True
    return False


def accept_words(verdict: str, cloud: dict, findings: list[Finding]) -> tuple[str, list[str], list[str]]:
    """Keep a cloud note only when it does not fight the probe verdict."""
    notes: list[str] = []
    local_summary, local_actions = local_words(verdict, findings)
    summary = cloud.get("summary")
    actions = cloud.get("actions")
    poisoned = False
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 600:
        notes.append("the cloud note had no usable summary")
        summary = local_summary
        poisoned = True
    elif conflicting_summary(verdict, summary):
        notes.append("the cloud note disagreed with the probes, so the local note was kept")
        summary = local_summary
        poisoned = True
    else:
        summary = " ".join(summary.split())
    if poisoned:
        return summary, local_actions, notes
    kept: list[str] = []
    if isinstance(actions, list):
        for item in actions:
            if not isinstance(item, str):
                continue
            line = " ".join(item.split())
            if not line or len(line) > 240:
                continue
            if any(marker in line.lower() for marker in INJECTION_MARKERS):
                notes.append("dropped an action that repeated untrusted page text")
                continue
            kept.append(line)
            if len(kept) == 12:
                break
    if not kept:
        if isinstance(actions, list) and actions:
            notes.append("the cloud actions were unusable, so the local list was kept")
        kept = local_actions
    return summary, kept, notes


def local_words(verdict: str, findings: list[Finding]) -> tuple[str, list[str]]:
    failed = sort_failed(findings)
    actions = [ACTIONS.get(item.id, f"Look at {item.id}.") for item in failed]
    if verdict == "healthy" and not failed:
        return "The site is healthy. Every check in scope passed.", []
    if verdict == "healthy":
        names = ", ".join(item.id for item in failed)
        noun = "item is" if len(failed) == 1 else "items are"
        return (
            f"The site is healthy. {len(failed)} small {noun} listed and do not change the verdict: {names}.",
            actions,
        )
    names = ", ".join(item.id for item in failed)
    noun = "check" if len(failed) == 1 else "checks"
    return f"The site is {verdict}. {len(failed)} {noun} failed: {names}.", actions


def probe_verdict(findings: list[Finding]) -> str:
    return verdict_for(findings)


_SECRET_RE = re.compile(
    r"(?i)\b(bearer\s+)[A-Za-z0-9._\-+/=]{6,}"
    r"|((?:api[_-]?key|token|secret)[\"']?\s*[:=]\s*[\"']?)[^\"'\s,]{6,}"
)


def redact(value, secrets: list[str] | None = None):
    """Scrub keys and cookie-like values before a report is stored or sent."""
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
            if key.lower() in {"authorization", "cookie", "set-cookie", "x-api-key"}:
                cleaned[key] = "[redacted]"
            else:
                cleaned[key] = redact(item, keys)
        return cleaned
    return value


def _env_secrets() -> list[str]:
    names = ("OPENROUTER_API_KEY", "CLAUDE_KEY", "SITE_HEALTH_WEBHOOK_SECRET")
    return [os.environ.get(name, "") for name in names]
