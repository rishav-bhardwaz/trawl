import datetime as dt

import pytest

from trawl.domain.listing import Family, Listing
from trawl.domain.outcome import StopReason, UnitStatus
from trawl.domain.units import UnitKind, WorkUnit
from trawl.errors import Blocked, PermanentFetchError, SourceBroken
from trawl.fetch import Fetcher, PageLoader
from trawl.pipeline.deadline import Deadline
from trawl.pipeline.executor import Executor, Limits
from trawl.pipeline.known import KnownKeys
from trawl.sources.base import Delegate, Page, Source
from trawl.sources.registry import SourceRegistry


def card(source, n, detail=True):
    return Listing(
        source=source,
        family=Family.BOARD,
        url=f"https://x/{n}",
        title=f"Job {n}",
        external_id=str(n),
        detail_ref=str(n) if detail else None,
    )


class Scripted(Source):
    """Pages are lists of listing numbers; detail behaviour is scripted per number."""

    family = Family.BOARD
    kinds = frozenset({UnitKind.SEARCH, UnitKind.BOARD})

    def __init__(
        self, name, pages, *, recency=False, detail_errors=None, delegate=None, fail_on=None
    ):
        self.name = name
        self.pages = pages
        self.ordered_by_recency = recency
        self.detail_errors = detail_errors or {}
        self.delegate = delegate
        self.fail_on = fail_on or {}
        self.requested = []
        self.detailed = []

    async def page(self, unit, cursor, ctx):
        index = int(cursor or 0)
        self.requested.append(index)
        if index in self.fail_on:
            raise self.fail_on[index]
        if self.delegate and index == 0:
            return Page(delegate=self.delegate)
        listings = tuple(card(self.name, n) for n in self.pages[index])
        return Page(
            listings=listings, next_cursor=str(index + 1) if index + 1 < len(self.pages) else None
        )

    async def detail(self, listing, ctx):
        self.detailed.append(listing.external_id)
        error = self.detail_errors.get(listing.external_id)
        if error:
            raise error
        return listing.with_detail(description=f"About {listing.title}")


def known_keys(source, *numbers):
    known = KnownKeys()
    known.add(card(source, n).job_key for n in numbers)
    return known


@pytest.fixture
async def fetcher():
    f = Fetcher()
    yield f
    await f.aclose()


def executor(fetcher, sources, known=None, **limits):
    return Executor(
        SourceRegistry(sources),
        fetcher,
        PageLoader(fetcher),
        known or KnownKeys(),
        limits=Limits(**limits),
        today=lambda: dt.date(2026, 12, 5),
    )


UNIT = WorkUnit.search("run-1", "board", "engineer")


async def test_exhausts_pages_and_enriches_new_listings(fetcher):
    source = Scripted("board", [[1, 2], [3]])
    result = await executor(fetcher, [source]).run(UNIT)
    assert result.report.stop_reason is StopReason.EXHAUSTED
    assert (result.report.pages, result.report.found, result.report.new) == (2, 3, 3)
    assert [x.description for x in result.new] == ["About Job 1", "About Job 2", "About Job 3"]
    assert result.report.details_fetched == 3
    assert result.report.status is UnitStatus.SUCCESS


async def test_known_listings_become_sightings_and_are_never_detailed(fetcher):
    source = Scripted("board", [[1, 2, 3]])
    result = await executor(fetcher, [source], known_keys("board", 2)).run(UNIT)
    assert [x.external_id for x in result.new] == ["1", "3"]
    assert result.known == [card("board", 2).job_key]
    assert source.detailed == ["1", "3"]


async def test_newest_first_sources_stop_when_caught_up(fetcher):
    source = Scripted("board", [[1, 2], [3, 4], [5, 6]], recency=True)
    result = await executor(fetcher, [source], known_keys("board", 3, 4, 5, 6)).run(UNIT)
    assert result.report.stop_reason is StopReason.CAUGHT_UP
    assert source.requested == [0, 1]


async def test_duplicates_across_pages_are_counted_once(fetcher):
    result = await executor(fetcher, [Scripted("board", [[1, 2], [2, 3]])]).run(UNIT)
    assert (result.report.found, result.report.new) == (3, 3)


async def test_limits(fetcher):
    result = await executor(fetcher, [Scripted("board", [[1], [2], [3]])], max_pages=2).run(UNIT)
    assert result.report.stop_reason is StopReason.MAX_PAGES
    result = await executor(
        fetcher, [Scripted("board", [[1, 2, 3, 4]])], max_listings=2, max_details=1
    ).run(UNIT)
    assert result.report.stop_reason is StopReason.MAX_LISTINGS
    assert result.report.details_fetched == 1
    assert result.new[1].needs_detail


async def test_block_mid_paging_keeps_what_was_found(fetcher):
    source = Scripted("board", [[1, 2], [3]], fail_on={1: Blocked("https://x", "HTTP 403", 403)})
    result = await executor(fetcher, [source]).run(UNIT)
    assert result.report.status is UnitStatus.PARTIAL
    assert result.report.blocked_reason == "HTTP 403"
    assert len(result.new) == 2


async def test_block_on_first_page_is_blocked_not_empty(fetcher):
    source = Scripted("board", [[1]], fail_on={0: Blocked("https://x", "cloudflare challenge")})
    result = await executor(fetcher, [source]).run(UNIT)
    assert result.report.status is UnitStatus.BLOCKED


async def test_broken_source_fails(fetcher):
    source = Scripted("board", [[1]], fail_on={0: SourceBroken("no jobs list")})
    result = await executor(fetcher, [source]).run(UNIT)
    assert result.report.status is UnitStatus.FAILED
    assert "no jobs list" in result.report.error_text


async def test_detail_failures(fetcher):
    source = Scripted(
        "board",
        [[1, 2, 3, 4]],
        detail_errors={
            "1": PermanentFetchError("https://x/1", 404),
            "2": SourceBroken("odd page"),
            "3": Blocked("https://x/3", "HTTP 429"),
        },
    )
    result = await executor(fetcher, [source], detail_concurrency=1).run(UNIT)
    report = result.report
    assert report.details_failed == 2
    assert report.blocked_reason == "detail pages: HTTP 429"
    assert source.detailed == ["1", "2", "3"]  # the block stops further detail calls
    assert report.status is UnitStatus.PARTIAL
    assert len(result.new) == 4  # listings are published even without details


async def test_expired_deadline_publishes_nothing_but_reports(fetcher):
    result = await executor(fetcher, [Scripted("board", [[1]])]).run(UNIT, Deadline(0))
    assert result.report.stop_reason is StopReason.DEADLINE
    assert result.report.status is UnitStatus.EMPTY


async def test_delegation_to_an_embedded_ats(fetcher):
    careers = Scripted("careers", [[]], delegate=Delegate("ats", "https://ats.example/acme"))
    ats = Scripted("ats", [[7, 8]])
    unit = WorkUnit.board("run-1", "careers", "https://acme.example/careers", "Acme")
    result = await executor(fetcher, [careers, ats]).run(unit)
    assert result.source == "ats"
    assert result.report.resolved_source == "ats"
    assert [x.source for x in result.new] == ["ats", "ats"]
    assert result.report.pages == 2


async def test_unknown_source_and_wrong_kind_fail_cleanly(fetcher):
    board_only = Scripted("board", [[1]])
    board_only.kinds = frozenset({UnitKind.BOARD})
    result = await executor(fetcher, [board_only]).run(UNIT)
    assert result.report.status is UnitStatus.FAILED
    result = await executor(fetcher, [board_only]).run(WorkUnit.search("r", "nope", "x"))
    assert "unknown source" in result.report.error_text
