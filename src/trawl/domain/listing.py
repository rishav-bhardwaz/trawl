"""A listing as trawl sees it while working - before it becomes a contract row."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any, Literal, Self

from trawl.domain.keys import job_key

WorkMode = Literal["remote", "hybrid", "onsite"]
EmploymentType = Literal["full_time", "part_time", "contract", "internship", "temporary"]
SalaryPeriod = Literal["hour", "day", "week", "month", "year"]


class Family(StrEnum):
    BOARD = "board"
    ATS = "ats"
    WEB = "web"


@dataclass(frozen=True)
class Salary:
    min: float | None = None
    max: float | None = None
    currency: str | None = None
    period: SalaryPeriod | None = None
    text: str | None = None

    @property
    def empty(self) -> bool:
        return self.min is None and self.max is None and not self.text


NO_SALARY = Salary()


@dataclass(frozen=True)
class Listing:
    source: str
    family: Family
    url: str
    title: str
    external_id: str | None = None
    apply_url: str | None = None
    company: str | None = None
    company_domain: str | None = None
    locations: tuple[str, ...] = ()
    country: str | None = None
    work_mode: WorkMode | None = None
    employment_type: EmploymentType | None = None
    experience: tuple[float | None, float | None] = (None, None)
    salary: Salary = NO_SALARY
    description: str | None = None
    skills: tuple[str, ...] = ()
    posted_at: dt.date | None = None
    detail_ref: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)

    @property
    def job_key(self) -> str:
        return job_key(self.source, self.external_id, self.url)

    @property
    def needs_detail(self) -> bool:
        """The listing came from a card and its source can fetch the full posting."""
        return self.description is None and self.detail_ref is not None

    def with_detail(self, **changes: Any) -> Self:
        """The same listing, enriched. Identity fields are frozen: the key was decided by the card."""
        frozen = {"source", "external_id", "url"} & changes.keys()
        if frozen:
            raise ValueError(f"detail enrichment may not change identity fields: {sorted(frozen)}")
        return replace(self, detail_ref=None, **changes)
