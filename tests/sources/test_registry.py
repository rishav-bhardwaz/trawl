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


BOARDS = {
    "https://boards.greenhouse.io/acmeinfra": "greenhouse",
    "https://jobs.lever.co/larsenbuild": "lever",
    "https://jobs.ashbyhq.com/godrejworks": "ashby",
    "https://shapoorji.wd3.myworkdayjobs.com/en-US/Careers": "workday",
    "https://jobs.smartrecruiters.com/TataProjects": "smartrecruiters",
    "https://apply.workable.com/acme-infra/": "workable",
    "https://acmeinfra.recruitee.com/": "recruitee",
    "https://www.example.com/careers": "careers",
}


def test_builtin_sources_are_discovered_through_entry_points():
    registry = SourceRegistry.discover()
    assert {s.name for s in registry} == {
        "ashby",
        "careers",
        "greenhouse",
        "indeed",
        "lever",
        "linkedin",
        "naukri",
        "recruitee",
        "smartrecruiters",
        "workable",
        "workday",
    }
    for url, name in BOARDS.items():
        assert registry.for_board(url).name == name, url
