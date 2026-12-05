"""Lever postings via the public Postings API.

    GET https://api.lever.co/v0/postings/{site}?mode=json      (EU: api.eu.lever.co)

Returns every published posting with plain-text description and lists.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from trawl.domain.listing import Family, Listing, Salary
from trawl.domain.units import WorkUnit
from trawl.errors import SourceBroken
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import employment_type, work_mode
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text
from trawl.text.salary import normalize_period

WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite"}


def site_of(url: str) -> tuple[str, str] | None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    segments = [s for s in parts.path.split("/") if s]
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and segments:
        return ("api.eu.lever.co" if ".eu." in host else "api.lever.co"), segments[0]
    return None


class Lever(Source):
    name = "lever"
    family = Family.ATS

    def handles(self, url: str) -> bool:
        return site_of(url) is not None

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        url = require(unit, "url")
        api_host, site = site_of(url) or ("api.lever.co", url.strip("/").rsplit("/", 1)[-1])
        payload = await ctx.fetcher.get_json(
            f"https://{api_host}/v0/postings/{site}", params={"mode": "json"}
        )
        if not isinstance(payload, list):
            raise SourceBroken(f"lever site {site!r}: expected a list of postings")
        employer = unit.param("employer")
        return Page(
            listings=tuple(self._listing(p, employer, ctx) for p in payload), total=len(payload)
        )

    def _listing(
        self, posting: dict[str, Any], employer: str | None, ctx: SourceContext
    ) -> Listing:
        categories = posting.get("categories") or {}
        locations = tuple(
            loc
            for loc in (
                clean_inline(x)
                for x in categories.get("allLocations") or [categories.get("location")]
            )
            if loc
        )
        sections = [posting.get("descriptionPlain") or html_to_text(posting.get("description"))]
        for block in posting.get("lists") or []:
            items = html_to_text(block.get("content"))
            if items:
                sections.append(f"{clean_inline(block.get('text')) or ''}\n{items}".strip())
        sections.append(posting.get("additionalPlain"))
        description = "\n\n".join(s.strip() for s in sections if s and s.strip()) or None
        salary_range = posting.get("salaryRange") or {}
        title = clean_inline(posting.get("text")) or ""
        return Listing(
            source=self.name,
            family=self.family,
            external_id=posting.get("id"),
            url=posting.get("hostedUrl") or "",
            apply_url=posting.get("applyUrl"),
            title=title,
            company=employer,
            locations=locations,
            country=(posting.get("country") or None),
            work_mode=WORKPLACE.get(str(posting.get("workplaceType") or "").lower())
            or work_mode(*locations, title),  # type: ignore[arg-type]
            employment_type=employment_type(categories.get("commitment")),
            salary=Salary(
                min=salary_range.get("min"),
                max=salary_range.get("max"),
                currency=salary_range.get("currency"),
                period=normalize_period(salary_range.get("interval")),
            )
            if salary_range
            else Salary(),
            description=description,
            posted_at=parse_posted(posting.get("createdAt"), ctx.today),
            attributes={"team": categories.get("team"), "department": categories.get("department")},
        )
