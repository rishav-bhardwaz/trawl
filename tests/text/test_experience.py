import pytest

from trawl.text.experience import parse_experience


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3-6 Yrs", (3, 6)),
        ("2 to 5 years", (2, 5)),
        ("8 - 3 years", (3, 8)),
        ("5+ years of experience in MEP", (5, None)),
        ("Minimum 4 years", (4, None)),
        ("at least 2 yrs", (2, None)),
        ("7 years experience", (7, 7)),
        ("6-18 months", (0.5, 1.5)),
        ("Freshers welcome", (0, 1)),
        ("Entry-level role", (0, 1)),
        ("Great culture", (None, None)),
        (None, (None, None)),
        ("200 years experience", (None, None)),
    ],
)
def test_parse_experience(text, expected):
    assert parse_experience(text) == expected
