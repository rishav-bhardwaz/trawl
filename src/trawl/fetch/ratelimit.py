"""Per-host token buckets.

Every request to a host takes one token. A bucket holds at most `burst`
tokens and refills at `rate` per second, so a host sees short bursts and then
a steady rate - regardless of how many coroutines are fetching from it.

Hosts can be slowed at runtime (`penalize`) when they start answering 429:
the rate halves, down to a floor, and recovers on its own after `cooldown`.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class HostPolicy:
    rate: float = 2.0
    burst: int = 2

    def __post_init__(self) -> None:
        if self.rate <= 0 or self.burst < 1:
            raise ValueError("rate must be positive and burst at least 1")


@dataclass
class _Bucket:
    policy: HostPolicy
    tokens: float
    updated: float
    slowdown: float = 1.0
    slowed_until: float = 0.0
    escalated_at: float = float("-inf")
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def rate(self, now: float) -> float:
        if now >= self.slowed_until:
            self.slowdown = 1.0
        return self.policy.rate / self.slowdown


class RateLimiter:
    MAX_SLOWDOWN = 16.0
    ESCALATE_EVERY = 5.0
    """429s closer together than this are one signal: retries and concurrent
    detail fetches all hit the wall at once, and must not halve the rate each."""

    def __init__(
        self,
        default: HostPolicy | None = None,
        per_host: dict[str, HostPolicy] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> None:
        self.default = default or HostPolicy()
        self.per_host = dict(per_host or {})
        self._buckets: dict[str, _Bucket] = {}
        self._clock = clock
        self._sleep = sleep

    def policy(self, host: str) -> HostPolicy:
        host = host.lower()
        for pattern, policy in self.per_host.items():
            if host == pattern or host.endswith("." + pattern):
                return policy
        return self.default

    def _bucket(self, host: str) -> _Bucket:
        bucket = self._buckets.get(host)
        if bucket is None:
            policy = self.policy(host)
            bucket = self._buckets[host] = _Bucket(policy, float(policy.burst), self._clock())
        return bucket

    async def acquire(self, host: str) -> float:
        """Wait for a token; returns the seconds spent waiting."""
        bucket = self._bucket(host)
        waited = 0.0
        async with bucket.lock:
            while True:
                now = self._clock()
                rate = bucket.rate(now)
                bucket.tokens = min(
                    bucket.policy.burst, bucket.tokens + (now - bucket.updated) * rate
                )
                bucket.updated = now
                if bucket.tokens >= 1:
                    bucket.tokens -= 1
                    return waited
                delay = (1 - bucket.tokens) / rate
                waited += delay
                await self._sleep(delay)  # type: ignore[misc]

    def penalize(self, host: str, cooldown: float = 60.0) -> None:
        bucket = self._bucket(host)
        now = self._clock()
        if now - bucket.escalated_at >= self.ESCALATE_EVERY:
            bucket.rate(now)  # lets an expired slowdown reset before escalating
            bucket.slowdown = min(self.MAX_SLOWDOWN, bucket.slowdown * 2)
            bucket.escalated_at = now
        bucket.slowed_until = now + cooldown
        bucket.tokens = min(bucket.tokens, 0.0)
        bucket.updated = now  # refill restarts at the 429, not at the last request
