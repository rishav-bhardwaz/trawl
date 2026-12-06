import datetime as dt

import pytest
import respx

from trawl.domain.units import WorkUnit
from trawl.errors import Blocked
from trawl.sources.naukri import DETAIL, SEARCH, Naukri

UNIT = WorkUnit.search("r", "naukri", "Quantity Surveyor", "Navi Mumbai")


def job(n, **extra):
    return {
        "jobId": f"0112260{n:05d}",
        "title": "Quantity Surveyor",
        "companyName": "Acme Infra",
        "jdURL": f"/job-listings-quantity-surveyor-acme-navi-mumbai-3-6-years-0112260{n:05d}",
        "tagsAndSkills": "Quantity Surveying, BOQ,Estimation",
        "placeholders": [
            {"type": "experience", "label": "3-6 Yrs"},
            {"type": "salary", "label": "6-9 Lacs P.A."},
            {"type": "location", "label": "Navi Mumbai, Pune"},
        ],
        "createdDate": 1764892800000,
        **extra,
    }


@respx.mock
async def test_search_pages(ctx):
    route = respx.get(SEARCH).mock(
        side_effect=[
            respx.MockResponse(
                200, json={"noOfJobs": 25, "jobDetails": [job(n) for n in range(20)]}
            ),
            respx.MockResponse(
                200, json={"noOfJobs": 25, "jobDetails": [job(n) for n in range(20, 25)]}
            ),
        ]
    )
    source = Naukri()
    first = await source.page(UNIT, None, ctx)
    assert first.next_cursor == "2"
    second = await source.page(UNIT, first.next_cursor, ctx)
    assert second.next_cursor is None

    request = route.calls[0].request
    assert request.headers["appid"] == "109"
    assert request.url.params["seoKey"] == "quantity-surveyor-jobs-in-navi-mumbai"
    assert request.url.params["urlType"] == "search_by_key_loc"

    listing = first.listings[0]
    assert listing.url.startswith("https://www.naukri.com/job-listings-")
    assert listing.locations == ("Navi Mumbai", "Pune")
    assert listing.experience == (3, 6)
    assert (listing.salary.min, listing.salary.max, listing.salary.period) == (
        600000,
        900000,
        "year",
    )
    assert listing.skills == ("Quantity Surveying", "BOQ", "Estimation")
    assert listing.posted_at == dt.date(2025, 12, 5)
    assert listing.country == "IN"


@respx.mock
async def test_header_overrides(ctx):
    route = respx.get(SEARCH).respond(200, json={"noOfJobs": 0, "jobDetails": []})
    ctx.settings = {"headers": {"appid": "121"}}
    page = await Naukri().page(UNIT, None, ctx)
    assert route.calls[0].request.headers["appid"] == "121"
    assert (page.listings, page.next_cursor) == ((), None)


@respx.mock
@pytest.mark.parametrize(
    "response",
    [
        respx.MockResponse(406, json={"message": "recaptcha required", "statusCode": 406}),
        respx.MockResponse(200, json={"message": "Recaptcha required"}),
    ],
)
async def test_recaptcha_is_a_block(ctx, response):
    respx.get(SEARCH).mock(return_value=response)
    with pytest.raises(Blocked, match="recaptcha"):
        await Naukri().page(UNIT, None, ctx)


@respx.mock
async def test_detail(ctx):
    respx.get(SEARCH).respond(200, json={"noOfJobs": 1, "jobDetails": [job(1)]})
    respx.get(DETAIL.format(id="011226000001")).respond(
        200,
        json={
            "jobDetails": {
                "description": "<p>Prepare <b>BOQ</b>.</p>",
                "employmentType": "Full Time, Permanent",
            }
        },
    )
    source = Naukri()
    card = (await source.page(UNIT, None, ctx)).listings[0]
    full = await source.detail(card, ctx)
    assert (full.description, full.employment_type) == ("Prepare BOQ.", "full_time")
