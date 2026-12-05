import json

import pytest
import respx

from tests.sources.conftest import collect
from trawl.domain.units import WorkUnit
from trawl.sources.workable import Workable, account_of

LIST = "https://apply.workable.com/api/v3/accounts/acme-infra/jobs"


def job(code, **extra):
    return {
        "shortcode": code,
        "title": f"Role {code}",
        "published": "2026-11-30",
        "type": "full",
        "workplace": "on_site",
        "location": {
            "city": "Pune",
            "region": "Maharashtra",
            "country": "India",
            "countryCode": "IN",
        },
        **extra,
    }


@pytest.mark.parametrize(
    ("url", "account"),
    [
        ("https://apply.workable.com/acme-infra/", "acme-infra"),
        ("https://apply.workable.com/acme-infra/j/ABC123/", "acme-infra"),
        ("https://acme-infra.workable.com", "acme-infra"),
        ("https://apply.workable.com/api/v3/x", None),
        ("https://www.workable.com/pricing", None),
    ],
)
def test_account_of(url, account):
    assert account_of(url) == account


@respx.mock
async def test_token_paging(ctx):
    route = respx.post(LIST).mock(
        side_effect=[
            respx.MockResponse(200, json={"total": 2, "results": [job("A1")], "nextPage": "tok-2"}),
            respx.MockResponse(
                200, json={"total": 2, "results": [job("B2", workplace="hybrid", type="contract")]}
            ),
        ]
    )
    a, b = await collect(
        Workable(), WorkUnit.board("r", "workable", "https://apply.workable.com/acme-infra/"), ctx
    )
    assert "token" not in json.loads(route.calls[0].request.content)
    assert json.loads(route.calls[1].request.content)["token"] == "tok-2"
    assert a.url == "https://apply.workable.com/acme-infra/j/A1/"
    assert a.locations == ("Pune, Maharashtra, India",)
    assert (a.country, a.work_mode, a.employment_type) == ("IN", "onsite", "full_time")
    assert (b.work_mode, b.employment_type) == ("hybrid", "contract")


@respx.mock
async def test_detail(ctx):
    respx.post(LIST).respond(200, json={"results": [job("A1")]})
    respx.get("https://apply.workable.com/api/v2/accounts/acme-infra/jobs/A1").respond(
        200,
        json={
            "description": "<p>Run the site.</p>",
            "requirements": "<ul><li>B.E. Civil</li></ul>",
            "benefits": None,
        },
    )
    source = Workable()
    page = await source.page(
        WorkUnit.board("r", "workable", "https://apply.workable.com/acme-infra/"), None, ctx
    )
    assert (
        await source.detail(page.listings[0], ctx)
    ).description == "Run the site.\n\n- B.E. Civil"
