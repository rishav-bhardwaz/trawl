import datetime as dt

from strata.contracts.jobs import JobPostingV1

from trawl.domain.listing import Family, Listing, Salary
from trawl.domain.units import WorkUnit
from trawl.pipeline.normalize import Normalizer

NOW = dt.datetime(2026, 12, 5, 10, tzinfo=dt.UTC)
SEARCH = WorkUnit.search("run-1", "naukri", "site engineer", "Pune")


def listing(**overrides):
    base = {
        "source": "naukri",
        "family": Family.BOARD,
        "url": "https://www.naukri.com/job-listings-x-123?src=jobsearchDesk&utm_source=x",
        "title": "  Site Engineer - Hybrid ",
        "external_id": "123",
        "company": "Acme Infra",
        "locations": ("Pune, Maharashtra", "Pune, Maharashtra", " "),
        "description": "Need 3-5 years in RCC. AutoCAD and MS Excel a must.",
        "salary": Salary(min=900000, max=600000, currency="inr", period="year"),
    }
    base.update(overrides)
    return Listing(**base)


def test_record_is_a_valid_contract_row():
    record = Normalizer().posting(listing(), unit=SEARCH, scraped_at=NOW)
    model = JobPostingV1.model_validate(record)
    assert model.url == "https://naukri.com/job-listings-x-123"
    assert model.title == "Site Engineer - Hybrid"
    assert model.locations == ["Pune, Maharashtra"]
    assert (model.country, model.work_mode) == ("IN", "hybrid")
    assert (model.experience_min_years, model.experience_max_years) == (3, 5)
    assert (model.salary_min, model.salary_max, model.salary_currency) == (600000, 900000, "INR")
    assert model.skills == ["AutoCAD", "Excel"]
    assert (model.search_term, model.search_location) == ("site engineer", "Pune")
    assert model.unit_id == SEARCH.unit_id


def test_explicit_values_win_over_inference():
    record = Normalizer().posting(
        listing(experience=(1, 2), skills=("Revit",), work_mode="onsite", country="AE"),
        unit=SEARCH,
        scraped_at=NOW,
    )
    assert (
        record["experience_min_years"],
        record["skills"],
        record["work_mode"],
        record["country"],
    ) == (1, ["Revit"], "onsite", "AE")


def test_board_units_have_no_search_fields_and_careers_get_a_domain():
    unit = WorkUnit.board("run-1", "careers", "https://www.godrejworks.example/careers", "Godrej")
    record = Normalizer().posting(
        listing(
            source="careers",
            family=Family.WEB,
            locations=(),
            description=None,
            salary=Salary(currency="rupees"),
        ),
        unit=unit,
        scraped_at=NOW,
    )
    assert (record["search_term"], record["search_location"]) == (None, None)
    assert record["company_domain"] == "godrejworks.example"
    assert record["salary_currency"] is None
    assert record["country"] is None
    JobPostingV1.model_validate(record)


def test_default_country_and_attribute_cleanup():
    record = Normalizer(default_country="IN").posting(
        listing(locations=("Remote",), attributes={"team": "Projects", "empty": None, "tags": []}),
        unit=SEARCH,
        scraped_at=NOW,
    )
    assert record["country"] == "IN"
    assert record["attributes"] == {"team": "Projects"}
