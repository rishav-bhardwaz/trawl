"""How a unit went, and the rule that turns counters into a status.

The rule is explicit because the dangerous case is quiet: zero listings and
no error looks like success. trawl reports it as EMPTY - not SUCCESS - and the
warehouse decides, against history, whether EMPTY was real.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

MAX_ERRORS = 5
MAX_ERROR_LENGTH = 4000


class UnitStatus(StrEnum):
    SUCCESS = "SUCCESS"
    EMPTY = "EMPTY"
    PARTIAL = "PARTIAL"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class StopReason(StrEnum):
    EXHAUSTED = "exhausted"
    CAUGHT_UP = "caught_up"
    MAX_PAGES = "max_pages"
    MAX_LISTINGS = "max_listings"
    DEADLINE = "deadline"
    BLOCKED = "blocked"
    ERROR = "error"


@dataclass
class UnitReport:
    started_at: dt.datetime
    finished_at: dt.datetime | None = None
    pages: int = 0
    found: int = 0
    new: int = 0
    known: int = 0
    details_fetched: int = 0
    details_failed: int = 0
    requests: int = 0
    http_429: int = 0
    blocked_reason: str | None = None
    stop_reason: StopReason | None = None
    resolved_source: str | None = None
    errors: list[str] = field(default_factory=list)

    def add_error(self, message: str) -> None:
        if message not in self.errors and len(self.errors) < MAX_ERRORS:
            self.errors.append(message[:MAX_ERROR_LENGTH])

    @property
    def status(self) -> UnitStatus:
        if self.blocked_reason:
            return UnitStatus.PARTIAL if self.found else UnitStatus.BLOCKED
        if self.errors:
            return UnitStatus.PARTIAL if self.found else UnitStatus.FAILED
        if self.found == 0:
            return UnitStatus.EMPTY
        return UnitStatus.SUCCESS

    @property
    def error_text(self) -> str | None:
        return "; ".join(self.errors)[:MAX_ERROR_LENGTH] if self.errors else None

    def finish(self, at: dt.datetime) -> None:
        self.finished_at = at

    def to_record(
        self,
        *,
        run_id: str,
        unit_id: str,
        source: str,
        kind: str,
        label: str,
        producer: str,
        version: str,
    ) -> dict[str, Any]:
        finished = self.finished_at or self.started_at
        return {
            "run_id": run_id,
            "unit_id": unit_id,
            "producer": producer,
            "producer_version": version,
            "source": source,
            "kind": kind,
            "label": label[:500],
            "status": self.status.value,
            "stop_reason": self.stop_reason.value if self.stop_reason else None,
            "pages_fetched": self.pages,
            "requests_made": self.requests,
            "listings_found": self.found,
            "listings_new": self.new,
            "listings_known": self.known,
            "details_fetched": self.details_fetched,
            "http_429_count": self.http_429,
            "blocked_reason": self.blocked_reason,
            "error": self.error_text,
            "started_at": self.started_at,
            "finished_at": finished,
            "duration_ms": max(0, int((finished - self.started_at).total_seconds() * 1000)),
        }
