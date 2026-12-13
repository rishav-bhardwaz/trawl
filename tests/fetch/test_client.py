import httpx
import pytest
import respx

from trawl.errors import Blocked, PermanentFetchError, SourceBroken, TransientFetchError
from trawl.fetch.client import Fetcher
from trawl.fetch.meter import metered
from trawl.fetch.ratelimit import HostPolicy, RateLimiter
from trawl.fetch.retry import RetryPolicy

URL = "https://jobs.example.com/api"


@pytest.fixture
async def fetcher():
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)

    f = Fetcher(
        limiter=RateLimiter(HostPolicy(rate=1000, burst=1000)),
        retry=RetryPolicy(attempts=3, base=0.1, cap=1),
        sleep=sleep,
    )
    f.sleeps = sleeps
    yield f
    await f.aclose()


@respx.mock
async def test_json_success_and_metering(fetcher):
    respx.get(URL).respond(200, json={"jobs": [1, 2]})
    with metered() as meter:
        assert await fetcher.get_json(URL) == {"jobs": [1, 2]}
    assert meter.requests == 1
    assert meter.retries == 0


@respx.mock
async def test_server_errors_are_retried(fetcher):
    respx.get(URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(502), httpx.Response(200, text="ok")]
    )
    with metered() as meter:
        assert (await fetcher.get(URL)).text == "ok"
    assert meter.requests == 3
    assert meter.retries == 2


@respx.mock
async def test_server_errors_exhaust_into_transient(fetcher):
    respx.get(URL).respond(500)
    with pytest.raises(TransientFetchError, match="after 3 attempts"):
        await fetcher.get(URL)


@respx.mock
async def test_network_errors_are_retried(fetcher):
    respx.get(URL).mock(side_effect=[httpx.ConnectError("refused"), httpx.Response(200, text="ok")])
    assert (await fetcher.get(URL)).text == "ok"


@respx.mock
async def test_429_honours_retry_after_then_blocks(fetcher):
    respx.get(URL).respond(429, headers={"Retry-After": "0.7"})
    with metered() as meter, pytest.raises(Blocked, match="429"):
        await fetcher.get(URL)
    assert meter.http_429 == 3
    assert fetcher.sleeps == [0.7, 0.7]


@respx.mock
async def test_403_is_a_block_and_is_not_retried(fetcher):
    route = respx.get(URL).respond(403)
    with pytest.raises(Blocked) as info:
        await fetcher.get(URL)
    assert route.call_count == 1
    assert info.value.status == 403


@respx.mock
async def test_challenge_page_with_200_is_a_block(fetcher):
    respx.get(URL).respond(200, text="<title>Just a moment...</title>")
    with pytest.raises(Blocked, match="cloudflare"):
        await fetcher.get(URL)


@respx.mock
async def test_404_is_permanent(fetcher):
    respx.get(URL).respond(404)
    with pytest.raises(PermanentFetchError) as info:
        await fetcher.get(URL)
    assert info.value.status == 404


@respx.mock
async def test_invalid_json_is_a_broken_source(fetcher):
    respx.get(URL).respond(200, text="<html>maintenance</html>")
    with pytest.raises(SourceBroken, match="expected JSON"):
        await fetcher.get_json(URL)


@respx.mock
async def test_identity_is_sticky_per_host(fetcher):
    route = respx.get(URL).respond(200, text="ok")
    await fetcher.get(URL)
    await fetcher.get(URL)
    agents = {call.request.headers["User-Agent"] for call in route.calls}
    assert len(agents) == 1
    assert route.calls[0].request.headers["Accept-Language"].startswith("en-IN")


@respx.mock
async def test_post_json(fetcher):
    route = respx.post(URL).respond(200, json={"ok": True})
    assert await fetcher.post_json(URL, {"q": "x"}) == {"ok": True}
    assert (
        route.calls[0].request.content == b'{"q":"x"}' or b'"q"' in route.calls[0].request.content
    )


@respx.mock
async def test_every_advertised_encoding_is_decodable(fetcher):
    """Lever and Ashby answer with brotli when asked; an undecodable body looked like broken JSON."""
    import brotli

    request = None

    def answer(req):
        nonlocal request
        request = req
        body = brotli.compress(b'{"jobs": ["ok"]}')
        return httpx.Response(
            200,
            content=body,
            headers={"Content-Encoding": "br", "Content-Type": "application/json"},
        )

    respx.get(URL).mock(side_effect=answer)
    assert await fetcher.get_json(URL) == {"jobs": ["ok"]}
    assert "br" in request.headers["Accept-Encoding"]
