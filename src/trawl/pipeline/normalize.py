"""Listing -> `jobs.posting@v1` record.

Sources extract what their site states; this step fills what can be inferred
(work mode, employment type, experience, country, skills) and enforces the
contract's shape (lengths, ordering, currency codes). It never invents: a
value that cannot be inferred with confidence stays None.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any
from urllib.parse import urlsplit

from trawl.domain.keys import canonical_url
from trawl.domain.listing import Listing
from trawl.domain.units import UnitKind, WorkUnit
from trawl.text.classify import country as infer_country
from trawl.text.classify import employment_type, work_mode
from trawl.text.experience import parse_experience
from trawl.text.skills import SkillMatcher

MAX_DESCRIPTION = 60_000
MAX_TITLE = 300
MAX_LOCATIONS = 20
_CURRENCY = re.compile(r"^[A-Z]{3}$")


def _ordered(low: float | None, high: float | None) -> tuple[float | None, float | None]:
    if low is not None and high is not None and low > high:
        return high, low
    return low, high


def _domain(url: str | None) -> str | None:
    host = (urlsplit(url).hostname or "") if url else ""
    host = host[4:] if host.startswith("www.") else host
    return host or None


class Normalizer:
    def __init__(
        self, skills: SkillMatcher | None = None, default_country: str | None = None
    ) -> None:
        self.skills = skills or SkillMatcher()
        self.default_country = default_country

    def posting(
        self,
        listing: Listing,
        *,
        unit: WorkUnit,
        scraped_at: dt.datetime,
        default_country: str | None = None,
    ) -> dict[str, Any]:
        description = (listing.description or "").strip()[:MAX_DESCRIPTION] or None
        title = listing.title.strip()[:MAX_TITLE]
        locations = list(dict.fromkeys(loc.strip() for loc in listing.locations if loc.strip()))[
            :MAX_LOCATIONS
        ]

        exp_min, exp_max = listing.experience
        if exp_min is None and exp_max is None:
            exp_min, exp_max = parse_experience(description)
        exp_min, exp_max = _ordered(exp_min, exp_max)

        salary = listing.salary
        sal_min, sal_max = _ordered(salary.min, salary.max)
        currency = salary.currency.upper() if salary.currency else None
        if currency and not _CURRENCY.match(currency):
            currency = None

        country = listing.country or infer_country(
            locations, default=default_country or self.default_country
        )
        if country and len(country) != 2:
            country = None

        search = unit.kind is UnitKind.SEARCH
        return {
            "job_key": listing.job_key,
            "source": listing.source,
            "source_family": listing.family.value,
            "external_id": listing.external_id,
            "url": canonical_url(listing.url),
            "apply_url": listing.apply_url,
            "title": title,
            "company": listing.company,
            "company_domain": listing.company_domain
            or (
                _domain(unit.param("url"))
                if unit.kind is UnitKind.BOARD and listing.source == "careers"
                else None
            ),
            "locations": locations,
            "country": country.upper() if country else None,
            "work_mode": listing.work_mode or work_mode(*locations, title),
            "employment_type": listing.employment_type or employment_type(title),
            "experience_min_years": exp_min,
            "experience_max_years": exp_max,
            "salary_min": sal_min,
            "salary_max": sal_max,
            "salary_currency": currency,
            "salary_period": salary.period,
            "salary_text": salary.text,
            "description": description,
            "skills": list(listing.skills) or list(self.skills(title, description)),
            "posted_at": listing.posted_at,
            "scraped_at": scraped_at,
            "run_id": unit.run_id,
            "unit_id": unit.unit_id,
            "search_term": unit.param("term") if search else None,
            "search_location": unit.param("location") if search else None,
            "attributes": {
                k: v for k, v in listing.attributes.items() if v not in (None, "", [], {})
            },
        }
