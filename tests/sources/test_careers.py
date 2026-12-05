import datetime as dt

import respx

from tests.sources.conftest import collect
from trawl.domain.units import WorkUnit
from trawl.sources.base import Delegate
from trawl.sources.careers import Careers
from trawl.sources.greenhouse import Greenhouse
from trawl.sources.lever import Lever
from trawl.sources.registry import SourceRegistry

JSONLD_PAGE = """<html><head><script type="application/ld+json">
[{"@type": "JobPosting", "title": "Estimation Engineer", "url": "/careers/estimation-engineer",
  "identifier": {"value": "EST-1"}, "datePosted": "2026-12-01", "employmentType": ["FULL_TIME"],
  "hiringOrganization": {"name": "Godrej Works", "sameAs": "https://www.godrejworks.example"},
  "jobLocation": {"address": {"addressLocality": "Mumbai", "addressRegion": "MH", "addressCountry": "IN"}},
  "description": "&lt;p&gt;Price tenders.&lt;/p&gt;"},
 {"@type": "JobPosting", "title": "Remote BIM Modeller", "jobLocationType": "TELECOMMUTE",
  "url": "https://godrejworks.example/careers/bim"}]
</script></head><body></body></html>"""

EMBED_PAGE = """<html><body><h1>Join us</h1>
<iframe src="https://boards.greenhouse.io/embed/job_board?for=acmeinfra"></iframe></body></html>"""

LINKS_PAGE = """<html><body>
<a href="/careers/">Careers home</a>
<a href="/careers/site-engineer-pune">Site Engineer - Pune</a>
<a href="/careers/site-engineer-pune#apply">Apply</a>
<a href="https://other.example/jobs/x">Partner job</a>
<a href="/careers/brochure.pdf">Brochure</a>
<a href="/jobs/qa-qc-manager"> QA/QC
   Manager </a>
<a rel="next" href="/careers/?page=2">Next</a>
</body></html>"""


def careers_unit(url="https://godrejworks.example/careers/"):
    return WorkUnit.board("r", "careers", url, "Godrej Works")


@respx.mock
async def test_jsonld_listings(ctx):
    respx.get("https://godrejworks.example/careers/").respond(200, text=JSONLD_PAGE)
    page = await Careers().page(careers_unit(), None, ctx)
    first, second = page.listings
    assert first.url == "https://godrejworks.example/careers/estimation-engineer"
    assert first.external_id == "EST-1"
    assert (first.company, first.company_domain) == ("Godrej Works", "godrejworks.example")
    assert first.locations == ("Mumbai, MH",)
    assert (first.country, first.employment_type) == ("IN", "full_time")
    assert first.description == "Price tenders."
    assert first.posted_at == dt.date(2026, 12, 1)
    assert not first.needs_detail
    assert second.work_mode == "remote"


@respx.mock
async def test_embedded_ats_delegates(ctx):
    registry = SourceRegistry([Careers(), Greenhouse(), Lever()])
    ctx.route = lambda url: registry.for_board(url).name
    respx.get("https://acme.example/careers").respond(200, text=EMBED_PAGE)
    page = await Careers().page(careers_unit("https://acme.example/careers"), None, ctx)
    assert page.delegate == Delegate(
        "greenhouse", "https://boards.greenhouse.io/embed/job_board?for=acmeinfra"
    )
    assert page.listings == ()


@respx.mock
async def test_link_crawl_and_next_page(ctx):
    respx.get("https://godrejworks.example/careers/", params={"page": "2"}).respond(
        200, text="<html><body>No more</body></html>"
    )
    respx.get("https://godrejworks.example/careers/").respond(200, text=LINKS_PAGE)
    page = await Careers().page(careers_unit(), None, ctx)
    assert [(x.title, x.url) for x in page.listings] == [
        ("Site Engineer - Pune", "https://godrejworks.example/careers/site-engineer-pune"),
        ("QA/QC Manager", "https://godrejworks.example/jobs/qa-qc-manager"),
    ]
    assert all(x.needs_detail for x in page.listings)
    assert page.next_cursor == "https://godrejworks.example/careers/?page=2"
    assert len(await collect(Careers(), careers_unit(), ctx)) == 2


@respx.mock
async def test_detail_from_jsonld_or_main_content(ctx):
    respx.get("https://godrejworks.example/careers/").respond(200, text=LINKS_PAGE)
    respx.get("https://godrejworks.example/careers/site-engineer-pune").respond(
        200,
        text='<script type="application/ld+json">{"@type":"JobPosting","title":"Site Engineer (Civil)",'
        '"description":"<p>Pour slabs.</p>","jobLocation":{"address":"Pune"}}</script>',
    )
    respx.get("https://godrejworks.example/jobs/qa-qc-manager").respond(
        200,
        text="<html><nav>Menu</nav><main><h2>QA/QC Manager</h2><p>Own ITPs.</p></main><footer>(c)</footer></html>",
    )
    source = Careers()
    first, second = (await source.page(careers_unit(), None, ctx)).listings
    one = await source.detail(first, ctx)
    assert (one.title, one.description, one.locations) == (
        "Site Engineer (Civil)",
        "Pour slabs.",
        ("Pune",),
    )
    assert one.url == first.url
    two = await source.detail(second, ctx)
    assert two.description == "QA/QC Manager\nOwn ITPs."
