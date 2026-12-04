"""The HTTP client every source uses.

One `Fetcher` per worker. For each request it:

1. waits for the host's rate-limit token,
2. sends it with a per-host sticky browser identity,
3. classifies the answer - ok, retry, permanent failure or block,
4. retries with backoff only what is worth retrying,
5. checks successful bodies for challenge pages.

Blocks are never retried here: retrying into a bot wall deepens the block.
The caller decides whether a browser fallback is appropriate.
"""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from trawl.errors import Blocked, PermanentFetchError, SourceBroken, TransientFetchError
from trawl.fetch import meter as meters
from trawl.fetch.detect import BlockDetector
from trawl.fetch.ratelimit import RateLimiter
from trawl.fetch.retry import RetryPolicy, parse_retry_after

USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.6; rv:132.0) Gecko/20100101 Firefox/132.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
)
BASE_HEADERS = {
    "Accept-Language": "en-IN,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
}
HTML_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
JSON_ACCEPT = "application/json, text/plain, */*"


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    text: str
    headers: Mapping[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise SourceBroken(f"expected JSON from {self.url}: {exc.msg} at {exc.pos}") from exc


class Fetcher:
    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        limiter: RateLimiter | None = None,
        retry: RetryPolicy | None = None,
        detector: BlockDetector | None = None,
        timeout: float = 20.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._owns_client = client is None
        self.client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=10.0),
            follow_redirects=True,
            http2=False,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        )
        self.limiter = limiter or RateLimiter()
        self.retry = retry or RetryPolicy()
        self.detector = detector or BlockDetector()
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._identity: dict[str, str] = {}

    async def __aenter__(self) -> Fetcher:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def user_agent(self, host: str) -> str:
        if host not in self._identity:
            self._identity[host] = self._rng.choice(USER_AGENTS)
        return self._identity[host]

    async def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        accept: str = "html",
    ) -> Response:
        return await self.request("GET", url, params=params, headers=headers, accept=accept)

    async def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        return (
            await self.request("GET", url, params=params, headers=headers, accept="json")
        ).json()

    async def post_json(
        self, url: str, payload: Any, *, headers: Mapping[str, str] | None = None
    ) -> Any:
        response = await self.request(
            "POST", url, json_body=payload, headers=headers, accept="json"
        )
        return response.json()

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
        accept: str = "html",
    ) -> Response:
        host = urlsplit(url).hostname or ""
        merged = {
            **BASE_HEADERS,
            "User-Agent": self.user_agent(host),
            "Accept": JSON_ACCEPT if accept == "json" else HTML_ACCEPT,
            **(headers or {}),
        }
        meter = meters.current()
        attempt = 0
        while True:
            attempt += 1
            await self.limiter.acquire(host)
            meter.requests += 1
            try:
                raw = await self.client.request(
                    method, url, params=params, headers=merged, json=json_body
                )
            except httpx.TransportError as exc:
                if self.retry.should_retry(attempt, None):
                    meter.retries += 1
                    await self._sleep(self.retry.delay(attempt, rng=self._rng))
                    continue
                raise TransientFetchError(url, f"{type(exc).__name__}: {exc}") from exc

            status = raw.status_code
            final_url = str(raw.url)
            if status == 429:
                meter.http_429 += 1
                self.limiter.penalize(host)
                if self.retry.should_retry(attempt, status):
                    meter.retries += 1
                    await self._sleep(
                        self.retry.delay(
                            attempt, parse_retry_after(raw.headers.get("Retry-After")), self._rng
                        )
                    )
                    continue
                raise Blocked(final_url, "rate limited (HTTP 429)", status)

            text = raw.text
            meter.bytes += len(raw.content)
            verdict = self.detector.inspect(
                status=status, url=final_url, body=text, requested_url=str(raw.request.url)
            )
            if verdict.blocked:
                raise Blocked(final_url, verdict.reason or "blocked", status)
            if status >= 500 or status in (408, 425):
                if self.retry.should_retry(attempt, status):
                    meter.retries += 1
                    await self._sleep(
                        self.retry.delay(
                            attempt, parse_retry_after(raw.headers.get("Retry-After")), self._rng
                        )
                    )
                    continue
                raise TransientFetchError(final_url, f"HTTP {status} after {attempt} attempts")
            if status >= 400:
                raise PermanentFetchError(final_url, status)
            return Response(url=final_url, status=status, text=text, headers=dict(raw.headers))
