"""Time budgets.

A Lambda that is killed by its timeout publishes nothing, so the work loop
stops *before* the hard limit: the deadline is the remaining invocation time
minus a reserve for enrichment, publishing and the outcome record.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Deadline:
    at: float
    clock: Callable[[], float] = field(default=time.monotonic, compare=False)

    @classmethod
    def after(cls, seconds: float, *, clock: Callable[[], float] = time.monotonic) -> Deadline:
        return cls(clock() + seconds, clock)

    @classmethod
    def never(cls) -> Deadline:
        return cls(float("inf"))

    @classmethod
    def from_lambda(cls, remaining_ms: int, reserve_seconds: float = 45.0) -> Deadline:
        return cls.after(max(0.0, remaining_ms / 1000 - reserve_seconds))

    @property
    def remaining(self) -> float:
        return max(0.0, self.at - self.clock())

    @property
    def expired(self) -> bool:
        return self.remaining <= 0

    def share(self, fraction: float) -> Deadline:
        """A tighter deadline that leaves `1 - fraction` of the remaining time for what follows."""
        if self.at == float("inf"):
            return self
        return Deadline(self.clock() + self.remaining * fraction, self.clock)
