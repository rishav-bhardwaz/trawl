"""Workday career sites via the CXS JSON endpoints the site itself calls.

    board:  https://{tenant}.wd{N}.myworkdayjobs.com/{locale?}/{site}
    search: POST https://{host}/wday/cxs/{tenant}/{site}/jobs   {"limit", "offset", "searchText", "appliedFacets"}
    detail: GET  https://{host}/wday/cxs/{tenant}/{site}{externalPath}

Search results carry only title, location text and a relative posted date;
descriptions need a detail call each, so listings come back with a
`detail_ref` and the executor fetches details only for new keys.

Workday reports `total` reliably only on the first page; later pages say 0.
The cursor therefore carries the offset *and* the total from page one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from trawl.domain.listing import Family, Listing
from trawl.domain.units import WorkUnit
from trawl.errors import SourceBroken
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import country as country_code
from trawl.text.classify import employment_type, split_locations, work_mode
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text

PAGE_SIZE = 20
_HOST = re.compile(r"^(?P<tenant>[a-z0-9-]+)\.(?P<pod>wd\d+)\.myworkdayjobs\.com$", re.I)
_LOCALE = re.compile(r"^[a-z]{2}-[A-Z]{2}$")


@dataclass(frozen=True)
class Site:
    host: str
    tenant: str
    site: str

    @property
    def api(self) -> str:
        return f"https://{self.host}/wday/cxs/{self.tenant}/{self.site}"

    @property
    def public(self) -> str:
        return f"https://{self.host}/{self.site}"


def site_of(url: str) -> Site | None:
    parts = urlsplit(url)
    match = _HOST.match(parts.hostname or "")
    if not match:
        return None
    segments = [s for s in parts.path.split("/") if s]
    if segments and _LOCALE.match(segments[0]):
        segments = segments[1:]
    if not segments or segments[0] in ("wday", "job"):
        return None
    return Site(host=parts.hostname or "", tenant=match["tenant"].lower(), site=segments[0])


class Workday(Source):
    name = "workday"
    family = Family.ATS
    max_pages = 50

    def handles(self, url: str) -> bool:
        return site_of(url) is not None

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        url = require(unit, "url")
        site = site_of(url)
        if site is None:
            raise ValueError(f"not a Workday career site URL: {url}")
        offset, total = (int(x) for x in cursor.split(":")) if cursor else (0, -1)
        body = {
            "appliedFacets": {},
            "limit": PAGE_SIZE,
            "offset": offset,
            "searchText": unit.param("term") or "",
        }
        payload = await ctx.fetcher.post_json(f"{site.api}/jobs", body)
        postings = payload.get("jobPostings") if isinstance(payload, dict) else None
        if not isinstance(postings, list):
            raise SourceBroken(f"workday {site.tenant}/{site.site}: no 'jobPostings' list")
        if total < 0:
            total = int(payload.get("total") or 0)
        employer = unit.param("employer")
        listings = tuple(
            self._card(site, p, employer, ctx) for p in postings if p.get("externalPath")
        )
        next_offset = offset + len(postings)
        more = bool(postings) and next_offset < total
        return Page(
            listings=listings, next_cursor=f"{next_offset}:{total}" if more else None, total=total
        )

    def _card(
        self, site: Site, posting: dict[str, Any], employer: str | None, ctx: SourceContext
    ) -> Listing:
        path = posting["externalPath"]
        bullets = posting.get("bulletFields") or []
        location = clean_inline(posting.get("locationsText"))
        return Listing(
            source=self.name,
            family=self.family,
            external_id=f"{site.tenant}:{bullets[0]}" if bullets else None,
            url=f"{site.public}{path}",
            title=clean_inline(posting.get("title")) or "",
            company=employer,
            locations=()
            if location and re.match(r"^\d+ locations?$", location, re.I)
            else split_locations(location),
            work_mode=work_mode(location, posting.get("remoteType")),
            posted_at=parse_posted(posting.get("postedOn"), ctx.today),
            detail_ref=f"{site.api}{path}",
        )

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        assert listing.detail_ref
        payload = await ctx.fetcher.get_json(listing.detail_ref)
        info = payload.get("jobPostingInfo") if isinstance(payload, dict) else None
        if not isinstance(info, dict):
            raise SourceBroken(f"workday detail without jobPostingInfo: {listing.detail_ref}")
        locations = tuple(
            dict.fromkeys(
                loc
                for loc in (
                    clean_inline(x)
                    for x in [info.get("location"), *(info.get("additionalLocations") or [])]
                )
                if loc
            )
        )
        country = (info.get("country") or {}).get("descriptor")
        company = listing.company or clean_inline(
            (payload.get("hiringOrganization") or {}).get("name")
        )
        return listing.with_detail(
            description=html_to_text(info.get("jobDescription")),
            locations=locations or listing.locations,
            company=company,
            employment_type=employment_type(info.get("timeType")),
            work_mode=listing.work_mode or work_mode(*locations, info.get("remoteType")),
            apply_url=info.get("externalUrl"),
            country=listing.country
            or (country_code((country,)) if isinstance(country, str) else None),
            posted_at=parse_posted(info.get("startDate"), ctx.today) or listing.posted_at,
            attributes={**listing.attributes, "country": country},
        )
