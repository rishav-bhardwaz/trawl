"""When and how long to wait before retrying a request.

Full-jitter exponential backoff: the wait is uniform in [0, base * 2^attempt],
capped. Synchronised retries from many workers are what turn a hiccup into an
outage; jitter spreads them out. A server's `Retry-After` overrides the
computed wait (but never the cap - a header asking for an hour is a block).
"""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 4
    base: float = 0.5
    cap: float = 20.0

    def should_retry(self, attempt: int, status: int | None) -> bool:
        """`attempt` counts from 1; `status` None means a network error."""
        return attempt < self.attempts and (status is None or status in RETRYABLE_STATUS)

    def delay(
        self, attempt: int, retry_after: float | None = None, rng: random.Random | None = None
    ) -> float:
        if retry_after is not None:
            return min(max(retry_after, 0.0), self.cap)
        ceiling = min(self.cap, self.base * 2 ** (attempt - 1))
        return (rng or random).uniform(0, ceiling)


def parse_retry_after(value: str | None, now: dt.datetime | None = None) -> float | None:
    if not value:
        return None
    value = value.strip()
    try:
        seconds = float(value)
    except ValueError:
        pass
    else:
        return seconds if seconds >= 0 else None
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.UTC)
    return max(0.0, (when - (now or dt.datetime.now(dt.UTC))).total_seconds())
