"""GET a URL, follow a few redirects, and refuse a private hop.

The desk only reads. It never sends POST, PUT, or a body.
"""

from __future__ import annotations

import http.client
import socket
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from site_health.guard import Refused, _as_ip, check_peer, is_blocked_ip, refuse_target
from site_health.taxonomy import BODY_CAP, FETCH_TIMEOUT, MAX_REDIRECTS

USER_AGENT = "site-health/1.0"


@dataclass
class Page:
    requested_url: str
    final_url: str
    status: int | None
    headers: dict[str, str]
    body: str
    body_bytes: int
    elapsed_ms: float
    ttfb_ms: float
    error: str | None = None
    hops: list[str] = field(default_factory=list)
    tls: bool = False
    cert_days: float | None = None
    cert_error: str | None = None
    fetched: list[str] = field(default_factory=list)


@dataclass
class Small:
    """A secondary GET: robots, sitemap, or one link. Body is capped."""

    url: str
    status: int | None
    headers: dict[str, str]
    body: str
    error: str | None = None
    elapsed_ms: float = 0.0


def _host_header(parts) -> str:
    host = parts.hostname or ""
    if parts.port and parts.port not in (80, 443):
        return f"{host}:{parts.port}"
    return host


def _path_of(parts) -> str:
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    return path


def _decode(raw: bytes, headers: dict[str, str]) -> str:
    charset = "utf-8"
    content_type = headers.get("content-type", "")
    for piece in content_type.split(";"):
        piece = piece.strip()
        if piece.lower().startswith("charset="):
            charset = piece.split("=", 1)[1].strip() or "utf-8"
    try:
        return raw.decode(charset, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def _cert_days(sock) -> float | None:
    if sock is None:
        return None
    cert = sock.getpeercert()
    if not cert:
        return None
    raw = cert.get("notAfter")
    if not raw:
        return None
    expires = ssl.cert_time_to_seconds(raw)
    return (expires - time.time()) / 86400


def _one(
    url: str,
    *,
    timeout: float,
    body_cap: int,
    allow_loopback: bool,
) -> tuple[int, dict[str, str], bytes, float, float, bool, float | None, str | None]:
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    timeout = max(0.2, timeout)
    if _as_ip(host) is None:
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise OSError("dns lookup failed") from exc
        ips = {item[4][0] for item in infos}
        if any(is_blocked_ip(ip, allow_loopback=allow_loopback) for ip in ips):
            raise Refused("that name points at a private address")
    if parts.scheme == "https":
        context = ssl.create_default_context()
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(
            host, port, timeout=timeout, context=context
        )
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
    started = time.perf_counter()
    cert_days = None
    cert_error = None
    tls = parts.scheme == "https"
    try:
        try:
            conn.connect()
        except ssl.SSLError as exc:
            cert_error = " ".join(str(exc).split())[:180]
            raise
        peer = conn.sock.getpeername()[0]
        check_peer(peer, allow_loopback=allow_loopback)
        # Read the certificate before the body. Connection: close drops the
        # socket once the response has been read, and the dates go with it.
        if tls:
            try:
                cert_days = _cert_days(conn.sock)
            except (ssl.SSLError, OSError, ValueError):
                cert_days = None
        conn.request(
            "GET",
            _path_of(parts),
            headers={
                "Host": _host_header(parts),
                "User-Agent": USER_AGENT,
                "Accept": "*/*",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        response = conn.getresponse()
        ttfb_ms = (time.perf_counter() - started) * 1000
        raw = response.read(body_cap + 1)
        elapsed_ms = (time.perf_counter() - started) * 1000
        headers = {key.lower(): value for key, value in response.getheaders()}
        return response.status, headers, raw, elapsed_ms, ttfb_ms, tls, cert_days, cert_error
    finally:
        conn.close()


def follow(
    url: str,
    *,
    allow_loopback: bool,
    timeout: float = FETCH_TIMEOUT,
    body_cap: int = BODY_CAP,
    max_redirects: int = MAX_REDIRECTS,
) -> Page:
    refusal = refuse_target(url, allow_loopback=allow_loopback)
    if refusal:
        raise Refused(refusal)
    hops: list[str] = []
    current = url
    seen = {current}
    started = time.perf_counter()
    for _ in range(max_redirects + 1):
        hops.append(current)
        try:
            status, headers, raw, elapsed_ms, ttfb_ms, tls, cert_days, cert_error = _one(
                current,
                timeout=timeout,
                body_cap=body_cap,
                allow_loopback=allow_loopback,
            )
        except Refused as exc:
            return Page(
                requested_url=url,
                final_url=current,
                status=None,
                headers={},
                body="",
                body_bytes=0,
                elapsed_ms=(time.perf_counter() - started) * 1000,
                ttfb_ms=0,
                error=exc.reason,
                hops=hops,
                fetched=list(hops),
            )
        except ssl.SSLError as exc:
            message = " ".join(str(exc).split())[:180]
            return Page(
                requested_url=url,
                final_url=current,
                status=None,
                headers={},
                body="",
                body_bytes=0,
                elapsed_ms=(time.perf_counter() - started) * 1000,
                ttfb_ms=0,
                error=message or "TLS handshake failed",
                hops=hops,
                tls=True,
                cert_error=message or "TLS handshake failed",
                fetched=list(hops),
            )
        except (socket.timeout, TimeoutError):
            return Page(
                requested_url=url,
                final_url=current,
                status=None,
                headers={},
                body="",
                body_bytes=0,
                elapsed_ms=(time.perf_counter() - started) * 1000,
                ttfb_ms=0,
                error="timed out",
                hops=hops,
                fetched=list(hops),
            )
        except http.client.HTTPException as exc:
            message = " ".join(str(exc).split())[:180] or "bad response"
            return Page(
                requested_url=url,
                final_url=current,
                status=None,
                headers={},
                body="",
                body_bytes=0,
                elapsed_ms=(time.perf_counter() - started) * 1000,
                ttfb_ms=0,
                error=message,
                hops=hops,
                fetched=list(hops),
            )
        except OSError as exc:
            message = " ".join(str(exc).split())[:180] or "connection failed"
            return Page(
                requested_url=url,
                final_url=current,
                status=None,
                headers={},
                body="",
                body_bytes=0,
                elapsed_ms=(time.perf_counter() - started) * 1000,
                ttfb_ms=0,
                error=message,
                hops=hops,
                fetched=list(hops),
            )
        if status in (301, 302, 303, 307, 308):
            location = headers.get("location")
            if not location:
                return _page(url, current, status, headers, raw, elapsed_ms, ttfb_ms, tls, cert_days, cert_error, hops, "redirect had no location")
            nxt = urljoin(current, location)
            reason = refuse_target(nxt, allow_loopback=allow_loopback)
            if reason:
                return _page(
                    url, current, None, {}, b"", elapsed_ms, ttfb_ms, tls, cert_days, cert_error, hops,
                    "refused a redirect to a non-public address",
                )
            if nxt in seen:
                return _page(
                    url, current, None, {}, b"", elapsed_ms, ttfb_ms, tls, cert_days, cert_error, hops,
                    "redirect loop",
                )
            if len(hops) > max_redirects:
                return _page(
                    url, current, None, {}, b"", elapsed_ms, ttfb_ms, tls, cert_days, cert_error, hops,
                    "too many redirects",
                )
            seen.add(nxt)
            current = nxt
            continue
        return _page(url, current, status, headers, raw, elapsed_ms, ttfb_ms, tls, cert_days, cert_error, hops, None)
    return _page(url, current, None, {}, b"", (time.perf_counter() - started) * 1000, 0, False, None, None, hops, "too many redirects")


def _page(url, final, status, headers, raw, elapsed_ms, ttfb_ms, tls, cert_days, cert_error, hops, error) -> Page:
    clipped = raw[:BODY_CAP]
    return Page(
        requested_url=url,
        final_url=final,
        status=status,
        headers=headers,
        body=_decode(clipped, headers) if clipped else "",
        body_bytes=len(raw),
        elapsed_ms=elapsed_ms,
        ttfb_ms=ttfb_ms,
        error=error,
        hops=list(hops),
        tls=tls,
        cert_days=cert_days,
        cert_error=cert_error,
        fetched=list(hops),
    )


def get_small(url: str, *, allow_loopback: bool, timeout: float = FETCH_TIMEOUT) -> Small:
    """GET used for robots, sitemaps, and link samples. Errors stay on the object."""
    started = time.perf_counter()
    try:
        page = follow(url, allow_loopback=allow_loopback, timeout=timeout, body_cap=32 * 1024, max_redirects=3)
    except Refused as exc:
        return Small(url, None, {}, "", exc.reason, (time.perf_counter() - started) * 1000)
    return Small(
        url=page.final_url,
        status=page.status,
        headers=page.headers,
        body=page.body,
        error=page.error,
        elapsed_ms=page.elapsed_ms,
    )


def addresses_look_public(ips: list[str], *, allow_loopback: bool) -> bool:
    if not ips:
        return False
    return not any(is_blocked_ip(ip, allow_loopback=allow_loopback) for ip in ips)
