import datetime as dt

import respx

from tests.sources.conftest import fixture_text
from trawl.domain.units import WorkUnit
from trawl.fetch import PageLoader
from trawl.fetch.client import Response
from trawl.sources.indeed import Indeed

UNIT = WorkUnit.search("r", "indeed", "site engineer", "Pune")
CARDS_HTML = """<ul><li><div class="job_seen_beacon">
<h2 class="jobTitle"><a data-jk="ffff000000000001"><span title="QA/QC Engineer">QA/QC Engineer</span></a></h2>
<span data-testid="company-name">Tata Projects</span><div data-testid="text-location">Hybrid work in Noida, Uttar Pradesh</div>
</div></li></ul>"""


class Browser:
    def __init__(self, pages):
        self.pages = pages
        self.urls = []

    async def render(self, url, *, wait_for=None):
        self.urls.append(url)
        return Response(url=url, status=200, text=self.pages[len(self.urls) - 1])

    async def aclose(self):
        pass


async def test_mosaic_cards_through_the_browser(ctx):
    browser = Browser([fixture_text("indeed_search.html")])
    ctx.pages = PageLoader(ctx.fetcher, browser)
    page = await Indeed().page(UNIT, None, ctx)

    assert "sort=date" in browser.urls[0]
    assert "fromage=7" in browser.urls[0]
    site, billing = page.listings
    assert page.next_cursor == "10"
    assert site.url == "https://in.indeed.com/viewjob?jk=a1b2c3d4e5f60001"
    assert (site.salary.min, site.salary.max, site.salary.period, site.salary.currency) == (
        30000,
        45000,
        "month",
        "INR",
    )
    assert site.employment_type == "full_time"
    assert site.posted_at == dt.date(2025, 12, 4)
    assert billing.work_mode == "remote"
    assert billing.posted_at == dt.date(2026, 12, 2)


@respx.mock
async def test_html_cards_over_plain_http_when_configured(ctx):
    ctx.settings = {"prefer_browser": False, "domain": "in.indeed.com"}
    respx.get(url__startswith="https://in.indeed.com/jobs").respond(200, text=CARDS_HTML)
    (card,) = (await Indeed().page(UNIT, None, ctx)).listings
    assert (card.title, card.company) == ("QA/QC Engineer", "Tata Projects")
    assert card.work_mode == "hybrid"


async def test_empty_page_ends_paging(ctx):
    ctx.pages = PageLoader(ctx.fetcher, Browser(["<html><body>No jobs</body></html>"]))
    page = await Indeed().page(UNIT, "20", ctx)
    assert (page.listings, page.next_cursor) == ((), None)


async def test_detail(ctx):
    browser = Browser(
        [
            fixture_text("indeed_search.html"),
            '<div id="jobDescriptionText"><p>Execute <b>RCC</b>.</p></div>',
        ]
    )
    ctx.pages = PageLoader(ctx.fetcher, browser)
    source = Indeed()
    card = (await source.page(UNIT, None, ctx)).listings[0]
    assert (await source.detail(card, ctx)).description == "Execute RCC."
