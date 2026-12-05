import datetime as dt

import respx

from tests.sources.conftest import collect
from trawl.domain.units import WorkUnit
from trawl.sources.recruitee import Recruitee, company_of


def test_company_of():
    assert company_of("https://acmeinfra.recruitee.com/o/site-engineer") == "acmeinfra"
    assert company_of("https://app.recruitee.com/x") is None
    assert company_of("https://recruitee.com") is None


@respx.mock
async def test_offers(ctx):
    respx.get("https://acmeinfra.recruitee.com/api/offers/").respond(
        200,
        json={
            "offers": [
                {
                    "id": 991,
                    "title": "Site Engineer",
                    "status": "published",
                    "careers_url": "https://acmeinfra.recruitee.com/o/site-engineer",
                    "careers_apply_url": "https://acmeinfra.recruitee.com/o/site-engineer/c/new",
                    "description": "<p>Execute finishing works.</p>",
                    "requirements": "<p>Diploma or B.E.</p>",
                    "locations": [{"city": "Thane", "state": "Maharashtra"}],
                    "country_code": "IN",
                    "hybrid": True,
                    "employment_type_code": "fulltime",
                    "published_at": "2026-11-29 08:00:00 UTC",
                    "salary": {
                        "min": "40000",
                        "max": "55000",
                        "currency": "INR",
                        "period": "month",
                    },
                    "company_name": "Acme Infra",
                },
                {"id": 992, "title": "Draft", "status": "draft", "careers_url": "https://x"},
            ]
        },
    )
    (offer,) = await collect(
        Recruitee(), WorkUnit.board("r", "recruitee", "https://acmeinfra.recruitee.com"), ctx
    )
    assert offer.company == "Acme Infra"
    assert offer.locations == ("Thane, Maharashtra",)
    assert (offer.work_mode, offer.employment_type, offer.country) == ("hybrid", "full_time", "IN")
    assert (offer.salary.min, offer.salary.max, offer.salary.period) == (40000, 55000, "month")
    assert offer.description == "Execute finishing works.\n\nDiploma or B.E."
    assert offer.posted_at == dt.date(2026, 11, 29)
