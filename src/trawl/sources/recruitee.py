"""Recruitee career sites via the public offers API.

GET https://{company}.recruitee.com/api/offers/
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from trawl.domain.listing import Family, Listing, Salary, WorkMode
from trawl.domain.units import WorkUnit
from trawl.errors import SourceBroken
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import employment_type, work_mode
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text
from trawl.text.salary import normalize_period


def company_of(url: str) -> str | None:
    host = urlsplit(url).hostname or ""
    if (
        host.endswith(".recruitee.com")
        and host.count(".") == 2
        and not host.startswith(("www.", "app."))
    ):
        return host.split(".")[0]
    return None


class Recruitee(Source):
    name = "recruitee"
    family = Family.ATS

    def handles(self, url: str) -> bool:
        return company_of(url) is not None

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        url = require(unit, "url")
        company = company_of(url) or url
        payload = await ctx.fetcher.get_json(f"https://{company}.recruitee.com/api/offers/")
        offers = payload.get("offers") if isinstance(payload, dict) else None
        if not isinstance(offers, list):
            raise SourceBroken(f"recruitee {company!r}: no 'offers' list")
        employer = unit.param("employer")
        listings = tuple(
            self._listing(o, employer, ctx)
            for o in offers
            if o.get("status", "published") == "published"
        )
        return Page(listings=listings, total=len(listings))

    def _listing(self, offer: dict[str, Any], employer: str | None, ctx: SourceContext) -> Listing:
        places = [
            ", ".join(p for p in (loc.get("city"), loc.get("state")) if p)
            for loc in offer.get("locations") or []
        ] or [clean_inline(offer.get("location")) or ""]
        locations = tuple(dict.fromkeys(p for p in places if p))
        mode: WorkMode | None
        if offer.get("remote"):
            mode = "remote"
        elif offer.get("hybrid"):
            mode = "hybrid"
        elif offer.get("on_site"):
            mode = "onsite"
        else:
            mode = work_mode(*locations)
        salary = offer.get("salary") or {}
        description = "\n\n".join(
            text
            for text in (
                html_to_text(offer.get("description")),
                html_to_text(offer.get("requirements")),
            )
            if text
        )
        return Listing(
            source=self.name,
            family=self.family,
            external_id=str(offer["id"]),
            url=offer.get("careers_url") or "",
            apply_url=offer.get("careers_apply_url"),
            title=clean_inline(offer.get("title")) or "",
            company=employer or clean_inline(offer.get("company_name")),
            locations=locations,
            country=(offer.get("country_code") or None),
            work_mode=mode,
            employment_type=employment_type(
                (offer.get("employment_type_code") or "")
                .replace("fulltime", "full time")
                .replace("parttime", "part time")
            ),
            salary=Salary(
                min=_number(salary.get("min")),
                max=_number(salary.get("max")),
                currency=salary.get("currency"),
                period=normalize_period(salary.get("period")),
            )
            if salary
            else Salary(),
            description=description or None,
            posted_at=parse_posted(
                (offer.get("published_at") or "").replace(" UTC", "+00:00"), ctx.today
            ),
            attributes={"department": offer.get("department")},
        )


def _number(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None
