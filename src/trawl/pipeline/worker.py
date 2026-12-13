"""The worker: everything one process needs to run units end to end.

Built once per Lambda container (or CLI run) and reused across invocations:
the HTTP connection pool, rate-limit state, sticky browser hosts and the
known-key index all survive between messages on a warm container. The index
is reloaded when it is older than `index_ttl` so a long-lived container sees
what the warehouse loaded since.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from strata.sdk import LandingSink, Producer, Publisher, Sink
from strata.storage import open_storage
from strata.storage.base import Storage

from trawl import __version__
from trawl.config import Config
from trawl.domain.outcome import UnitStatus
from trawl.domain.units import WorkUnit
from trawl.fetch import (
    BlockDetector,
    Browser,
    Fetcher,
    HostPolicy,
    PageLoader,
    RateLimiter,
    RetryPolicy,
)
from trawl.pipeline.deadline import Deadline
from trawl.pipeline.executor import Executor, Limits, UnitResult
from trawl.pipeline.known import KnownKeys
from trawl.pipeline.normalize import Normalizer
from trawl.pipeline.publish import Published, ResultPublisher
from trawl.sources.registry import SourceRegistry, default_registry
from trawl.text.skills import DEFAULT_VOCABULARY, SkillMatcher

log = logging.getLogger("trawl.worker")


@dataclass
class UnitRun:
    unit: WorkUnit
    result: UnitResult | None = None
    published: Published | None = None
    error: str | None = None

    @property
    def delivered(self) -> bool:
        """The unit's outcome reached the landing zone; its message can be deleted."""
        return self.published is not None

    @property
    def status(self) -> str:
        if self.result is None or not self.delivered:
            return "UNDELIVERED"
        return self.result.report.status.value


class Worker:
    def __init__(
        self,
        config: Config,
        *,
        storage: Storage | None = None,
        sink: Sink | None = None,
        registry: SourceRegistry | None = None,
        fetcher: Fetcher | None = None,
        browser: Browser | None = None,
        index_ttl: float = 900.0,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    ) -> None:
        self.config = config
        self.storage = storage if storage is not None else open_storage(config.landing_uri)
        self.registry = registry or default_registry()
        rates = config.rate_limits
        self.fetcher = fetcher or Fetcher(
            limiter=RateLimiter(
                HostPolicy(rates.default.rate, rates.default.burst),
                {host: HostPolicy(r.rate, r.burst) for host, r in rates.hosts.items()},
            ),
            retry=RetryPolicy(),
            detector=BlockDetector(),
        )
        self.pages = PageLoader(self.fetcher, browser)
        self.publisher = ResultPublisher(
            Publisher(sink or LandingSink(self.storage), Producer("trawl", __version__)),
            Normalizer(SkillMatcher({**DEFAULT_VOCABULARY, **config.skills})),
            self.registry,
        )
        self.index_ttl = index_ttl
        self._known: KnownKeys | None = None
        self._known_at = 0.0
        self._now = now

    @property
    def known(self) -> KnownKeys:
        if self._known is None or time.monotonic() - self._known_at > self.index_ttl:
            previous = self._known.session if self._known is not None else set()
            self._known = KnownKeys.load(self.storage)
            self._known.add(previous)
            self._known_at = time.monotonic()
            log.info("loaded key index: %d known keys", len(self._known.index))
        return self._known

    def executor(self) -> Executor:
        limits = self.config.limits
        return Executor(
            self.registry,
            self.fetcher,
            self.pages,
            self.known,
            limits=Limits(
                max_pages=limits.max_pages,
                max_listings=limits.max_listings,
                max_details=limits.max_details,
                detail_concurrency=limits.detail_concurrency,
            ),
            settings=self.config.source_settings(),
            today=lambda: self._now().date(),
            now=self._now,
        )

    async def run_unit(
        self, unit: WorkUnit, deadline: Deadline, executor: Executor | None = None
    ) -> UnitRun:
        run = UnitRun(unit)
        try:
            run.result = await (executor or self.executor()).run(unit, deadline)
            run.published = await asyncio.to_thread(
                self.publisher.publish, run.result, at=self._now()
            )
            self.known.add(run.published.published_keys)
        except Exception as exc:  # anything here means the outcome did not land
            run.error = f"{type(exc).__name__}: {exc}"
            log.exception("unit %s (%s) was not delivered", unit.unit_id, unit.label)
            return run
        report = run.result.report
        log.info(
            "unit %s %s: %s found=%d new=%d known=%d details=%d requests=%d%s",
            unit.unit_id,
            unit.label,
            report.status.value,
            report.found,
            report.new,
            report.known,
            report.details_fetched,
            report.requests,
            f" blocked={report.blocked_reason}"
            if report.status in (UnitStatus.BLOCKED, UnitStatus.PARTIAL) and report.blocked_reason
            else "",
        )
        return run

    async def run_units(
        self,
        units: Sequence[WorkUnit],
        deadline: Deadline | None = None,
        on_done: Callable[[UnitRun], None] | None = None,
    ) -> list[UnitRun]:
        deadline = deadline or Deadline.never()
        executor = self.executor()
        semaphore = asyncio.Semaphore(self.config.limits.unit_concurrency)

        async def guarded(unit: WorkUnit) -> UnitRun:
            async with semaphore:
                run = await self.run_unit(unit, deadline, executor)
            if on_done is not None:
                on_done(run)
            return run

        return list(await asyncio.gather(*(guarded(u) for u in units)))

    async def aclose(self) -> None:
        await self.fetcher.aclose()
        if self.pages.browser is not None:
            await self.pages.browser.aclose()
