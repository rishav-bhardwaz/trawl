"""Optional headless-browser rendering, and the sticky fallback to it.

Playwright is an optional extra (`trawl[browser]`) and is imported only when
a page is first rendered. In Lambda it needs the browser image; elsewhere
`playwright install chromium`.

`PageLoader` is what sources call for HTML pages: plain HTTP first; if a host
blocks plain HTTP and a browser is available, that host switches to the
browser for the rest of the invocation (sticky), so we do not pay a blocked
request per page to rediscover the same wall.
"""

from __future__ import annotations

from typing import Any, Protocol
from urllib.parse import urlsplit

from trawl.errors import Blocked, ConfigError
from trawl.fetch import meter as meters
from trawl.fetch.client import Fetcher, Response
from trawl.fetch.detect import BlockDetector


class Browser(Protocol):
    async def render(self, url: str, *, wait_for: str | None = None) -> Response: ...

    async def aclose(self) -> None: ...


class PlaywrightBrowser:
    def __init__(self, *, timeout_ms: int = 30_000, detector: BlockDetector | None = None) -> None:
        self.timeout_ms = timeout_ms
        self.detector = detector or BlockDetector()
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None

    async def _ensure(self) -> Any:
        if self._context is None:
            try:
                from playwright.async_api import async_playwright
            except ImportError as exc:
                raise ConfigError(
                    "browser rendering needs the 'browser' extra: pip install 'trawl[browser]'"
                ) from exc
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=True, args=["--no-sandbox", "--disable-dev-shm-usage", "--single-process"]
            )
            self._context = await self._browser.new_context(
                locale="en-IN", viewport={"width": 1366, "height": 900}
            )
        return self._context

    async def render(self, url: str, *, wait_for: str | None = None) -> Response:
        context = await self._ensure()
        page = await context.new_page()
        meters.current().browser_pages += 1
        try:
            answer = await page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
            if wait_for:
                await page.wait_for_selector(wait_for, timeout=self.timeout_ms)
            html = await page.content()
            status = answer.status if answer is not None else 200
            final = page.url
        finally:
            await page.close()
        verdict = self.detector.inspect(status=status, url=final, body=html, requested_url=url)
        if verdict.blocked:
            raise Blocked(final, f"{verdict.reason} (browser)", status)
        return Response(url=final, status=status, text=html)

    async def aclose(self) -> None:
        if self._browser is not None:
            await self._browser.close()
        if self._playwright is not None:
            await self._playwright.stop()
        self._context = self._browser = self._playwright = None


class PageLoader:
    def __init__(self, fetcher: Fetcher, browser: Browser | None = None) -> None:
        self.fetcher = fetcher
        self.browser = browser
        self._browser_hosts: set[str] = set()

    def uses_browser(self, url: str) -> bool:
        return (urlsplit(url).hostname or "") in self._browser_hosts

    async def page(
        self, url: str, *, wait_for: str | None = None, prefer_browser: bool = False
    ) -> Response:
        host = urlsplit(url).hostname or ""
        if self.browser is not None and (prefer_browser or host in self._browser_hosts):
            return await self.browser.render(url, wait_for=wait_for)
        try:
            return await self.fetcher.get(url)
        except Blocked:
            if self.browser is None:
                raise
            self._browser_hosts.add(host)
            return await self.browser.render(url, wait_for=wait_for)
