"""Naukri.com search via the JSON API its web app calls.

    search: GET https://www.naukri.com/jobapi/v3/search?keyword=&location=&pageNo=N&noOfResults=20...
    detail: GET https://www.naukri.com/jobapi/v4/job/{jobId}

The API expects the web app's client headers (`appid`, `systemid`). They are
settings rather than constants because Naukri changes them; when it starts
demanding a recaptcha token the API answers 406/"recaptcha required", which
is reported as a block - never as zero results.
"""

from __future__ import annotations

import re
from typing import Any

from trawl.domain.listing import Family, Listing
from trawl.domain.units import UnitKind, WorkUnit
from trawl.errors import Blocked, PermanentFetchError, SourceBroken
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import split_locations, work_mode
from trawl.text.dates import parse_posted
from trawl.text.experience import parse_experience
from trawl.text.html import clean_inline, html_to_text
from trawl.text.salary import parse_salary

SEARCH = "https://www.naukri.com/jobapi/v3/search"
DETAIL = "https://www.naukri.com/jobapi/v4/job/{id}"
PAGE_SIZE = 20
DEFAULT_HEADERS = {"appid": "109", "systemid": "Naukri", "clientid": "d3skt0p"}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class Naukri(Source):
    name = "naukri"
    family = Family.BOARD
    kinds = frozenset({UnitKind.SEARCH})
    max_pages = 10
    default_country = "IN"

    def _headers(self, ctx: SourceContext) -> dict[str, str]:
        return {
            **DEFAULT_HEADERS,
            **(ctx.setting("headers") or {}),
            "Referer": "https://www.naukri.com/",
        }

    async def _json(
        self, url: str, ctx: SourceContext, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            payload = await ctx.fetcher.get_json(url, params=params, headers=self._headers(ctx))
        except PermanentFetchError as exc:
            if exc.status in (400, 406):
                raise Blocked(
                    url,
                    f"naukri refused the request (HTTP {exc.status}, likely recaptcha)",
                    exc.status,
                ) from exc
            raise
        if isinstance(payload, dict) and "recaptcha" in str(payload.get("message", "")).lower():
            raise Blocked(url, "naukri demands a recaptcha token")
        return payload

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        term = require(unit, "term")
        location = unit.param("location") or ""
        page_no = int(cursor or 1)
        seo_key = f"{_slug(term)}-jobs" + (f"-in-{_slug(location)}" if location else "")
        params = {
            "noOfResults": PAGE_SIZE,
            "urlType": "search_by_key_loc" if location else "search_by_keyword",
            "searchType": "adv",
            "keyword": term,
            "location": location,
            "pageNo": page_no,
            "jobAge": int(ctx.setting("posted_within_days", 7)),
            "k": term,
            "l": location,
            "seoKey": seo_key,
            "src": "jobsearchDesk",
        }
        payload = await self._json(SEARCH, ctx, params)
        jobs = payload.get("jobDetails") if isinstance(payload, dict) else None
        if jobs is None and isinstance(payload, dict) and "noOfJobs" in payload:
            jobs = []
        if not isinstance(jobs, list):
            raise SourceBroken("naukri search: no 'jobDetails' list")
        total = int(payload.get("noOfJobs") or 0)
        listings = tuple(self._card(job, ctx) for job in jobs if job.get("jobId"))
        more = bool(jobs) and page_no * PAGE_SIZE < total
        return Page(listings=listings, next_cursor=str(page_no + 1) if more else None, total=total)

    def _card(self, job: dict[str, Any], ctx: SourceContext) -> Listing:
        placeholders = {
            p.get("type"): p.get("label")
            for p in job.get("placeholders") or []
            if isinstance(p, dict)
        }
        location = clean_inline(placeholders.get("location"))
        url = job.get("jdURL") or job.get("staticUrl") or ""
        if url.startswith("/"):
            url = f"https://www.naukri.com{url}"
        skills = tuple(s.strip() for s in (job.get("tagsAndSkills") or "").split(",") if s.strip())
        title = clean_inline(job.get("title")) or ""
        return Listing(
            source=self.name,
            family=self.family,
            external_id=str(job["jobId"]),
            url=url,
            title=title,
            company=clean_inline(job.get("companyName")),
            locations=split_locations(location, separators=",;|/"),  # city lists, no states
            country="IN",
            work_mode=work_mode(location, title),
            experience=parse_experience(placeholders.get("experience")),
            salary=parse_salary(placeholders.get("salary"), default_currency="INR"),
            skills=skills,
            posted_at=parse_posted(
                job.get("createdDate") or job.get("footerPlaceholderLabel"), ctx.today
            ),
            detail_ref=str(job["jobId"]),
            attributes={"company_id": job.get("companyId")},
        )

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        payload = await self._json(DETAIL.format(id=listing.detail_ref), ctx)
        details = payload.get("jobDetails") if isinstance(payload, dict) else None
        if not isinstance(details, dict):
            raise SourceBroken(f"naukri detail {listing.detail_ref}: no 'jobDetails'")
        employment = (details.get("employmentType") or "").lower()
        return listing.with_detail(
            description=html_to_text(details.get("description")),
            employment_type="full_time"
            if "full time" in employment
            else ("part_time" if "part time" in employment else None),
            apply_url=details.get("applyRedirectUrl") or None,
        )
