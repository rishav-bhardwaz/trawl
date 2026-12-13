import pytest

from trawl.fetch.ratelimit import HostPolicy, RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


async def test_burst_then_steady_rate(clock):
    limiter = RateLimiter(HostPolicy(rate=2, burst=2), clock=clock, sleep=clock.sleep)
    waits = [await limiter.acquire("a.com") for _ in range(4)]
    assert waits[:2] == [0, 0]
    assert waits[2] == pytest.approx(0.5)
    assert clock.now == pytest.approx(1.0)


async def test_hosts_are_independent(clock):
    limiter = RateLimiter(HostPolicy(rate=1, burst=1), clock=clock, sleep=clock.sleep)
    await limiter.acquire("a.com")
    assert await limiter.acquire("b.com") == 0


def test_per_host_policy_matches_subdomains():
    slow = HostPolicy(rate=0.5, burst=1)
    limiter = RateLimiter(per_host={"linkedin.com": slow})
    assert limiter.policy("in.linkedin.com") is slow
    assert limiter.policy("notlinkedin.com") is limiter.default


async def test_penalty_slows_and_recovers(clock):
    limiter = RateLimiter(HostPolicy(rate=4, burst=1), clock=clock, sleep=clock.sleep)
    await limiter.acquire("a.com")
    limiter.penalize("a.com", cooldown=10)
    assert await limiter.acquire("a.com") == pytest.approx(0.5)  # rate 2/s
    clock.now += 20
    await limiter.acquire("a.com")
    assert await limiter.acquire("a.com") == pytest.approx(0.25)  # back to 4/s


def test_invalid_policy():
    with pytest.raises(ValueError, match="positive"):
        HostPolicy(rate=0)


async def test_a_burst_of_429s_escalates_once(clock):
    limiter = RateLimiter(HostPolicy(rate=0.4, burst=1), clock=clock, sleep=clock.sleep)
    await limiter.acquire("linkedin.com")
    for _ in range(6):  # retries and concurrent detail fetches, all within a second
        limiter.penalize("linkedin.com")
    assert await limiter.acquire("linkedin.com") == pytest.approx(5.0)  # 0.2/s, not 0.025/s
    clock.now += 10
    limiter.penalize("linkedin.com")  # a later, separate signal does escalate
    assert await limiter.acquire("linkedin.com") == pytest.approx(10.0)
