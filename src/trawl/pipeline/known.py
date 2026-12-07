"""What the warehouse (and this invocation) already knows.

The strata key index lists every `job_key` already in raw. A key found there
is *known*: the pipeline publishes a cheap sighting instead of the full
posting, and never fetches its detail page again. Keys published during this
invocation are added to a session set, so the same job found by two searches
in one run is fetched once.
"""

from __future__ import annotations

from collections.abc import Iterable

from strata.contracts.jobs import JobPostingV1
from strata.sdk import KeyIndex, KeyIndexReader
from strata.storage.base import Storage


class KnownKeys:
    def __init__(self, index: KeyIndex | None = None) -> None:
        self.index = index if index is not None else KeyIndex()
        self.session: set[str] = set()

    @classmethod
    def load(cls, storage: Storage) -> KnownKeys:
        return cls(KeyIndexReader(storage).load(JobPostingV1))

    def __contains__(self, key: object) -> bool:
        return key in self.session or key in self.index

    def add(self, keys: Iterable[str]) -> None:
        self.session.update(keys)

    def __len__(self) -> int:
        return len(self.index) + len(self.session)
