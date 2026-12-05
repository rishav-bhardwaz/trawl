import pytest

from trawl.domain.listing import Family
from trawl.errors import ConfigError, UnknownSource
from trawl.sources.base import Page, Source
from trawl.sources.registry import SourceRegistry


class Fake(Source):
    family = Family.ATS

    def __init__(self, name, host=None):
        self.name = name
        self.host = host

    def handles(self, url):
        return self.host is not None and self.host in url

    async def page(self, unit, cursor, ctx):
        return Page()


def test_routing_board_urls():
    registry = SourceRegistry(
        [Fake("careers"), Fake("lever", "lever.co"), Fake("ashby", "ashbyhq.com")]
    )
    assert registry.for_board("https://jobs.lever.co/acme").name == "lever"
    assert registry.for_board("https://acme.com/careers").name == "careers"


def test_duplicate_and_unknown_names():
    registry = SourceRegistry([Fake("lever")])
    with pytest.raises(ConfigError, match="two sources"):
        registry.register(Fake("lever"))
    with pytest.raises(UnknownSource, match="known: lever"):
        registry.get("nope")


def test_iteration_is_sorted():
    assert [s.name for s in SourceRegistry([Fake("b"), Fake("a")])] == ["a", "b"]
