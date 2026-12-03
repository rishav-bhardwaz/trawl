import pytest

from trawl.text.classify import country, employment_type, split_locations, work_mode


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (("Hybrid - Pune",), "hybrid"),
        (("Remote, India",), "remote"),
        (("Work from home",), "remote"),
        (("On-site",), "onsite"),
        (("Pune, Maharashtra",), None),
        ((None, "fully remote team"), "remote"),
    ],
)
def test_work_mode(texts, expected):
    assert work_mode(*texts) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Full-time", "full_time"),
        ("FULL_TIME", "full_time"),
        ("Part time", "part_time"),
        ("Summer Internship", "internship"),
        ("Contract to hire", "contract"),
        ("Fixed-term (12 months)", "temporary"),
        ("Engineer", None),
    ],
)
def test_employment_type(text, expected):
    assert employment_type(text) == expected


@pytest.mark.parametrize(
    ("locations", "expected"),
    [
        (["Pune, Maharashtra"], "IN"),
        (["Bengaluru, Karnataka, India", "Remote, India"], "IN"),
        (["Dubai, United Arab Emirates"], "AE"),
        (["Austin, TX, US"], "US"),
        (["London, UK", "Pune"], None),
        ([], None),
    ],
)
def test_country(locations, expected):
    assert country(locations) == expected


def test_country_default_applies_only_when_nothing_is_recognised():
    assert country(["Remote"], default="IN") == "IN"
    assert country(["London, UK"], default="IN") == "GB"


def test_split_locations_keeps_city_state_pairs():
    assert split_locations("Pune, Maharashtra / Mumbai;  Remote | Pune, Maharashtra") == (
        "Pune, Maharashtra",
        "Mumbai",
        "Remote",
    )
    assert split_locations(None) == ()
