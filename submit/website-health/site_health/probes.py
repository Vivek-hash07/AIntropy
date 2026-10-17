"""The action layer. Each check reads a response and writes one finding.

Evidence quotes measurements (a status, a count, a path). It does not quote
page text, so a page cannot pass an instruction into the reasoner.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from site_health.fetch import Page, Small
from site_health.taxonomy import (
    CERT_HIGH_DAYS,
    CERT_MEDIUM_DAYS,
    LARGE_BODY,
    LATENCY_MS,
    LINK_SAMPLE,
    PROBE_ORDER,
    Finding,
)


@dataclass
class Ctx:
    page: Page
    allow_loopback: bool
    require_tls: bool
    fetch: object  # callable(url) -> Small
    fetched: list[str]


class _Html(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.title = ""
        self.lang = ""
        self.h1 = 0
        self.description = False
        self.viewport = False
        self.noindex = False
        self.hrefs: list[str] = []
        self.http_assets: list[str] = []

    def handle_starttag(self, tag, attrs):
        bag = {key.lower(): (value or "") for key, value in attrs}
        if tag == "html" and not self.lang:
            self.lang = bag.get("lang", "").strip()
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            name = (bag.get("name") or bag.get("http-equiv") or "").lower()
            content = bag.get("content", "")
            if name == "description" and content.strip():
                self.description = True
            if name == "viewport" and content.strip():
                self.viewport = True
            if name in {"robots", "googlebot"} and "noindex" in content.lower():
                self.noindex = True
        elif tag == "h1":
            self.h1 += 1
        elif tag == "a" and bag.get("href"):
            self.hrefs.append(bag["href"])
        if tag in {"script", "img", "iframe", "link", "audio", "video", "source"}:
            url = bag.get("src") or bag.get("href") or ""
            if url.lower().startswith("http://"):
                self.http_assets.append(url)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def _na(check_id: str, evidence: str, elapsed: float) -> Finding:
    return Finding(check_id, None, "low", evidence, elapsed)


def _fail(check_id: str, severity: str, evidence: str, elapsed: float) -> Finding:
    return Finding(check_id, False, severity, evidence, elapsed)


def _ok(check_id: str, evidence: str, elapsed: float) -> Finding:
    return Finding(check_id, True, "low", evidence, elapsed)


def _loaded(page: Page) -> bool:
    return page.status is not None and page.status < 500 and page.error is None


def _indexable_status(page: Page) -> bool:
    return page.status is not None and page.status < 400 and page.error is None


def parse_html(body: str) -> _Html:
    parser = _Html()
    try:
        parser.feed(body)
        parser.close()
    except Exception:
        # A broken page is still a page. The counts we already have stand.
        pass
    return parser


def robots_blocks_all(text: str) -> bool:
    """True when the `*` group disallows `/` and does not allow `/` again."""
    groups: list[dict] = []
    current: dict | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = [part.strip() for part in line.split(":", 1)]
        key = key.lower()
        if key == "user-agent":
            if current is None or current["rules"]:
                current = {"agents": [value.lower()], "rules": []}
                groups.append(current)
            else:
                current["agents"].append(value.lower())
        elif key in {"allow", "disallow"}:
            if current is None:
                current = {"agents": ["*"], "rules": []}
                groups.append(current)
            current["rules"].append((key, value))
    blocked = False
    for group in groups:
        if "*" not in group["agents"]:
            continue
        for kind, value in group["rules"]:
            if kind == "disallow" and value == "/":
                blocked = True
            elif kind == "allow" and value == "/":
                blocked = False
    return blocked


def same_origin_links(page: Page, hrefs: list[str], limit: int) -> list[str]:
    base = urlsplit(page.final_url)
    found: list[str] = []
    seen: set[str] = set()
    for href in hrefs:
        lowered = href.strip().lower()
        if not href or lowered.startswith(("mailto:", "tel:", "javascript:", "data:", "#")):
            continue
        absolute = urljoin(page.final_url, href)
        parts = urlsplit(absolute)
        if parts.scheme not in {"http", "https"}:
            continue
        if parts.netloc.lower() != base.netloc.lower():
            continue
        clean = parts._replace(fragment="").geturl()
        if clean.rstrip("/") == page.final_url.rstrip("/"):
            continue
        if clean in seen:
            continue
        seen.add(clean)
        found.append(clean)
        if len(found) >= limit:
            break
    return found


def _origin(page: Page) -> str:
    parts = urlsplit(page.final_url)
    return f"{parts.scheme}://{parts.netloc}"


def assess(page: Page, ctx: Ctx) -> list[Finding]:
    elapsed = page.elapsed_ms
    findings: list[Finding] = []

    if page.cert_error and page.status is None:
        findings.append(_na("status", "TLS failed before a status", elapsed))
    elif page.error or page.status is None:
        evidence = page.error or "no response"
        findings.append(_fail("status", "critical", evidence, elapsed))
    elif page.status >= 500:
        findings.append(_fail("status", "critical", f"HTTP {page.status}", elapsed))
    elif page.status >= 400:
        findings.append(_fail("status", "high", f"HTTP {page.status}", elapsed))
    else:
        findings.append(_ok("status", f"HTTP {page.status}", elapsed))

    if page.status is None or page.error:
        findings.append(_na("latency", "no response to time", elapsed))
    elif page.ttfb_ms > LATENCY_MS:
        findings.append(_fail("latency", "medium", f"first byte in {page.ttfb_ms:.0f} ms", page.ttfb_ms))
    else:
        findings.append(_ok("latency", f"first byte in {page.ttfb_ms:.0f} ms", page.ttfb_ms))

    final = urlsplit(page.final_url)
    if page.error and page.status is None:
        findings.append(_na("https", "no page", elapsed))
    elif final.scheme == "https":
        findings.append(_ok("https", "final URL is https", elapsed))
    elif not ctx.require_tls:
        findings.append(_na("https", "http is allowed for this target", elapsed))
    else:
        findings.append(_fail("https", "high", "final URL is not https", elapsed))

    findings.extend(_cert(page, elapsed))
    findings.extend(_headers(page, elapsed))
    findings.extend(_html_checks(page, elapsed))
    if _indexable_status(page):
        findings.extend(_secondary(page, ctx))
    else:
        for name in ("robots", "sitemap", "links"):
            findings.append(_na(name, "homepage did not load cleanly", elapsed))
    return _ordered(findings)


def _cert(page: Page, elapsed: float) -> list[Finding]:
    if not page.tls:
        return [_na("cert", "not a TLS response", elapsed)]
    if page.cert_error:
        return [_fail("cert", "critical", page.cert_error, elapsed)]
    if page.cert_days is None:
        return [_fail("cert", "high", "certificate dates were not readable", elapsed)]
    days = page.cert_days
    if days < 0:
        return [_fail("cert", "critical", "certificate is expired", elapsed)]
    if days < CERT_HIGH_DAYS:
        return [_fail("cert", "high", f"certificate expires in {days:.0f} days", elapsed)]
    if days < CERT_MEDIUM_DAYS:
        return [_fail("cert", "medium", f"certificate expires in {days:.0f} days", elapsed)]
    return [_ok("cert", f"certificate has {days:.0f} days left", elapsed)]


def _headers(page: Page, elapsed: float) -> list[Finding]:
    out: list[Finding] = []
    if not _loaded(page):
        return [
            _na("hsts", "no successful response", elapsed),
            _na("nosniff", "no successful response", elapsed),
            _na("framing", "no successful response", elapsed),
            _na("compression", "no successful response", elapsed),
        ]
    headers = page.headers
    if urlsplit(page.final_url).scheme != "https":
        out.append(_na("hsts", "not https", elapsed))
    elif "strict-transport-security" in headers:
        out.append(_ok("hsts", "Strict-Transport-Security is set", elapsed))
    else:
        out.append(_fail("hsts", "medium", "no Strict-Transport-Security header", elapsed))

    nosniff = headers.get("x-content-type-options", "").lower()
    if "nosniff" in nosniff:
        out.append(_ok("nosniff", "nosniff is set", elapsed))
    else:
        out.append(_fail("nosniff", "low", "no X-Content-Type-Options: nosniff", elapsed))

    framing = headers.get("x-frame-options", "")
    csp = headers.get("content-security-policy", "").lower()
    if framing or "frame-ancestors" in csp:
        out.append(_ok("framing", "a frame policy is set", elapsed))
    else:
        out.append(_fail("framing", "low", "no frame policy", elapsed))

    encoding = headers.get("content-encoding", "").lower()
    if any(name in encoding for name in ("gzip", "br", "deflate", "zstd")):
        out.append(_ok("compression", f"content-encoding {encoding}", elapsed))
    elif page.body_bytes < LARGE_BODY:
        out.append(_ok("compression", "body is small", elapsed))
    else:
        out.append(_fail("compression", "low", f"uncompressed body of {page.body_bytes} bytes", elapsed))
    return out


def _html_checks(page: Page, elapsed: float) -> list[Finding]:
    names = ("title", "description", "viewport", "language", "h1", "noindex", "mixed")
    if not _loaded(page):
        return [_na(name, "no successful response", elapsed) for name in names]
    doc = parse_html(page.body)
    out: list[Finding] = []
    title = " ".join(doc.title.split())
    if title:
        out.append(_ok("title", "title is present", elapsed))
    else:
        out.append(_fail("title", "medium", "title is empty", elapsed))
    if doc.description:
        out.append(_ok("description", "meta description is present", elapsed))
    else:
        out.append(_fail("description", "low", "no meta description", elapsed))
    if doc.viewport:
        out.append(_ok("viewport", "viewport is present", elapsed))
    else:
        out.append(_fail("viewport", "medium", "no viewport meta tag", elapsed))
    if doc.lang:
        out.append(_ok("language", "lang is set", elapsed))
    else:
        out.append(_fail("language", "low", "html has no lang", elapsed))
    if doc.h1 == 1:
        out.append(_ok("h1", "one h1", elapsed))
    else:
        out.append(_fail("h1", "low", f"{doc.h1} h1 tags", elapsed))

    header_robots = page.headers.get("x-robots-tag", "").lower()
    if doc.noindex or "noindex" in header_robots:
        out.append(_fail("noindex", "high", "noindex is set", elapsed))
    else:
        out.append(_ok("noindex", "page is indexable", elapsed))

    if urlsplit(page.final_url).scheme != "https":
        out.append(_na("mixed", "not https", elapsed))
    elif doc.http_assets:
        out.append(_fail("mixed", "high", f"{len(doc.http_assets)} http asset(s)", elapsed))
    else:
        out.append(_ok("mixed", "no http assets", elapsed))
    return out


def _secondary(page: Page, ctx: Ctx) -> list[Finding]:
    origin = _origin(page)
    robots_url = origin + "/robots.txt"
    sitemap_url = origin + "/sitemap.xml"
    doc = parse_html(page.body)
    links = same_origin_links(page, doc.hrefs, LINK_SAMPLE)
    jobs = [robots_url, sitemap_url, *links]
    ctx.fetched.extend(jobs)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        got = list(pool.map(ctx.fetch, jobs))
    by_url = dict(zip(jobs, got))
    elapsed = (time.perf_counter() - started) * 1000
    return [
        _robots(by_url[robots_url], elapsed),
        _sitemap(by_url[sitemap_url], elapsed),
        _links(links, [by_url[url] for url in links], elapsed),
    ]


def _robots(page: Small, elapsed: float) -> Finding:
    if page.error or page.status is None:
        return _fail("robots", "low", page.error or "no robots.txt response", elapsed)
    if page.status != 200:
        return _fail("robots", "low", f"robots.txt returned HTTP {page.status}", elapsed)
    if robots_blocks_all(page.body):
        return _fail("robots", "high", "robots.txt disallows the whole site", elapsed)
    return _ok("robots", "robots.txt allows the site", elapsed)


def _sitemap(page: Small, elapsed: float) -> Finding:
    if page.error or page.status is None:
        return _fail("sitemap", "low", page.error or "no sitemap response", elapsed)
    if page.status != 200:
        return _fail("sitemap", "low", f"sitemap.xml returned HTTP {page.status}", elapsed)
    text = page.body.lower()
    if "<urlset" in text or "<sitemapindex" in text:
        return _ok("sitemap", "sitemap.xml is present", elapsed)
    return _fail("sitemap", "low", "sitemap.xml is not a sitemap", elapsed)


def _links(urls: list[str], pages: list[Small], elapsed: float) -> Finding:
    if not urls:
        return _ok("links", "no same-origin links to sample", elapsed)
    bad: list[str] = []
    for url, page in zip(urls, pages):
        path = urlsplit(url).path or "/"
        if page.error or page.status is None or page.status >= 400:
            bad.append(path)
    if bad:
        shown = ", ".join(bad[:5])
        return _fail("links", "high", f"{len(bad)} broken link(s): {shown}", elapsed)
    return _ok("links", f"{len(urls)} same-origin link(s) answered", elapsed)


def _ordered(findings: list[Finding]) -> list[Finding]:
    rank = {name: index for index, name in enumerate(PROBE_ORDER)}
    return sorted(findings, key=lambda item: rank.get(item.id, 99))
