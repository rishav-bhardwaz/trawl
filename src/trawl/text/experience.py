"""Experience requirements to a (min, max) range in years."""

from __future__ import annotations

import re

Range = tuple[float | None, float | None]

_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|\u2013|to)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:yrs?|years?)")
_PLUS = re.compile(
    r"(\d+(?:\.\d+)?)\s*\+\s*(?:yrs?|years?)|(?:minimum|min\.?|at\s*least)\s*(?:of\s*)?(\d+(?:\.\d+)?)\s*(?:yrs?|years?)"
)
_SINGLE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:yrs?|years?)(?:\s*of)?\s*(?:experience|exp)")
_MONTHS = re.compile(r"(\d+)\s*(?:-|to)\s*(\d+)\s*months?")
_FRESHER = re.compile(
    r"\bfreshers?\b|\bno\s*experience\b|\bentry[\s-]?level\b|\bgraduate\s*trainee\b"
)
MAX_YEARS = 50.0


def _years(value: str) -> float | None:
    years = float(value)
    return years if 0 <= years <= MAX_YEARS else None


def parse_experience(text: str | None) -> Range:
    if not text:
        return (None, None)
    lowered = " ".join(text.lower().split())
    if match := _RANGE.search(lowered):
        low, high = _years(match[1]), _years(match[2])
        if low is not None and high is not None and low > high:
            low, high = high, low
        return (low, high)
    if match := _MONTHS.search(lowered):
        return (round(int(match[1]) / 12, 2), round(int(match[2]) / 12, 2))
    if match := _PLUS.search(lowered):
        return (_years(match[1] or match[2]), None)
    if match := _SINGLE.search(lowered):
        years = _years(match[1])
        return (years, years)
    if _FRESHER.search(lowered):
        return (0.0, 1.0)
    return (None, None)
