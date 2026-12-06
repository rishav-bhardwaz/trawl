"""Indeed search pages.

    search: https://{domain}/jobs?q=&l=&start=N&sort=date&fromage=D
    detail: https://{domain}/viewjob?jk={jobkey}

Indeed sits behind aggressive bot protection, so this source asks the page
loader for a browser first (`prefer_browser`, default on) and works without
one only where plain HTTP happens to get through. The job cards are read from
the JSON the page embeds for its own front-end (`mosaic-provider-jobcards`);
if that moves, visible `data-jk` cards are parsed instead.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlencode

from selectolax.lexbor import LexborHTMLParser

from trawl.domain.listing import Family, Listing, Salary
from trawl.domain.units import UnitKind, WorkUnit
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import employment_type, split_locations, work_mode
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text
from trawl.text.salary import normalize_period, parse_salary

PAGE_SIZE = 10
_MOSAIC = re.compile(
    r'window\.mosaic\.providerData\["mosaic-provider-jobcards"\]\s*=\s*(\{.*?\});\s*\n', re.S
)
_SALARY_TYPES = {
    "YEARLY": "year",
    "MONTHLY": "month",
    "WEEKLY": "week",
    "DAILY": "day",
    "HOURLY": "hour",
}


class Indeed(Source):
    name = "indeed"
    family = Family.BOARD
    kinds = frozenset({UnitKind.SEARCH})
    ordered_by_recency = True
    max_pages = 5

    def _domain(self, ctx: SourceContext) -> str:
        return str(ctx.setting("domain", "in.indeed.com"))

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        start = int(cursor or 0)
        query = {
            "q": require(unit, "term"),
            "l": unit.param("location") or "",
            "start": start,
            "sort": "date",
            "fromage": int(ctx.setting("posted_within_days", 7)),
        }
        url = f"https://{self._domain(ctx)}/jobs?{urlencode(query)}"
        response = await ctx.pages.page(
            url, prefer_browser=bool(ctx.setting("prefer_browser", True))
        )
        results = self._mosaic(response.text)
        listings = (
            tuple(self._from_json(r, ctx) for r in results if r.get("jobkey"))
            if results is not None
            else self._from_html(response.text, ctx)
        )
        return Page(listings=listings, next_cursor=str(start + PAGE_SIZE) if listings else None)

    @staticmethod
    def _mosaic(html: str) -> list[dict[str, Any]] | None:
        match = _MOSAIC.search(html)
        if not match:
            return None
        try:
            data = json.loads(match[1])
        except json.JSONDecodeError:
            return None
        model = (data.get("metaData") or {}).get("mosaicProviderJobCardsModel") or {}
        results = model.get("results")
        return results if isinstance(results, list) else None

    def _job_url(self, jobkey: str, ctx: SourceContext) -> str:
        return f"https://{self._domain(ctx)}/viewjob?jk={jobkey}"

    def _from_json(self, result: dict[str, Any], ctx: SourceContext) -> Listing:
        location = clean_inline(result.get("formattedLocation"))
        extracted = result.get("extractedSalary") or {}
        snippet = (result.get("salarySnippet") or {}).get("text")
        if extracted:
            salary = Salary(
                min=extracted.get("min"),
                max=extracted.get("max"),
                currency=(result.get("salarySnippet") or {}).get("currency") or None,
                period=_SALARY_TYPES.get(str(extracted.get("type", "")).upper())
                or normalize_period(extracted.get("type")),  # type: ignore[arg-type]
                text=snippet,
            )
        else:
            salary = parse_salary(snippet)
        title = clean_inline(result.get("displayTitle") or result.get("title")) or ""
        jobkey = str(result["jobkey"])
        return Listing(
            source=self.name,
            family=self.family,
            external_id=jobkey,
            url=self._job_url(jobkey, ctx),
            title=title,
            company=clean_inline(result.get("company")),
            locations=split_locations(location),
            work_mode="remote" if result.get("remoteLocation") else work_mode(location, title),
            employment_type=employment_type(*(result.get("jobTypes") or [])),
            salary=salary,
            posted_at=parse_posted(
                result.get("pubDate") or result.get("formattedRelativeTime"), ctx.today
            ),
            detail_ref=self._job_url(jobkey, ctx),
        )

    def _from_html(self, html: str, ctx: SourceContext) -> tuple[Listing, ...]:
        listings: dict[str, Listing] = {}
        for anchor in LexborHTMLParser(html).css("a[data-jk]"):
            jobkey = anchor.attributes.get("data-jk")
            if not jobkey or jobkey in listings:
                continue
            card = anchor.parent
            while (
                card is not None
                and card.tag not in ("li", "td", "body")
                and "job_seen_beacon" not in (card.attributes.get("class") or "")
            ):
                card = card.parent
            scope = card or anchor
            title_node = anchor.css_first("span[title]")
            title = clean_inline(
                (title_node.attributes.get("title") if title_node else None) or anchor.text()
            )
            company = scope.css_first('[data-testid="company-name"]')
            location = scope.css_first('[data-testid="text-location"]')
            place = clean_inline(location.text()) if location else None
            listings[jobkey] = Listing(
                source=self.name,
                family=self.family,
                external_id=jobkey,
                url=self._job_url(jobkey, ctx),
                title=title or "",
                company=clean_inline(company.text()) if company else None,
                locations=split_locations(place),
                work_mode=work_mode(place, title),
                detail_ref=self._job_url(jobkey, ctx),
            )
        return tuple(listings.values())

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        assert listing.detail_ref
        response = await ctx.pages.page(
            listing.detail_ref, prefer_browser=bool(ctx.setting("prefer_browser", True))
        )
        node = LexborHTMLParser(response.text).css_first("#jobDescriptionText")
        return listing.with_detail(
            description=html_to_text(node.html) if node is not None and node.html else None
        )
