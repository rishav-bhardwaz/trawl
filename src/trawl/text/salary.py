"""Salary text to numbers.

Handles the formats Indian and international boards actually print:

    "6-9 Lacs P.A."             -> 600000..900000 INR / year
    "₹30K - ₹45K a month"       -> 30000..45000   INR / month
    "₹ 6,00,000 - 9,00,000"     -> Indian digit grouping
    "12 LPA", "1.2 Cr"          -> lakh / crore multipliers imply INR per year
    "$120,000 - $150,000 a year"
    "Up to ₹50,000 a month"     -> max only
    "Not disclosed"             -> text only, no numbers

A multiplier printed once applies to the whole range ("6-9 Lacs").
"""

from __future__ import annotations

import re
from typing import get_args

from trawl.domain.listing import NO_SALARY, Salary, SalaryPeriod

_CURRENCIES = (
    (re.compile(r"₹|\brs\.?(?=\s|\d)|\binr\b"), "INR"),
    (re.compile(r"\$|\busd\b"), "USD"),
    (re.compile(r"€|\beur\b"), "EUR"),
    (re.compile(r"£|\bgbp\b"), "GBP"),
    (re.compile(r"\baed\b"), "AED"),
    (re.compile(r"\bsgd\b"), "SGD"),
)
_PERIODS: tuple[tuple[re.Pattern[str], SalaryPeriod], ...] = (
    (re.compile(r"per\s*hour|an\s*hour|/\s*h(ou)?r\b|hourly"), "hour"),
    (re.compile(r"per\s*day|a\s*day|/\s*day\b|daily"), "day"),
    (re.compile(r"per\s*week|a\s*week|/\s*w(ee)?k\b|weekly"), "week"),
    (re.compile(r"per\s*month|a\s*month|/\s*mo(nth)?\b|\bp\.?\s?m\.?(?=\s|$)|monthly"), "month"),
    (
        re.compile(
            r"per\s*annum|per\s*year|a\s*year|/\s*y(ea)?r\b|\bp\.?\s?a\.?(?=\s|$)|annual|\blpa\b|\bctc\b"
        ),
        "year",
    ),
)
_MULTIPLIERS = {
    "k": 1e3,
    "l": 1e5,
    "lac": 1e5,
    "lacs": 1e5,
    "lakh": 1e5,
    "lakhs": 1e5,
    "lpa": 1e5,
    "cr": 1e7,
    "crore": 1e7,
    "crores": 1e7,
    "m": 1e6,
    "mn": 1e6,
    "million": 1e6,
}
_INDIAN_UNITS = {"l", "lac", "lacs", "lakh", "lakhs", "lpa", "cr", "crore", "crores"}
_AMOUNT = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\s*"
    r"(k|lakhs?|lacs?|lpa|l|crores?|cr|million|mn|m)?(?![a-z])"
)
_UNDISCLOSED = re.compile(
    r"not\s*disclosed|undisclosed|competitive|negotiable|as\s*per\s*industry|best\s*in\s*industry"
)
_UP_TO = re.compile(r"\bup\s*to\b|\bupto\b|\bmax(imum)?\b")
_FROM = re.compile(r"\bfrom\b|\bmin(imum)?\b|\bstarting\b|\+\s*$")


def parse_salary(text: str | None, default_currency: str | None = None) -> Salary:
    if not text or not text.strip():
        return NO_SALARY
    original = " ".join(text.split())
    lowered = original.lower()

    amounts: list[tuple[float, str | None]] = [
        (float(number.replace(",", "")), unit) for number, unit in _AMOUNT.findall(lowered)
    ]
    if not amounts or (_UNDISCLOSED.search(lowered) and not any(v >= 100 for v, _ in amounts)):
        return Salary(text=original)

    amounts = amounts[:2]
    units = [unit for _, unit in amounts if unit]
    shared = units[-1] if units else None
    values = [
        value * _MULTIPLIERS[unit or shared] if (unit or shared) else value
        for value, unit in amounts
    ]

    currency = next((code for pattern, code in _CURRENCIES if pattern.search(lowered)), None)
    indian = shared in _INDIAN_UNITS
    currency = currency or ("INR" if indian else default_currency)
    period: SalaryPeriod | None = next(
        (p for pattern, p in _PERIODS if pattern.search(lowered)), None
    )
    if period is None and indian:
        period = "year"

    if len(values) == 2:
        low, high = sorted(values)
    elif _UP_TO.search(lowered):
        low, high = None, values[0]
    elif _FROM.search(lowered):
        low, high = values[0], None
    else:
        low = high = values[0]

    return Salary(min=low, max=high, currency=currency, period=period, text=original)


def normalize_period(value: str | None) -> SalaryPeriod | None:
    """ATS enums ("YEAR", "per_month", "Hourly") to a contract period."""
    if not value:
        return None
    squashed = re.sub(r"[^a-z]", "", value.lower())
    aliases = {
        "annual": "year",
        "annually": "year",
        "yearly": "year",
        "monthly": "month",
        "weekly": "week",
        "daily": "day",
        "hourly": "hour",
    }
    for period in get_args(SalaryPeriod):
        if squashed in (period, f"per{period}", f"a{period}"):
            return period  # type: ignore[no-any-return]
    found = aliases.get(squashed)
    return found  # type: ignore[return-value]
