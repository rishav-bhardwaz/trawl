"""SmartRecruiters via the public Posting API.

list:   GET https://api.smartrecruiters.com/v1/companies/{company}/postings?limit=100&offset=N
detail: GET https://api.smartrecruiters.com/v1/companies/{company}/postings/{id}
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

API = "https://api.smartrecruiters.com/v1/companies/{company}/postings"
PAGE_SIZE = 100
HOSTS = ("jobs.smartrecruiters.com", "careers.smartrecruiters.com")
SECTIONS = ("companyDescription", "jobDescription", "qualifications", "additionalInformation")


def company_of(url: str) -> str | None:
    parts = urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    return segments[0] if (parts.hostname or "") in HOSTS and segments else None


class SmartRecruiters(Source):
    name = "smartrecruiters"
    family = Family.ATS
    max_pages = 30

    def handles(self, url: str) -> bool:
        return company_of(url) is not None

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        company = (
            company_of(require(unit, "url")) or require(unit, "url").strip("/").rsplit("/", 1)[-1]
        )
        offset = int(cursor or 0)
        payload = await ctx.fetcher.get_json(
            API.format(company=company), params={"limit": PAGE_SIZE, "offset": offset}
        )
        content = payload.get("content") if isinstance(payload, dict) else None
        if not isinstance(content, list):
            raise SourceBroken(f"smartrecruiters {company!r}: no 'content' list")
        total = int(payload.get("totalFound") or 0)
        employer = unit.param("employer")
        listings = tuple(self._card(company, p, employer, ctx) for p in content)
        next_offset = offset + len(content)
        return Page(
            listings=listings,
            next_cursor=str(next_offset) if content and next_offset < total else None,
            total=total,
        )

    def _card(
        self, company: str, posting: dict[str, Any], employer: str | None, ctx: SourceContext
    ) -> Listing:
        location = posting.get("location") or {}
        place = clean_inline(location.get("fullLocation")) or ", ".join(
            p for p in (location.get("city"), location.get("region")) if p
        )
        mode = (
            "remote" if location.get("remote") else ("hybrid" if location.get("hybrid") else None)
        )
        country = (location.get("country") or "").upper() or None
        return Listing(
            source=self.name,
            family=self.family,
            external_id=str(posting["id"]),
            url=f"https://jobs.smartrecruiters.com/{company}/{posting['id']}",
            title=clean_inline(posting.get("name")) or "",
            company=employer or clean_inline((posting.get("company") or {}).get("name")),
            locations=(place,) if place else (),
            country=country if country and len(country) == 2 else None,
            work_mode=mode,  # type: ignore[arg-type]
            employment_type=employment_type((posting.get("typeOfEmployment") or {}).get("label")),
            posted_at=parse_posted(posting.get("releasedDate"), ctx.today),
            detail_ref=f"{API.format(company=company)}/{posting['id']}",
            attributes={
                "department": (posting.get("department") or {}).get("label"),
                "experience_level": (posting.get("experienceLevel") or {}).get("label"),
            },
        )

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        assert listing.detail_ref
        payload = await ctx.fetcher.get_json(listing.detail_ref)
        sections = (
            ((payload.get("jobAd") or {}).get("sections") or {})
            if isinstance(payload, dict)
            else {}
        )
        parts = []
        for key in SECTIONS:
            section = sections.get(key) or {}
            text = html_to_text(section.get("text"))
            if text:
                title = clean_inline(section.get("title"))
                parts.append(f"{title}\n{text}" if title else text)
        return listing.with_detail(
            description="\n\n".join(parts) or None,
            apply_url=payload.get("applyUrl") if isinstance(payload, dict) else None,
        )
