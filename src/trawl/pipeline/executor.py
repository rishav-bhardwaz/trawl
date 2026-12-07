"""Run one work unit: page, classify new vs known, enrich new, report.

The executor owns every cross-cutting decision so sources do not have to:

* **incremental stop** - on newest-first sources, a page with nothing new
  ends the unit (CAUGHT_UP): everything older was seen before;
* **detail budget** - only *new* listings are enriched, at bounded
  concurrency, and never past the deadline;
* **blocks** - a block ends paging immediately and is reported, never retried;
* **delegation** - a careers page that embeds an ATS is re-run once on that
  ATS's source;
* **accounting** - every request is metered per unit for the outcome record.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from trawl.domain.listing import Listing
from trawl.domain.outcome import StopReason, UnitReport
from trawl.domain.units import UnitKind, WorkUnit
from trawl.errors import Blocked, FetchError, PermanentFetchError, SourceBroken, TrawlError
from trawl.fetch.browser import PageLoader
from trawl.fetch.client import Fetcher
from trawl.fetch.meter import metered
from trawl.pipeline.deadline import Deadline
from trawl.pipeline.known import KnownKeys
from trawl.sources.base import Source, SourceContext
from trawl.sources.registry import SourceRegistry


@dataclass(frozen=True)
class Limits:
    max_pages: int | None = None
    max_listings: int = 1000
    max_details: int = 200
    detail_concurrency: int = 4
    detail_share: float = 0.85
    """Fraction of the remaining time paging may use before details start."""


@dataclass
class UnitResult:
    unit: WorkUnit
    source: str
    report: UnitReport
    new: list[Listing] = field(default_factory=list)
    known: list[str] = field(default_factory=list)


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Executor:
    def __init__(
        self,
        registry: SourceRegistry,
        fetcher: Fetcher,
        pages: PageLoader,
        known: KnownKeys,
        *,
        limits: Limits | None = None,
        settings: Mapping[str, Mapping[str, Any]] | None = None,
        today: Callable[[], dt.date] = lambda: _utcnow().date(),
        now: Callable[[], dt.datetime] = _utcnow,
    ) -> None:
        self.registry = registry
        self.fetcher = fetcher
        self.pages = pages
        self.known = known
        self.limits = limits or Limits()
        self.settings = settings or {}
        self._today = today
        self._now = now

    def context(self, source: Source) -> SourceContext:
        defaults = self.settings.get("*", {})
        return SourceContext(
            fetcher=self.fetcher,
            pages=self.pages,
            today=self._today(),
            settings={**defaults, **self.settings.get(source.name, {})},
            route=lambda url: self.registry.for_board(url).name,
        )

    def resolve(self, unit: WorkUnit) -> Source:
        source = self.registry.get(unit.source)
        if unit.kind not in source.kinds:
            raise TrawlError(f"source {source.name} does not run {unit.kind.value} units")
        return source

    async def run(self, unit: WorkUnit, deadline: Deadline | None = None) -> UnitResult:
        deadline = deadline or Deadline.never()
        report = UnitReport(started_at=self._now())
        result = UnitResult(unit=unit, source=unit.source, report=report)
        with metered() as meter:
            try:
                source = self.resolve(unit)
                source = await self._paginate(
                    source, unit, result, deadline.share(self.limits.detail_share)
                )
                result.source = source.name
                await self._enrich(source, result, deadline)
            except Blocked as exc:
                report.blocked_reason = exc.reason
                report.stop_reason = StopReason.BLOCKED
            except (FetchError, SourceBroken, TrawlError, ValueError) as exc:
                report.add_error(f"{type(exc).__name__}: {exc}")
                report.stop_reason = StopReason.ERROR
            finally:
                report.requests = meter.requests
                report.http_429 = meter.http_429
        report.resolved_source = result.source
        report.finish(self._now())
        return result

    async def _paginate(
        self, source: Source, unit: WorkUnit, result: UnitResult, deadline: Deadline
    ) -> Source:
        report = result.report
        ctx = self.context(source)
        max_pages = min(source.max_pages, self.limits.max_pages or source.max_pages)
        seen: set[str] = set()
        cursor: str | None = None
        delegated = False
        while True:
            if deadline.expired:
                report.stop_reason = StopReason.DEADLINE
                break
            if report.pages >= max_pages:
                report.stop_reason = StopReason.MAX_PAGES
                break
            try:
                async with asyncio.timeout(deadline.remaining):
                    page = await source.page(unit, cursor, ctx)
            except TimeoutError:
                report.stop_reason = StopReason.DEADLINE
                break
            report.pages += 1

            if page.delegate is not None and not delegated:
                delegated = True
                source = self.registry.get(page.delegate.source)
                unit = WorkUnit.create(
                    unit.run_id,
                    source.name,
                    UnitKind.BOARD,
                    {"url": page.delegate.url, "employer": unit.param("employer")},
                )
                ctx = self.context(source)
                max_pages = report.pages + min(
                    source.max_pages, self.limits.max_pages or source.max_pages
                )
                cursor = None
                continue

            fresh = 0
            for listing in page.listings:
                key = listing.job_key
                if key in seen:
                    continue
                seen.add(key)
                report.found += 1
                if key in self.known:
                    report.known += 1
                    result.known.append(key)
                else:
                    report.new += 1
                    fresh += 1
                    result.new.append(listing)
                if report.found >= self.limits.max_listings:
                    report.stop_reason = StopReason.MAX_LISTINGS
                    return source
            if source.ordered_by_recency and page.listings and fresh == 0:
                report.stop_reason = StopReason.CAUGHT_UP
                break
            cursor = page.next_cursor
            if cursor is None:
                report.stop_reason = StopReason.EXHAUSTED
                break
        return source

    async def _enrich(self, source: Source, result: UnitResult, deadline: Deadline) -> None:
        targets = [i for i, listing in enumerate(result.new) if listing.needs_detail][
            : self.limits.max_details
        ]
        if not targets:
            return
        ctx = self.context(source)
        report = result.report
        semaphore = asyncio.Semaphore(self.limits.detail_concurrency)
        stop = asyncio.Event()

        async def enrich(index: int) -> None:
            async with semaphore:
                if stop.is_set() or deadline.expired:
                    return
                listing = result.new[index]
                try:
                    async with asyncio.timeout(deadline.remaining):
                        result.new[index] = await source.detail(listing, ctx)
                    report.details_fetched += 1
                except TimeoutError:
                    stop.set()
                except Blocked as exc:
                    stop.set()
                    report.blocked_reason = report.blocked_reason or f"detail pages: {exc.reason}"
                except PermanentFetchError:
                    report.details_failed += 1  # removed between listing and detail - normal churn
                except (FetchError, SourceBroken, ValueError) as exc:
                    report.details_failed += 1
                    report.add_error(f"detail {listing.external_id or listing.url}: {exc}")

        await asyncio.gather(*(enrich(i) for i in targets))
