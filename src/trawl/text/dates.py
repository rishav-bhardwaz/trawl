"""Posted-date text to a date.

Boards print relative ages ("3 days ago", "Just posted", "30+ days ago"),
ATS APIs print ISO timestamps or epoch milliseconds. Relative ages are
resolved against an explicit `today` so parsing is deterministic in tests and
consistent within one run.
"""

from __future__ import annotations

import datetime as dt
import re

_RELATIVE = re.compile(r"(\d+)\s*\+?\s*(minute|min|hour|hr|day|week|wk|month|mo|year|yr)s?\s*ago")
_UNIT_DAYS = {
    "minute": 0,
    "min": 0,
    "hour": 0,
    "hr": 0,
    "day": 1,
    "week": 7,
    "wk": 7,
    "month": 30,
    "mo": 30,
    "year": 365,
    "yr": 365,
}
_NOW = re.compile(r"just\s*(now|posted)|today|few\s*hours?\s*ago|\bnew\b|active\s*today")
_YESTERDAY = re.compile(r"yesterday")
_EPOCH_MS = 10**11


def parse_posted(value: object, today: dt.date) -> dt.date | None:
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, int | float):
        seconds = value / 1000 if value > _EPOCH_MS else value
        try:
            return dt.datetime.fromtimestamp(seconds, tz=dt.UTC).date()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    try:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    lowered = text.lower()
    if match := _RELATIVE.search(lowered):
        return today - dt.timedelta(days=int(match[1]) * _UNIT_DAYS[match[2]])
    if _YESTERDAY.search(lowered):
        return today - dt.timedelta(days=1)
    if _NOW.search(lowered):
        return today
    for fmt in ("%d %b %Y", "%b %d, %Y", "%d/%m/%Y", "%B %d, %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None
