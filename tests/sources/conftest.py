import datetime as dt
import json
from pathlib import Path

import pytest

from trawl.fetch import Fetcher, HostPolicy, PageLoader, RateLimiter, RetryPolicy
from trawl.sources.base import SourceContext

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 5)


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text()


def fixture_json(name: str):
    return json.loads(fixture_text(name))


@pytest.fixture
async def ctx():
    async def no_sleep(_):
        return None

    fetcher = Fetcher(
        limiter=RateLimiter(HostPolicy(rate=10_000, burst=10_000)),
        retry=RetryPolicy(attempts=2, base=0, cap=0),
        sleep=no_sleep,
    )
    yield SourceContext(fetcher=fetcher, pages=PageLoader(fetcher), today=TODAY)
    await fetcher.aclose()


async def collect(source, unit, ctx, max_pages=10):
    """Page through a unit the way the executor would, without incremental stops."""
    listings, cursor = [], None
    for _ in range(max_pages):
        page = await source.page(unit, cursor, ctx)
        listings.extend(page.listings)
        cursor = page.next_cursor
        if cursor is None:
            break
    return listings
