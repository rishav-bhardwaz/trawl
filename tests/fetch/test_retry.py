import datetime as dt
import random

import pytest

from trawl.fetch.retry import RetryPolicy, parse_retry_after


def test_retry_decisions():
    policy = RetryPolicy(attempts=3)
    assert policy.should_retry(1, None)
    assert policy.should_retry(2, 503)
    assert not policy.should_retry(3, 503)
    assert not policy.should_retry(1, 404)
    assert not policy.should_retry(1, 403)


def test_full_jitter_is_bounded():
    policy = RetryPolicy(base=1, cap=5)
    rng = random.Random(7)
    delays = [policy.delay(attempt, rng=rng) for attempt in (1, 2, 3, 4, 5, 6)]
    for attempt, delay in enumerate(delays, 1):
        assert 0 <= delay <= min(5, 2 ** (attempt - 1))


def test_retry_after_wins_but_is_capped():
    policy = RetryPolicy(cap=10)
    assert policy.delay(1, retry_after=3) == 3
    assert policy.delay(1, retry_after=3600) == 10


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("7", 7.0),
        ("1.5", 1.5),
        ("-3", None),
        ("Wed, 02 Dec 2026 10:00:30 GMT", 30.0),
        ("soon", None),
        (None, None),
    ],
)
def test_parse_retry_after(header, expected):
    now = dt.datetime(2026, 12, 2, 10, 0, 0, tzinfo=dt.UTC)
    assert parse_retry_after(header, now) == expected
