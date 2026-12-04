"""Per-unit request accounting that works across concurrent units.

The fetcher is shared by every unit a worker runs; the counters are not.
The executor opens a `metered()` scope per unit, and the fetcher increments
whatever meter is current in that task's context.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class Meter:
    requests: int = 0
    http_429: int = 0
    retries: int = 0
    bytes: int = 0
    browser_pages: int = 0


_current: ContextVar[Meter | None] = ContextVar("trawl_meter", default=None)


def current() -> Meter:
    return _current.get() or Meter()


@contextmanager
def metered() -> Iterator[Meter]:
    meter = Meter()
    token = _current.set(meter)
    try:
        yield meter
    finally:
        _current.reset(token)
