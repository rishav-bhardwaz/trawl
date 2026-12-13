import datetime as dt
import json

import pytest
import respx

from tests.sources.conftest import collect, fixture_json
from trawl.domain.units import WorkUnit
from trawl.sources.workday import Workday, site_of

BOARD = "https://shapoorji.wd3.myworkdayjobs.com/en-US/Careers"
API = "https://shapoorji.wd3.myworkdayjobs.com/wday/cxs/shapoorji/Careers"


@pytest.mark.parametrize(
    ("url", "site"),
    [
        (BOARD, "Careers"),
        ("https://shapoorji.wd3.myworkdayjobs.com/Careers/job/x", "Careers"),
        ("https://shapoorji.wd3.myworkdayjobs.com/wday/cxs/x", None),
        ("https://myworkdayjobs.com/Careers", None),
    ],
)
def test_site_of(url, site):
    parsed = site_of(url)
    assert (parsed.site if parsed else None) == site


@respx.mock
async def test_pages_use_the_first_pages_total(ctx):
    route = respx.post(f"{API}/jobs").mock(
        side_effect=[
            respx.MockResponse(200, json=fixture_json("workday_page1.json")),
            respx.MockResponse(200, json=fixture_json("workday_page2.json")),
        ]
    )
    unit = WorkUnit.board("r", "workday", BOARD, "Shapoorji")
    listings = await collect(Workday(), unit, ctx)

    assert [json.loads(call.request.content)["offset"] for call in route.calls] == [0, 2]
    assert [x.external_id for x in listings] == [
        "shapoorji:R-1001",
        "shapoorji:R-1002",
        "shapoorji:R-1003",
    ]
    assert (
        listings[0].url
        == "https://shapoorji.wd3.myworkdayjobs.com/Careers/job/Mumbai/Project-Manager---Highways_R-1001"
    )
    assert listings[0].posted_at == dt.date(2026, 12, 3)
    assert listings[1].locations == ()  # "2 Locations" is not a place
    assert all(x.needs_detail for x in listings)


@respx.mock
async def test_detail(ctx):
    respx.post(f"{API}/jobs").respond(200, json=fixture_json("workday_page1.json"))
    respx.get(f"{API}/job/Pune/Planning-Engineer_R-1002").respond(
        200, json=fixture_json("workday_detail.json")
    )
    source = Workday()
    page = await source.page(WorkUnit.board("r", "workday", BOARD), None, ctx)
    detailed = await source.detail(page.listings[1], ctx)

    assert detailed.description == "Baseline and update the P6 programme."
    assert detailed.locations == ("Pune", "Nagpur")
    assert detailed.company == "Shapoorji Group"
    assert detailed.country == "IN"
    assert detailed.employment_type == "full_time"
    assert detailed.apply_url.endswith("/apply")
    assert not detailed.needs_detail
    assert detailed.job_key == page.listings[1].job_key
