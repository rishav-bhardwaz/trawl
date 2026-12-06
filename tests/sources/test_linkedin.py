import datetime as dt

import pytest
import respx

from tests.sources.conftest import fixture_text
from trawl.domain.units import WorkUnit
from trawl.errors import Blocked
from trawl.sources.linkedin import DETAIL, SEARCH, LinkedIn

UNIT = WorkUnit.search("r", "linkedin", "site engineer", "Pune")


@respx.mock
async def test_search_page(ctx):
    route = respx.get(SEARCH).respond(200, text=fixture_text("linkedin_search.html"))
    page = await LinkedIn().page(UNIT, None, ctx)
    params = route.calls[0].request.url.params
    assert (params["keywords"], params["location"], params["sortBy"], params["f_TPR"]) == (
        "site engineer",
        "Pune",
        "DD",
        "r604800",
    )

    first, second = page.listings
    assert page.next_cursor == "3"
    assert first.external_id == "4091000001"
    assert first.url == "https://www.linkedin.com/jobs/view/4091000001/"
    assert (first.title, first.company) == ("Site Engineer (Civil)", "Acme Infra")
    assert first.locations == ("Pune, Maharashtra, India",)
    assert (first.salary.min, first.salary.max, first.salary.currency) == (600000, 900000, "INR")
    assert first.posted_at == dt.date(2026, 12, 4)
    assert first.needs_detail
    assert second.posted_at == dt.date(2026, 11, 21)
    assert second.work_mode == "hybrid"


@respx.mock
async def test_running_past_the_end(ctx):
    respx.get(SEARCH).respond(400)
    assert (await LinkedIn().page(UNIT, "975", ctx)).listings == ()
    respx.get(SEARCH).respond(200, text="")
    page = await LinkedIn().page(UNIT, "25", ctx)
    assert (page.listings, page.next_cursor) == ((), None)


@respx.mock
async def test_http_999_is_a_block(ctx):
    respx.get(SEARCH).respond(999)
    with pytest.raises(Blocked, match="999"):
        await LinkedIn().page(UNIT, None, ctx)


@respx.mock
async def test_detail(ctx):
    respx.get(SEARCH).respond(200, text=fixture_text("linkedin_search.html"))
    respx.get(DETAIL.format(id="4091000001")).respond(
        200, text=fixture_text("linkedin_detail.html")
    )
    source = LinkedIn()
    card = (await source.page(UNIT, None, ctx)).listings[0]
    full = await source.detail(card, ctx)
    assert full.description == "Responsibilities\n\n- Supervise RCC works\n- Maintain DPRs"
    assert full.employment_type == "full_time"
    assert full.apply_url == "https://careers.acme.example/apply/77"
    assert full.attributes["seniority"] == "Mid-Senior level"
    assert full.job_key == card.job_key
