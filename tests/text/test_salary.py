import pytest

from trawl.text.salary import normalize_period, parse_salary


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("6-9 Lacs P.A.", (600_000, 900_000, "INR", "year")),
        ("₹30K - ₹45K a month", (30_000, 45_000, "INR", "month")),
        ("₹ 6,00,000 - 9,00,000 a year", (600_000, 900_000, "INR", "year")),
        ("12 LPA", (1_200_000, 1_200_000, "INR", "year")),
        ("1.2 Cr - 1.5 Cr", (12_000_000, 15_000_000, "INR", "year")),
        ("$120,000 - $150,000 a year", (120_000, 150_000, "USD", "year")),
        ("Up to ₹50,000 a month", (None, 50_000, "INR", "month")),
        ("From £40k per annum", (40_000, None, "GBP", "year")),
        ("₹500 - ₹800 an hour", (500, 800, "INR", "hour")),
        ("Rs. 25000 - 35000 per month", (25_000, 35_000, "INR", "month")),
        ("9 - 6 Lacs", (600_000, 900_000, "INR", "year")),
    ],
)
def test_parses_ranges(text, expected):
    salary = parse_salary(text)
    assert (salary.min, salary.max, salary.currency, salary.period) == expected
    assert salary.text == text


@pytest.mark.parametrize("text", ["Not disclosed", "Competitive", "Best in industry"])
def test_undisclosed_keeps_text_only(text):
    salary = parse_salary(text)
    assert (salary.min, salary.max) == (None, None)
    assert salary.text == text


def test_empty_is_no_salary():
    assert parse_salary(None).empty
    assert parse_salary("   ").empty


def test_default_currency_applies_only_when_none_is_printed():
    assert parse_salary("50000 per month", default_currency="INR").currency == "INR"
    assert parse_salary("$50000 per month", default_currency="INR").currency == "USD"


@pytest.mark.parametrize(
    ("raw", "period"),
    [
        ("YEAR", "year"),
        ("per_month", "month"),
        ("Hourly", "hour"),
        ("annual", "year"),
        ("fortnight", None),
        (None, None),
    ],
)
def test_normalize_period(raw, period):
    assert normalize_period(raw) == period
