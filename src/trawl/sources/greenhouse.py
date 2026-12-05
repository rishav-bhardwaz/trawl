"""Greenhouse job boards via the public Job Board API.

    GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true

One request returns every open job with its description, so there is no
paging and no detail fetch. Descriptions arrive as entity-escaped HTML.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

from trawl.domain.listing import Family, Listing
from trawl.domain.units import WorkUnit
from trawl.errors import SourceBroken
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import employment_type, split_locations, work_mode
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text

API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
_HOSTS = re.compile(r"(^|\.)(boards|job-boards)(\.eu)?\.greenhouse\.io$")


def board_token(url: str) -> str | None:
    parts = urlsplit(url)
    if not _HOSTS.search(parts.hostname or ""):
        return None
    embedded = parse_qs(parts.query).get("for")
    if embedded:
        return embedded[0]
    segments = [s for s in parts.path.split("/") if s]
    if segments and segments[0] == "embed":
        return None
    return segments[0] if segments else None


class Greenhouse(Source):
    name = "greenhouse"
    family = Family.ATS

    def handles(self, url: str) -> bool:
        return board_token(url) is not None

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        url = require(unit, "url")
        token = board_token(url) or url.strip("/").rsplit("/", 1)[-1]
        payload = await ctx.fetcher.get_json(API.format(token=token), params={"content": "true"})
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise SourceBroken(f"greenhouse board {token!r}: no 'jobs' list")
        employer = unit.param("employer")
        listings = tuple(self._listing(job, employer, ctx) for job in payload["jobs"])
        return Page(listings=listings, total=len(listings))

    def _listing(self, job: dict[str, Any], employer: str | None, ctx: SourceContext) -> Listing:
        location = clean_inline((job.get("location") or {}).get("name"))
        offices = [
            clean_inline(o.get("location") or o.get("name")) for o in job.get("offices") or []
        ]
        locations = split_locations(location) or tuple(o for o in offices if o)
        description = html_to_text(job.get("content"))
        title = clean_inline(job.get("title")) or ""
        metadata = {
            m.get("name"): m.get("value") for m in job.get("metadata") or [] if isinstance(m, dict)
        }
        return Listing(
            source=self.name,
            family=self.family,
            external_id=str(job["id"]),
            url=job.get("absolute_url") or "",
            title=title,
            company=employer or clean_inline(job.get("company_name")),
            locations=locations,
            work_mode=work_mode(location, title),
            employment_type=employment_type(
                *(str(v) for v in metadata.values() if isinstance(v, str))
            ),
            description=description,
            posted_at=parse_posted(job.get("first_published") or job.get("updated_at"), ctx.today),
            attributes={
                "departments": [
                    d.get("name") for d in job.get("departments") or [] if d.get("name")
                ],
                "requisition_id": job.get("requisition_id"),
            },
        )
