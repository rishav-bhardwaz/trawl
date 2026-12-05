"""Any company careers page.

In order of reliability:

1. **JSON-LD** - postings embedded as schema.org JobPosting are taken as-is.
2. **Embedded ATS** - if the page links, frames or scripts a board another
   source handles (Greenhouse embed, Lever, Workday...), the unit is
   delegated to that source, which reads the ATS API instead of HTML.
3. **Link crawl** - job-looking links on the same site become cards; each is
   enriched from its own page (JSON-LD first, main content otherwise). Only
   new links are fetched, so a steady-state run costs one request.

`rel="next"` pagination on the listing page is followed.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser

from trawl.domain.listing import Family, Listing
from trawl.domain.units import WorkUnit
from trawl.sources.base import Delegate, Page, Source, SourceContext, require
from trawl.text import jsonld
from trawl.text.classify import employment_type, work_mode
from trawl.text.dates import parse_posted
from trawl.text.html import clean_inline, html_to_text

JOB_PATH = re.compile(
    r"/(jobs?|careers?|positions?|openings?|vacanc(y|ies)|requisitions?|opportunit(y|ies))/[^/?#]{3,}",
    re.I,
)
SKIP_PATH = re.compile(
    r"\.(pdf|docx?|jpe?g|png|gif|svg|zip)$|/(search|login|signin|apply/?$|category|tag|feed)/?",
    re.I,
)
MAX_LINKS = 100
MAX_DESCRIPTION = 60_000


def _site(host: str) -> str:
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


class Careers(Source):
    name = "careers"
    family = Family.WEB
    max_pages = 5

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        url = cursor or require(unit, "url")
        response = await ctx.pages.page(url)
        html, final = response.text, response.url
        employer = unit.param("employer")
        tree = LexborHTMLParser(html)
        next_link = tree.css_first('a[rel="next"], link[rel="next"]')
        next_url = urljoin(final, next_link.attributes.get("href") or "") if next_link else None
        next_cursor = next_url if next_url and next_url != final else None

        postings = jsonld.job_postings(html)
        if postings:
            listings = tuple(self.from_posting(p, final, employer, ctx) for p in postings)
            return Page(listings=listings, next_cursor=next_cursor)

        if cursor is None:
            delegate = self._embedded_board(tree, final, ctx)
            if delegate is not None:
                return Page(delegate=delegate)

        return Page(listings=self._crawl(tree, final, employer), next_cursor=next_cursor)

    def _embedded_board(
        self, tree: LexborHTMLParser, base: str, ctx: SourceContext
    ) -> Delegate | None:
        for node in tree.css("iframe[src], a[href], script[src]"):
            raw = node.attributes.get("src") or node.attributes.get("href")
            if not raw or raw.startswith(("#", "mailto:", "javascript:")):
                continue
            candidate = urljoin(base, raw)
            name = ctx.route(candidate)
            if name and name != self.name:
                return Delegate(source=name, url=candidate)
        return None

    def _crawl(
        self, tree: LexborHTMLParser, base: str, employer: str | None
    ) -> tuple[Listing, ...]:
        site = _site(urlsplit(base).hostname or "")
        seen: dict[str, Listing] = {}
        for anchor in tree.css("a[href]"):
            href = urljoin(base, anchor.attributes.get("href") or "").split("#", 1)[0]
            parts = urlsplit(href)
            if parts.scheme not in ("http", "https") or _site(parts.hostname or "") != site:
                continue
            if (
                href.rstrip("/") == base.rstrip("/")
                or not JOB_PATH.search(parts.path)
                or SKIP_PATH.search(parts.path)
            ):
                continue
            title = clean_inline(anchor.text(separator=" "))
            if not title or len(title) < 3 or href in seen:
                continue
            seen[href] = Listing(
                source=self.name,
                family=self.family,
                url=href,
                title=title[:300],
                company=employer,
                detail_ref=href,
            )
            if len(seen) >= MAX_LINKS:
                break
        return tuple(seen.values())

    def from_posting(
        self, posting: dict[str, Any], page_url: str, employer: str | None, ctx: SourceContext
    ) -> Listing:
        title = clean_inline(posting.get("title")) or ""
        url = posting.get("url") if isinstance(posting.get("url"), str) else None
        return Listing(
            source=self.name,
            family=self.family,
            external_id=jsonld.identifier(posting),
            url=urljoin(page_url, url) if url else page_url,
            title=title,
            **self._fields(posting, employer, ctx),
        )

    def _fields(
        self, posting: dict[str, Any], employer: str | None, ctx: SourceContext
    ) -> dict[str, Any]:
        org = posting.get("hiringOrganization") or {}
        locations = jsonld.locations(posting)
        location_type = str(posting.get("jobLocationType") or "")
        kinds = posting.get("employmentType")
        same_as = org.get("sameAs") if isinstance(org, dict) else None
        return {
            "company": employer or jsonld._text(org),
            "company_domain": _site(urlsplit(same_as).hostname or "") or None
            if isinstance(same_as, str)
            else None,
            "locations": locations,
            "country": jsonld.country(posting),
            "work_mode": "remote"
            if "telecommute" in location_type.lower()
            else work_mode(*locations, posting.get("title")),
            "employment_type": employment_type(
                *(kinds if isinstance(kinds, list) else [kinds]) if kinds else ()
            ),
            "salary": jsonld.salary(posting),
            "description": (html_to_text(posting.get("description")) or "")[:MAX_DESCRIPTION]
            or None,
            "posted_at": parse_posted(posting.get("datePosted"), ctx.today),
        }

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        assert listing.detail_ref
        response = await ctx.pages.page(listing.detail_ref)
        postings = jsonld.job_postings(response.text)
        if postings:
            fields = self._fields(postings[0], listing.company, ctx)
            title = clean_inline(postings[0].get("title")) or listing.title
            return listing.with_detail(title=title, **fields)
        tree = LexborHTMLParser(response.text)
        for selector in ("script", "style", "nav", "header", "footer", "noscript", "form"):
            for node in tree.css(selector):
                node.decompose()
        main = (
            tree.css_first("main, article, [role=main], .job-description, #job-description")
            or tree.body
        )
        text = html_to_text(main.html) if main is not None and main.html else None
        return listing.with_detail(description=(text or "")[:MAX_DESCRIPTION] or None)
