from trawl.domain.listing import Family, Listing, Salary


def test_job_key_is_derived():
    listing = Listing(
        source="lever",
        family=Family.ATS,
        url="https://jobs.lever.co/a/1",
        title="X",
        external_id="1",
    )
    assert len(listing.job_key) == 64


def test_needs_detail_only_when_detail_is_possible_and_missing():
    card = Listing(source="linkedin", family=Family.BOARD, url="u", title="t", detail_ref="123")
    assert card.needs_detail
    full = card.with_detail(description="Full text")
    assert not full.needs_detail
    assert full.detail_ref is None
    assert not Listing(source="x", family=Family.WEB, url="u", title="t").needs_detail


def test_salary_emptiness():
    assert Salary().empty
    assert not Salary(text="Not disclosed").empty


def test_detail_cannot_change_identity():
    import pytest

    card = Listing(source="x", family=Family.ATS, url="u", title="t", detail_ref="d")
    with pytest.raises(ValueError, match="identity"):
        card.with_detail(external_id="other")
