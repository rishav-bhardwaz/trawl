"""LinkedIn public (logged-out) job search.

    search: GET https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search
                ?keywords=&location=&start=N&sortBy=DD&f_TPR=r{seconds}
    detail: GET https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}

Both return HTML fragments, the same ones linkedin.com/jobs renders for
visitors. Results are newest-first (`sortBy=DD`), so the executor can stop as
soon as a page holds nothing new. LinkedIn signals blocks with HTTP 999 or an
auth-wall redirect, which the fetcher already reports as `Blocked`; running
past the last page yields an empty body or HTTP 400.
"""

from __future__ import annotations

import re

from selectolax.lexbor import LexborHTMLParser, LexborNode

from trawl.domain.listing import Family, Listing
from trawl.domain.units import UnitKind, WorkUnit
from trawl.errors import PermanentFetchError
from trawl.sources.base import Page, Source, SourceContext, require
from trawl.text.classify import employment_type, split_locations, work_mode
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text
from trawl.text.salary import parse_salary

SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
DETAIL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"
_URN = re.compile(r"jobPosting:(\d+)")
_URL = re.compile(r"https?://[^\s\"'<>]+")
_VIEW_ID = re.compile(r"/jobs/view/(?:[^/?]*-)?(\d+)")


def _text(node: LexborNode | None) -> str | None:
    return clean_inline(node.text(separator=" ")) if node is not None else None


class LinkedIn(Source):
    name = "linkedin"
    family = Family.BOARD
    kinds = frozenset({UnitKind.SEARCH})
    ordered_by_recency = True
    max_pages = 10

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        start = int(cursor or 0)
        params = {
            "keywords": require(unit, "term"),
            "location": unit.param("location") or "",
            "start": start,
            "sortBy": "DD",
            "f_TPR": f"r{int(ctx.setting('posted_within_days', 7)) * 86400}",
        }
        try:
            response = await ctx.fetcher.get(SEARCH, params=params)
        except PermanentFetchError as exc:
            if exc.status == 400 and start > 0:
                return Page()
            raise
        items = LexborHTMLParser(response.text).css("li")
        listings: dict[str, Listing] = {}
        for item in items:
            card = item.css_first("div.base-card, div.job-search-card, a.base-card") or item
            listing = self._card(card, ctx)
            if listing is not None and listing.external_id not in listings:
                listings[listing.external_id or ""] = listing
        return Page(
            listings=tuple(listings.values()),
            next_cursor=str(start + len(items)) if items else None,
        )

    def _card(self, card: LexborNode, ctx: SourceContext) -> Listing | None:
        link = card.css_first("a.base-card__full-link") or (card if card.tag == "a" else None)
        href = (link.attributes.get("href") if link is not None else None) or ""
        urn = card.attributes.get("data-entity-urn") or ""
        match = _URN.search(urn) or _VIEW_ID.search(href)
        if not match:
            return None
        job_id = match[1]
        location = _text(card.css_first(".job-search-card__location"))
        posted = card.css_first("time")
        salary = _text(card.css_first(".job-search-card__salary-info"))
        title = _text(card.css_first(".base-search-card__title")) or ""
        company_link = card.css_first(".base-search-card__subtitle a")
        return Listing(
            source=self.name,
            family=self.family,
            external_id=job_id,
            url=f"https://www.linkedin.com/jobs/view/{job_id}/",
            title=title,
            company=_text(card.css_first(".base-search-card__subtitle")),
            locations=split_locations(location),
            work_mode=work_mode(location, title),
            salary=parse_salary(salary),
            posted_at=parse_posted(
                (posted.attributes.get("datetime") if posted else None) or _text(posted), ctx.today
            ),
            detail_ref=job_id,
            attributes={
                "company_url": company_link.attributes.get("href") if company_link else None
            },
        )

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        response = await ctx.fetcher.get(DETAIL.format(id=listing.detail_ref))
        tree = LexborHTMLParser(response.text)
        markup = tree.css_first(".show-more-less-html__markup, .description__text")
        criteria: dict[str, str] = {}
        for item in tree.css(".description__job-criteria-item"):
            key, value = _text(item.css_first("h3")), _text(item.css_first("span"))
            if key and value:
                criteria[key.lower()] = value
        apply = tree.css_first("a.apply-button, code#applyUrl")
        apply_url = None
        if apply is not None:
            found = apply.attributes.get("href") or next(iter(_URL.findall(apply.html or "")), None)
            apply_url = found if found and "linkedin.com" not in found else None
        return listing.with_detail(
            description=html_to_text(markup.html) if markup is not None and markup.html else None,
            employment_type=employment_type(criteria.get("employment type")),
            apply_url=apply_url,
            attributes={
                **listing.attributes,
                "seniority": criteria.get("seniority level"),
                "job_function": criteria.get("job function"),
                "industries": criteria.get("industries"),
            },
        )
