import datetime as dt

import pytest

from trawl.config import Config
from trawl.errors import ConfigError, UnknownSource
from trawl.pipeline.planner import new_run_id, plan
from trawl.sources.registry import SourceRegistry

YAML = """
landing: file:///tmp/landing
defaults: {posted_within_days: 3}
limits: {max_listings: 50}
rate_limits:
  hosts: {linkedin.com: {rate: 0.5, burst: 1}}
sources:
  naukri: {headers: {appid: "121"}}
searches:
  - sources: [linkedin, naukri]
    terms: ["site  engineer", "  "]
    locations: [Pune, null]
  - sources: [linkedin]
    terms: [site engineer]
    locations: [Pune]
boards:
  - url: https://boards.greenhouse.io/acmeinfra
    employer: Acme Infra
  - url: https://acme.example/careers
"""


@pytest.fixture(scope="module")
def registry():
    return SourceRegistry.discover()


def test_load_and_plan(tmp_path, registry):
    path = tmp_path / "trawl.yaml"
    path.write_text(YAML)
    config = Config.load(path)
    assert config.limits.max_listings == 50
    assert config.source_settings()["naukri"] == {"headers": {"appid": "121"}}
    assert config.source_settings()["*"] == {"posted_within_days": 3}

    units = plan(config, registry, "run-1")
    labels = [u.label for u in units]
    assert labels == [
        "careers: https://acme.example/careers",
        "greenhouse: https://boards.greenhouse.io/acmeinfra",
        "linkedin: site engineer @ Pune",
        "linkedin: site engineer",
        "naukri: site engineer @ Pune",
        "naukri: site engineer",
    ]
    assert plan(config, registry, "run-1") == units


def test_landing_env_override(monkeypatch):
    monkeypatch.setenv("TRAWL_LANDING_URI", "s3://bucket")
    assert Config.parse({"landing": "file:///x"}).landing_uri == "s3://bucket"
    monkeypatch.delenv("TRAWL_LANDING_URI")
    with pytest.raises(ConfigError, match="no landing zone"):
        _ = Config.parse({}).landing_uri


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"searches": [{"sources": ["linkedin"], "terms": [" "]}]}, ConfigError),
        ({"boards": [{"url": "ftp://x"}]}, ConfigError),
        ({"unknown_key": 1}, ConfigError),
        ({"limits": {"detail_concurrency": 0}}, ConfigError),
    ],
)
def test_invalid_configs(data, error):
    with pytest.raises(error):
        Config.parse(data)


def test_plan_time_checks(registry):
    with pytest.raises(UnknownSource):
        plan(Config.parse({"searches": [{"sources": ["monster"], "terms": ["x"]}]}), registry, "r")
    with pytest.raises(ConfigError, match="does not support searches"):
        plan(
            Config.parse({"searches": [{"sources": ["greenhouse"], "terms": ["x"]}]}), registry, "r"
        )
    with pytest.raises(ConfigError, match="does not support boards"):
        plan(
            Config.parse({"boards": [{"url": "https://x.example", "source": "linkedin"}]}),
            registry,
            "r",
        )


def test_run_ids_sort_by_time():
    early = new_run_id(dt.datetime(2026, 12, 1, 9, 30, tzinfo=dt.UTC))
    late = new_run_id(dt.datetime(2026, 12, 2, 9, 30, tzinfo=dt.UTC))
    assert early.startswith("20261201T0930Z-")
    assert early < late
