"""Stable identity for listings.

`job_key` must not change between runs for the same listing, or incremental
scraping and warehouse history both break. URLs are noisy (tracking
parameters, case, trailing slashes), so the source's own id is preferred and
the URL is canonicalised when it is the only identity available.
"""

from __future__ import annotations

import hashlib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = frozenset(
    {
        "gclid",
        "fbclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "igshid",
        "ref",
        "refid",
        "ref_id",
        "referrer",
        "trk",
        "trkinfo",
        "trackingid",
        "src",
        "source",
        "lever-source",
        "lever-origin",
        "gh_src",
        "utm",
        "position",
        "pagenum",
        "originalsubdomain",
        "currentjobid",
        "eid",
    }
)
DEFAULT_PORTS = {"http": 80, "https": 443}


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower() or "https"
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = f":{parts.port}" if parts.port and parts.port != DEFAULT_PORTS.get(scheme) else ""
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=False)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((scheme, host + port, path, urlencode(query), ""))


def job_key(source: str, external_id: str | None, url: str) -> str:
    identity = (
        f"id:{external_id.strip()}"
        if external_id and external_id.strip()
        else f"url:{canonical_url(url)}"
    )
    return hashlib.sha256(f"{source}|{identity}".encode()).hexdigest()
