import pytest
import respx

from trawl.errors import Blocked
from trawl.fetch.browser import PageLoader
from trawl.fetch.client import Fetcher, Response
from trawl.fetch.ratelimit import HostPolicy, RateLimiter


class FakeBrowser:
    def __init__(self):
        self.rendered = []

    async def render(self, url, *, wait_for=None):
        self.rendered.append(url)
        return Response(url=url, status=200, text="<html>rendered</html>")

    async def aclose(self):
        pass


@pytest.fixture
async def fetcher():
    f = Fetcher(limiter=RateLimiter(HostPolicy(rate=1000, burst=1000)))
    yield f
    await f.aclose()


@respx.mock
async def test_plain_http_when_not_blocked(fetcher):
    respx.get("https://a.com/1").respond(200, text="plain")
    browser = FakeBrowser()
    loader = PageLoader(fetcher, browser)
    assert (await loader.page("https://a.com/1")).text == "plain"
    assert browser.rendered == []


@respx.mock
async def test_block_switches_the_host_to_the_browser_for_good(fetcher):
    route = respx.get(url__startswith="https://a.com/").respond(403)
    browser = FakeBrowser()
    loader = PageLoader(fetcher, browser)
    assert (await loader.page("https://a.com/1")).text == "<html>rendered</html>"
    assert loader.uses_browser("https://a.com/anything")
    await loader.page("https://a.com/2")
    assert route.call_count == 1
    assert browser.rendered == ["https://a.com/1", "https://a.com/2"]


@respx.mock
async def test_block_without_a_browser_propagates(fetcher):
    respx.get("https://a.com/1").respond(403)
    with pytest.raises(Blocked):
        await PageLoader(fetcher).page("https://a.com/1")


async def test_prefer_browser_skips_http(fetcher):
    browser = FakeBrowser()
    await PageLoader(fetcher, browser).page("https://b.com/x", prefer_browser=True)
    assert browser.rendered == ["https://b.com/x"]
