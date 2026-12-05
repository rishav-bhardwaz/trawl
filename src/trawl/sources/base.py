"""The contract between trawl's pipeline and a source plugin.

A source turns a `WorkUnit` into pages of `Listing`s, and optionally enriches
a single listing with its full detail. It knows nothing about incremental
state, deadlines, publishing or the warehouse - the executor owns those. That
split is what keeps a new source to ~100 lines.

Paging protocol: `page(unit, cursor)` is first called with `cursor=None`; it
returns the listings on that page and the cursor for the next one (None when
there is no next page). Cursors are opaque strings: an offset, a page number,
a continuation token.

A source whose results are newest-first sets `ordered_by_recency`; the
executor then stops paging as soon as a page contains nothing new.
"""

from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from trawl.domain.listing import Family, Listing
from trawl.domain.units import UnitKind, WorkUnit
from trawl.fetch.browser import PageLoader
from trawl.fetch.client import Fetcher


@dataclass(frozen=True)
class Delegate:
    """'This board is really hosted on another source' - e.g. a careers page embedding Greenhouse."""

    source: str
    url: str


@dataclass(frozen=True)
class Page:
    listings: tuple[Listing, ...] = ()
    next_cursor: str | None = None
    delegate: Delegate | None = None
    total: int | None = None


@dataclass
class SourceContext:
    fetcher: Fetcher
    pages: PageLoader
    today: dt.date
    settings: Mapping[str, Any] = field(default_factory=dict)
    route: Callable[[str], str | None] = field(default=lambda url: None)
    """Which source handles a board URL, if any - lets a page delegate to an embedded ATS."""

    def setting(self, name: str, default: Any = None) -> Any:
        return self.settings.get(name, default)


class Source(ABC):
    name: ClassVar[str]
    family: ClassVar[Family]
    kinds: ClassVar[frozenset[UnitKind]] = frozenset({UnitKind.BOARD})
    ordered_by_recency: ClassVar[bool] = False
    max_pages: ClassVar[int] = 20
    default_country: ClassVar[str | None] = None

    def handles(self, url: str) -> bool:
        """Whether a board URL belongs to this source (used to route board units)."""
        return False

    @abstractmethod
    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page: ...

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:
        """Fetch the full posting for a listing whose `needs_detail` is true."""
        return listing.with_detail()

    def __repr__(self) -> str:
        return f"<source {self.name} ({self.family.value})>"


def require(unit: WorkUnit, name: str) -> str:
    value = unit.param(name)
    if not value:
        raise ValueError(f"{unit.source} {unit.kind.value} unit needs a '{name}' parameter")
    return value
