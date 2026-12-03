"""Free-text classification of work mode, employment type and country.

Every function returns None when it is not reasonably sure: an unknown work
mode is better than a wrong one, because marts filter on it.
"""

from __future__ import annotations

import re

from trawl.domain.listing import EmploymentType, WorkMode

_WORK_MODES: tuple[tuple[re.Pattern[str], WorkMode], ...] = (
    (re.compile(r"\bhybrid\b"), "hybrid"),
    (re.compile(r"\bremote\b|work\s*from\s*home|\bwfh\b|\btelecommute|anywhere"), "remote"),
    (re.compile(r"on[\s-]?site|in[\s-]?office|work\s*from\s*office|\bwfo\b"), "onsite"),
)
_EMPLOYMENT: tuple[tuple[re.Pattern[str], EmploymentType], ...] = (
    (re.compile(r"\bintern(ship)?\b|\btrainee\b|\bapprentice"), "internship"),
    (
        re.compile(
            r"\bcontract(or|ual)?\b|\bfreelance|\bconsultant\s*\(contract|\bc2h\b|contract[\s-]to[\s-]hire"
        ),
        "contract",
    ),
    (re.compile(r"\btemporary\b|\btemp\b|\bseasonal\b|\bfixed[\s-]term\b"), "temporary"),
    (re.compile(r"\bpart[\s_-]?time\b"), "part_time"),
    (re.compile(r"\bfull[\s_-]?time\b|\bpermanent\b|\bregular\b"), "full_time"),
)

_COUNTRY_ALIASES = {
    "india": "IN",
    "united states": "US",
    "usa": "US",
    "united kingdom": "GB",
    "uk": "GB",
    "united arab emirates": "AE",
    "uae": "AE",
    "singapore": "SG",
    "canada": "CA",
    "australia": "AU",
    "germany": "DE",
    "saudi arabia": "SA",
    "qatar": "QA",
    "ireland": "IE",
    "netherlands": "NL",
    "france": "FR",
}
_INDIAN_PLACES = re.compile(
    r"\b(maharashtra|karnataka|tamil nadu|telangana|gujarat|delhi|ncr|haryana|uttar pradesh|kerala|"
    r"west bengal|rajasthan|andhra pradesh|madhya pradesh|odisha|punjab|bihar|goa|"
    r"mumbai|pune|bengaluru|bangalore|hyderabad|chennai|gurugram|gurgaon|noida|kolkata|"
    r"ahmedabad|jaipur|lucknow|kochi|indore|nagpur|navi mumbai|thane|coimbatore)\b"
)


def work_mode(*texts: str | None) -> WorkMode | None:
    joined = " ".join(t for t in texts if t).lower()
    return next((mode for pattern, mode in _WORK_MODES if pattern.search(joined)), None)


def employment_type(*texts: str | None) -> EmploymentType | None:
    joined = " ".join(t for t in texts if t).lower()
    return next((kind for pattern, kind in _EMPLOYMENT if pattern.search(joined)), None)


def country(locations: tuple[str, ...] | list[str], default: str | None = None) -> str | None:
    """ISO-2 country of a listing's locations, when they agree on one."""
    found: set[str] = set()
    for location in locations:
        lowered = location.lower()
        tail = lowered.rsplit(",", 1)[-1].strip()
        if tail in _COUNTRY_ALIASES:
            found.add(_COUNTRY_ALIASES[tail])
        elif len(tail) == 2 and tail.isalpha() and tail.upper() in _COUNTRY_ALIASES.values():
            found.add(tail.upper())
        elif _INDIAN_PLACES.search(lowered):
            found.add("IN")
    if len(found) == 1:
        return found.pop()
    return default if not found else None


def split_locations(text: str | None, separators: str = ";|/") -> tuple[str, ...]:
    """'Pune / Mumbai; Remote' -> ('Pune', 'Mumbai', 'Remote'). Commas are kept: they join city and state."""
    if not text:
        return ()
    parts = re.split(f"[{re.escape(separators)}]", text)
    seen: dict[str, None] = {}
    for part in parts:
        cleaned = " ".join(part.split()).strip(" ,")
        if cleaned:
            seen.setdefault(cleaned, None)
    return tuple(seen)
