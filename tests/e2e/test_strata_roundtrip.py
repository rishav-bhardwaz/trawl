"""trawl -> landing zone -> strata loader -> DuckDB -> key index -> trawl again.

Sites are mocked; everything after HTTP is the real code of both projects.
Set TRAWL_E2E_WAREHOUSE to keep the DuckDB file for a dbt build afterwards.
"""

import datetime as dt
import os
from pathlib import Path

import pytest
import respx
from strata.contracts.jobs import JobPostingV1
from strata.engine import connect
from strata.loader import Loader
from strata.ops.index import publish_key_index
from strata.ops.reconcile import reconcile
from strata.storage.local import LocalStorage

from tests.sources.conftest import fixture_json, fixture_text
from trawl.config import Config
from trawl.domain.units import WorkUnit
from trawl.pipeline.worker import Worker
from trawl.sources.linkedin import DETAIL, SEARCH

pytest.importorskip("duckdb")

GH = "https://boards-api.greenhouse.io/v1/boards/acmeinfra/jobs"
LEVER = "https://api.lever.co/v0/postings/larsenbuild"


def mock_sites():
    respx.get(GH).respond(200, json=fixture_json("greenhouse_jobs.json"))
    respx.get(LEVER).respond(200, json=fixture_json("lever_postings.json"))
    respx.get(SEARCH).respond(200, text=fixture_text("linkedin_search.html"))
    respx.get(url__startswith=DETAIL.format(id="")).respond(
        200, text=fixture_text("linkedin_detail.html")
    )


def units(run_id):
    return [
        WorkUnit.board(
            run_id, "greenhouse", "https://boards.greenhouse.io/acmeinfra", "Acme Infra"
        ),
        WorkUnit.board(run_id, "lever", "https://jobs.lever.co/larsenbuild", "Larsen Build"),
        WorkUnit.search(run_id, "linkedin", "site engineer", "Pune"),
    ]


async def scrape(landing: Path, run_id: str, day: dt.datetime):
    config = Config.parse(
        {
            "landing": landing.as_uri(),
            "rate_limits": {"default": {"rate": 1000, "burst": 1000}},
            "limits": {"max_pages": 1},
        }
    )
    worker = Worker(config, now=lambda: day)
    try:
        return await worker.run_units(units(run_id))
    finally:
        await worker.aclose()


def cycle(warehouse_url: str, storage: LocalStorage):
    with connect(warehouse_url) as adapter:
        loaded = Loader(adapter).load_storage(storage)
        publish_key_index(adapter, storage, JobPostingV1)
        drift = reconcile(adapter, storage)
        existing = set(
            adapter.iter_column(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'raw'"
            )
        )
        counts = {
            table: adapter.scalar(f"SELECT count(*) FROM raw.{table}") if table in existing else 0
            for table in ("jobs__posting_v1", "jobs__sighting_v1", "ops__unit_outcome_v1")
        }
    return loaded, drift, counts


@respx.mock
async def test_two_runs_through_the_warehouse(tmp_path):
    mock_sites()
    landing = tmp_path / "landing"
    storage = LocalStorage(landing)
    warehouse = os.environ.get("TRAWL_E2E_WAREHOUSE") or str(tmp_path / "warehouse.duckdb")
    url = f"duckdb:///{warehouse}"

    first = await scrape(
        landing, "20261205T0030Z-aaaaaa", dt.datetime(2026, 12, 5, 0, 30, tzinfo=dt.UTC)
    )
    assert [r.status for r in first] == ["SUCCESS", "SUCCESS", "SUCCESS"]
    loaded, drift, counts = cycle(url, storage)
    assert drift.ok, drift
    assert counts == {"jobs__posting_v1": 6, "jobs__sighting_v1": 0, "ops__unit_outcome_v1": 3}

    # Next day: the index says every job is known - no detail fetches, only sightings.
    detail_calls = respx.routes[3].call_count
    second = await scrape(
        landing, "20261206T0030Z-bbbbbb", dt.datetime(2026, 12, 6, 0, 30, tzinfo=dt.UTC)
    )
    assert all(r.result.report.new == 0 for r in second)
    assert respx.routes[3].call_count == detail_calls
    assert [r.result.report.stop_reason.value for r in second] == [
        "exhausted",
        "exhausted",
        "caught_up",
    ]

    loaded, drift, counts = cycle(url, storage)
    assert drift.ok, drift
    assert counts == {"jobs__posting_v1": 6, "jobs__sighting_v1": 6, "ops__unit_outcome_v1": 6}

    # Re-running the whole cycle changes nothing: batches are loaded exactly once.
    loaded, drift, counts = cycle(url, storage)
    assert all(result.status.value != "loaded" for result in loaded.results)
    assert counts == {"jobs__posting_v1": 6, "jobs__sighting_v1": 6, "ops__unit_outcome_v1": 6}
