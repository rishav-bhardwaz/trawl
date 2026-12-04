"""Recognising "you have been blocked" - including when it arrives as HTTP 200.

Bot walls rarely use honest status codes. A Cloudflare challenge is a 403 *or*
a 200 page titled "Just a moment..."; LinkedIn answers 999 or redirects to an
auth wall; PerimeterX and DataDome serve a captcha shell. Treating any of
these as "zero results" is how a scraper reports success while collecting
nothing, so they are detected explicitly and surface as `Blocked`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

BLOCK_STATUS = {401: "HTTP 401", 403: "HTTP 403", 451: "HTTP 451", 999: "HTTP 999 (LinkedIn)"}
_LOGIN_PATH = re.compile(r"/(authwall|uas/login|login|signin|checkpoint)(/|$|\?)", re.I)
_MARKERS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"<title>\s*just a moment\.\.\.\s*</title>|cf-chl-|challenge-platform", re.I),
        "cloudflare challenge",
    ),
    (re.compile(r"attention required!\s*\|\s*cloudflare", re.I), "cloudflare block"),
    (re.compile(r"px-captcha|_pxCaptcha|perimeterx", re.I), "perimeterx captcha"),
    (re.compile(r"captcha-delivery\.com|datadome", re.I), "datadome captcha"),
    (
        re.compile(
            r"please verify you are a human|are you a robot\??|unusual traffic from your", re.I
        ),
        "human verification",
    ),
    (
        re.compile(r"<title>\s*access denied\s*</title>|errors\.edgesuite\.net", re.I),
        "akamai access denied",
    ),
)
SCAN_CHARS = 30_000


@dataclass(frozen=True)
class Verdict:
    blocked: bool
    reason: str | None = None


OK = Verdict(False)


class BlockDetector:
    def __init__(self, extra_markers: dict[str, str] | None = None) -> None:
        self.markers = list(_MARKERS)
        for reason, pattern in (extra_markers or {}).items():
            self.markers.append((re.compile(pattern, re.I), reason))

    def inspect(
        self, *, status: int, url: str, body: str, requested_url: str | None = None
    ) -> Verdict:
        if status in BLOCK_STATUS:
            return Verdict(True, BLOCK_STATUS[status])
        final_path = urlsplit(url).path
        if requested_url is not None and url != requested_url and _LOGIN_PATH.search(final_path):
            return Verdict(True, f"redirected to login ({final_path})")
        head = body[:SCAN_CHARS]
        for pattern, reason in self.markers:
            if pattern.search(head):
                return Verdict(True, reason)
        return OK
