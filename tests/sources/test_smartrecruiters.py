import respx

from tests.sources.conftest import collect
from trawl.domain.units import WorkUnit
from trawl.sources.smartrecruiters import SmartRecruiters, company_of

API = "https://api.smartrecruiters.com/v1/companies/TataProjects/postings"


def posting(n, **extra):
    return {
        "id": str(n),
        "name": f"Job {n}",
        "releasedDate": "2026-12-01T10:00:00.000Z",
        "company": {"name": "Tata Projects"},
        "location": {"city": "Noida", "region": "UP", "country": "in", "remote": False},
        "typeOfEmployment": {"label": "Full-time"},
        **extra,
    }


def test_company_of():
    assert company_of("https://careers.smartrecruiters.com/TataProjects") == "TataProjects"
    assert company_of("https://smartrecruiters.com/TataProjects") is None


@respx.mock
async def test_offset_paging(ctx):
    route = respx.get(API).mock(
        side_effect=[
            respx.MockResponse(
                200, json={"totalFound": 101, "content": [posting(n) for n in range(100)]}
            ),
            respx.MockResponse(
                200, json={"totalFound": 101, "content": [posting(100, location={"remote": True})]}
            ),
        ]
    )
    listings = await collect(
        SmartRecruiters(),
        WorkUnit.board("r", "smartrecruiters", "https://jobs.smartrecruiters.com/TataProjects"),
        ctx,
    )
    assert len(listings) == 101
    assert [c.request.url.params["offset"] for c in route.calls] == ["0", "100"]
    first, last = listings[0], listings[-1]
    assert first.locations == ("Noida, UP",)
    assert first.country == "IN"
    assert first.employment_type == "full_time"
    assert first.needs_detail
    assert last.work_mode == "remote"


@respx.mock
async def test_detail_joins_sections(ctx):
    respx.get(API).respond(200, json={"totalFound": 1, "content": [posting(7)]})
    respx.get(f"{API}/7").respond(
        200,
        json={
            "applyUrl": "https://jobs.smartrecruiters.com/TataProjects/7-job/apply",
            "jobAd": {
                "sections": {
                    "companyDescription": {"title": "About us", "text": "<p>EPC major.</p>"},
                    "jobDescription": {"title": "The role", "text": "<p>Lead <b>QA/QC</b>.</p>"},
                    "qualifications": {"title": "Qualifications", "text": ""},
                }
            },
        },
    )
    source = SmartRecruiters()
    page = await source.page(
        WorkUnit.board("r", "smartrecruiters", "https://jobs.smartrecruiters.com/TataProjects"),
        None,
        ctx,
    )
    detailed = await source.detail(page.listings[0], ctx)
    assert detailed.description == "About us\nEPC major.\n\nThe role\nLead QA/QC."
    assert detailed.apply_url.endswith("/apply")
