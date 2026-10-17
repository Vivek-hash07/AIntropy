"""Fixed cuts for the website desk.

These numbers were chosen before the fixture run. They are not fitted to it.
"""

from __future__ import annotations

from dataclasses import dataclass

# Time to first byte. A page that has not started talking by then is slow.
LATENCY_MS = 1500

# Certificate age. Under two weeks is urgent. Under a month is a warning.
CERT_HIGH_DAYS = 14
CERT_MEDIUM_DAYS = 30

# Bodies smaller than this are not worth a compression complaint.
LARGE_BODY = 8000

MAX_REDIRECTS = 5
LINK_SAMPLE = 12
BODY_CAP = 256 * 1024
FETCH_TIMEOUT = 3.0

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

# Order is the order in the report. A new probe goes at the end.
PROBE_ORDER = [
    "status",
    "latency",
    "https",
    "cert",
    "hsts",
    "nosniff",
    "framing",
    "compression",
    "title",
    "description",
    "viewport",
    "language",
    "h1",
    "noindex",
    "robots",
    "sitemap",
    "links",
    "mixed",
]

# What "healthy" covers. Named here so a reader can see the edges.
SCOPE = [
    ("status", "The homepage answers, and the answer is not an error."),
    ("latency", "The first byte arrives within 1.5 seconds."),
    ("https", "The final page is served over HTTPS."),
    ("cert", "The certificate is valid and has more than 14 days left."),
    ("hsts", "HTTPS responses send Strict-Transport-Security."),
    ("nosniff", "The response sends X-Content-Type-Options: nosniff."),
    ("framing", "The page sets a frame policy so it cannot be embedded."),
    ("compression", "A large body is gzip or brotli compressed."),
    ("title", "The page has a title."),
    ("description", "The page has a meta description."),
    ("viewport", "The page has a viewport tag."),
    ("language", "The html tag has a lang attribute."),
    ("h1", "The page has one h1."),
    ("noindex", "The homepage is allowed to be indexed."),
    ("robots", "robots.txt does not block the whole site. A missing file is listed and does not, by itself, degrade the site."),
    ("sitemap", "sitemap.xml exists and looks like a sitemap."),
    ("links", "A sample of same-origin links answers."),
    ("mixed", "An HTTPS page does not load scripts or images over HTTP."),
]

ACTIONS = {
    "status": "The homepage did not load. Fix the status in the evidence before anything else.",
    "latency": "The first byte was slow. Look at the server and the redirect chain.",
    "https": "Serve the site over HTTPS and redirect HTTP to it.",
    "cert": "Renew the TLS certificate.",
    "hsts": "Send a Strict-Transport-Security header on HTTPS responses.",
    "nosniff": "Send X-Content-Type-Options: nosniff.",
    "framing": "Send X-Frame-Options or a Content-Security-Policy frame-ancestors directive.",
    "compression": "Compress large responses with gzip or brotli.",
    "title": "Add a title to the page.",
    "description": "Add a meta description.",
    "viewport": "Add a viewport meta tag so the page fits a phone.",
    "language": "Set lang on the html tag.",
    "h1": "Use one h1 on the page.",
    "noindex": "Remove noindex from the homepage if the page should be found.",
    "robots": "Fix robots.txt. A missing file is a small miss. Disallow: / hides the whole site.",
    "sitemap": "Publish a sitemap at /sitemap.xml.",
    "links": "Fix the broken same-origin links named in the evidence.",
    "mixed": "Load scripts and images over HTTPS.",
}


@dataclass
class Finding:
    id: str
    ok: bool | None
    severity: str
    evidence: str
    elapsed_ms: float

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ok": self.ok,
            "severity": self.severity,
            "evidence": self.evidence,
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


def verdict_for(findings: list[Finding]) -> str:
    """Down means a visitor cannot trust or load the page.

    Degraded means something important is wrong. A low item is listed
    and does not change the verdict on its own.
    """
    failed = [item for item in findings if item.ok is False]
    if any(item.severity == "critical" for item in failed):
        return "down"
    if any(item.severity in ("high", "medium") for item in failed):
        return "degraded"
    return "healthy"


def sort_failed(findings: list[Finding]) -> list[Finding]:
    order = {name: index for index, name in enumerate(PROBE_ORDER)}
    failed = [item for item in findings if item.ok is False]
    return sorted(
        failed,
        key=lambda item: (-SEVERITY_RANK.get(item.severity, 0), order.get(item.id, 99)),
    )
