import datetime as dt

import pytest
import respx

from tests.sources.conftest import collect, fixture_json
from trawl.domain.units import WorkUnit
from trawl.sources.lever import Lever, site_of


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://jobs.lever.co/larsenbuild", ("api.lever.co", "larsenbuild")),
        ("https://jobs.eu.lever.co/acme/abc", ("api.eu.lever.co", "acme")),
        ("https://lever.co/acme", None),
    ],
)
def test_site_of(url, expected):
    assert site_of(url) == expected


@respx.mock
async def test_postings(ctx):
    respx.get("https://api.lever.co/v0/postings/larsenbuild").respond(
        200, json=fixture_json("lever_postings.json")
    )
    unit = WorkUnit.board("r", "lever", "https://jobs.lever.co/larsenbuild", "Larsen Build")
    qs, remote = await collect(Lever(), unit, ctx)

    assert qs.locations == ("Hyderabad, Telangana", "Chennai, Tamil Nadu")
    assert qs.work_mode == "onsite"
    assert qs.employment_type == "full_time"
    assert (qs.salary.min, qs.salary.max, qs.salary.currency, qs.salary.period) == (
        900000,
        1400000,
        "INR",
        "year",
    )
    assert (
        qs.description
        == "Prepare BOQs and certify RA bills.\n\nWhat you bring\n- 4-7 years\n- CostX\n\nSite allowance applicable."
    )
    assert qs.posted_at == dt.date(2025, 12, 2)
    assert qs.apply_url.endswith("/apply")

    assert remote.work_mode == "remote"
    assert remote.employment_type == "contract"
    assert remote.description == "Estimate MEP packages."
    assert remote.salary.empty
