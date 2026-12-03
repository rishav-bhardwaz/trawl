import datetime as dt

import pytest

from trawl.text.dates import parse_posted

TODAY = dt.date(2026, 12, 5)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("3 days ago", dt.date(2026, 12, 2)),
        ("30+ days ago", dt.date(2026, 11, 5)),
        ("2 weeks ago", dt.date(2026, 11, 21)),
        ("1 month ago", dt.date(2026, 11, 5)),
        ("5 hours ago", TODAY),
        ("Just posted", TODAY),
        ("Today", TODAY),
        ("Yesterday", dt.date(2026, 12, 4)),
        ("2026-11-30", dt.date(2026, 11, 30)),
        ("2026-11-30T18:45:00Z", dt.date(2026, 11, 30)),
        (1764460800000, dt.date(2025, 11, 30)),
        (1764460800, dt.date(2025, 11, 30)),
        ("28 Nov 2026", dt.date(2026, 11, 28)),
        ("Nov 28, 2026", dt.date(2026, 11, 28)),
        (dt.datetime(2026, 11, 1, 9, tzinfo=dt.UTC), dt.date(2026, 11, 1)),
        ("whenever", None),
        (None, None),
        ("", None),
    ],
)
def test_parse_posted(value, expected):
    assert parse_posted(value, TODAY) == expected
