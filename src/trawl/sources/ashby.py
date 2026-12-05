"""Ashby job boards via the public posting API.

GET https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true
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

API = "https://api.ashbyhq.com/posting-api/job-board/{board}"
WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}


def board_of(url: str) -> str | None:
    parts = urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    if (parts.hostname or "") == "jobs.ashbyhq.com" and segments:
        return segments[0]
    return None


def _salary(compensation: dict[str, Any] | None) -> Salary:
    if not compensation:
        return Salary()
    for component in compensation.get("summaryComponents") or []:
        if str(component.get("compensationType", "")).lower() == "salary":
            return Salary(
                min=component.get("minValue"),
                max=component.get("maxValue"),
                currency=component.get("currencyCode"),
                period=normalize_period(component.get("interval")),
                text=compensation.get("compensationTierSummary"),
            )
    summary = compensation.get("compensationTierSummary")
    return Salary(text=summary) if summary else Salary()


class Ashby(Source):
    name = "ashby"
    family = Family.ATS

    def handles(self, url: str) -> bool:
        return board_of(url) is not None

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        url = require(unit, "url")
        board = board_of(url) or url.strip("/").rsplit("/", 1)[-1]
        payload = await ctx.fetcher.get_json(
            API.format(board=board), params={"includeCompensation": "true"}
        )
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            raise SourceBroken(f"ashby board {board!r}: no 'jobs' list")
        employer = unit.param("employer")
        listings = tuple(
            self._listing(job, employer, ctx) for job in jobs if job.get("isListed", True)
        )
        return Page(listings=listings, total=len(listings))

    def _listing(self, job: dict[str, Any], employer: str | None, ctx: SourceContext) -> Listing:
        primary = clean_inline(job.get("location"))
        secondary = [clean_inline(s.get("location")) for s in job.get("secondaryLocations") or []]
        locations = tuple(dict.fromkeys(loc for loc in [primary, *secondary] if loc))
        address = (job.get("address") or {}).get("postalAddress") or {}
        country = address.get("addressCountry")
        title = clean_inline(job.get("title")) or ""
        mode = WORKPLACE.get(
            str(job.get("workplaceType") or "").lower().replace("-", "").replace("_", "")
        )
        if mode is None and job.get("isRemote"):
            mode = "remote"
        return Listing(
            source=self.name,
            family=self.family,
            external_id=job.get("id"),
            url=job.get("jobUrl") or "",
            apply_url=job.get("applyUrl"),
            title=title,
            company=employer,
            locations=locations,
            country=country if isinstance(country, str) and len(country) == 2 else None,
            work_mode=mode or work_mode(*locations, title),  # type: ignore[arg-type]
            employment_type=employment_type(_split_camel(job.get("employmentType"))),
            salary=_salary(job.get("compensation")),
            description=job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml")),
            posted_at=parse_posted(job.get("publishedAt"), ctx.today),
            attributes={"department": job.get("department"), "team": job.get("team")},
        )


def _split_camel(value: str | None) -> str | None:
    """'FullTime' -> 'Full Time'."""
    if not value:
        return None
    return "".join(f" {ch}" if ch.isupper() and i else ch for i, ch in enumerate(value))
