"""Workable career pages via the JSON endpoints apply.workable.com uses.

    list:   POST https://apply.workable.com/api/v3/accounts/{account}/jobs   {"query": "", "token": <next>}
    detail: GET  https://apply.workable.com/api/v2/accounts/{account}/jobs/{shortcode}

Paging is by continuation token (`nextPage`), carried as the cursor.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from trawl.domain.listing import Family, Listing
from trawl.domain.units import WorkUnit
from trawl.errors import SourceBroken
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import employment_type
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text

BASE = "https://apply.workable.com/api"
WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "on_site": "onsite", "onsite": "onsite"}
TYPES = {
    "full": "full time",
    "part": "part time",
    "contract": "contract",
    "temporary": "temporary",
    "internship": "internship",
}


def account_of(url: str) -> str | None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    segments = [s for s in parts.path.split("/") if s]
    if host == "apply.workable.com" and segments and segments[0] != "api":
        return segments[0]
    if host.endswith(".workable.com") and host not in ("apply.workable.com", "www.workable.com"):
        return host.split(".")[0]
    return None


def _place(location: dict[str, Any]) -> str | None:
    parts = [location.get("city"), location.get("region"), location.get("country")]
    return ", ".join(p for p in parts if p) or None


class Workable(Source):
    name = "workable"
    family = Family.ATS

    def handles(self, url: str) -> bool:
        return account_of(url) is not None

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        url = require(unit, "url")
        account = account_of(url) or url.strip("/").rsplit("/", 1)[-1]
        body: dict[str, Any] = {
            "query": unit.param("term") or "",
            "location": [],
            "department": [],
            "worktype": [],
            "remote": [],
        }
        if cursor:
            body["token"] = cursor
        payload = await ctx.fetcher.post_json(f"{BASE}/v3/accounts/{account}/jobs", body)
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            raise SourceBroken(f"workable {account!r}: no 'results' list")
        employer = unit.param("employer")
        listings = tuple(self._card(account, job, employer, ctx) for job in results)
        token = payload.get("nextPage")
        return Page(
            listings=listings,
            next_cursor=token if token and results else None,
            total=payload.get("total"),
        )

    def _card(
        self, account: str, job: dict[str, Any], employer: str | None, ctx: SourceContext
    ) -> Listing:
        locations = [job.get("location") or {}, *(job.get("locations") or [])]
        places = tuple(dict.fromkeys(p for p in (_place(loc) for loc in locations) if p))
        codes = {
            str(loc.get("countryCode") or "").upper() for loc in locations if loc.get("countryCode")
        }
        shortcode = job["shortcode"]
        mode = WORKPLACE.get(str(job.get("workplace") or "").lower()) or (
            "remote" if job.get("remote") else None
        )
        return Listing(
            source=self.name,
            family=self.family,
            external_id=shortcode,
            url=f"https://apply.workable.com/{account}/j/{shortcode}/",
            title=clean_inline(job.get("title")) or "",
            company=employer,
            locations=places,
            country=codes.pop() if len(codes) == 1 else None,
            work_mode=mode,  # type: ignore[arg-type]
            employment_type=employment_type(TYPES.get(str(job.get("type") or "").lower())),
            posted_at=parse_posted(job.get("published"), ctx.today),
            detail_ref=f"{BASE}/v2/accounts/{account}/jobs/{shortcode}",
            attributes={"department": job.get("department")},
        )

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        assert listing.detail_ref
        payload = await ctx.fetcher.get_json(listing.detail_ref)
        if not isinstance(payload, dict):
            raise SourceBroken(f"workable detail is not an object: {listing.detail_ref}")
        parts = [html_to_text(payload.get(k)) for k in ("description", "requirements", "benefits")]
        return listing.with_detail(description="\n\n".join(p for p in parts if p) or None)
