"""Source discovery through the `trawl.sources` entry-point group.

trawl's own sources are registered in pyproject.toml exactly like a
third-party plugin would be. Board URLs are routed to the first source that
`handles()` them; the generic `careers` source is the fallback.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache
from importlib.metadata import entry_points

from trawl.errors import ConfigError, UnknownSource
from trawl.sources.base import Source

GROUP = "trawl.sources"
FALLBACK = "careers"


class SourceRegistry:
    def __init__(self, sources: list[Source] | None = None) -> None:
        self._sources: dict[str, Source] = {}
        for source in sources or []:
            self.register(source)

    def register(self, source: Source) -> None:
        if source.name in self._sources:
            raise ConfigError(f"two sources are named {source.name!r}")
        self._sources[source.name] = source

    @classmethod
    def discover(cls) -> SourceRegistry:
        registry = cls()
        for entry in sorted(entry_points(group=GROUP), key=lambda e: e.name):
            try:
                loaded = entry.load()
            except Exception as exc:
                raise ConfigError(
                    f"source plugin {entry.name!r} ({entry.value}) failed to load: {exc}"
                ) from exc
            source = loaded() if isinstance(loaded, type) else loaded
            if not isinstance(source, Source):
                raise ConfigError(f"source plugin {entry.name!r} is not a trawl Source")
            if source.name != entry.name:
                raise ConfigError(
                    f"entry point {entry.name!r} provides a source named {source.name!r}"
                )
            registry.register(source)
        return registry

    def get(self, name: str) -> Source:
        try:
            return self._sources[name]
        except KeyError:
            known = ", ".join(sorted(self._sources)) or "none"
            raise UnknownSource(f"unknown source {name!r} (known: {known})") from None

    def for_board(self, url: str) -> Source:
        for source in self:
            if source.name != FALLBACK and source.handles(url):
                return source
        return self.get(FALLBACK)

    def __iter__(self) -> Iterator[Source]:
        return iter(self._sources[name] for name in sorted(self._sources))

    def __len__(self) -> int:
        return len(self._sources)

    def __contains__(self, name: object) -> bool:
        return name in self._sources


@cache
def default_registry() -> SourceRegistry:
    return SourceRegistry.discover()
