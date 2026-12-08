import datetime as dt

import respx
from strata.contracts.jobs import JobPostingV1
from strata.sdk import KeyIndex, MemorySink
from strata.storage.local import LocalStorage

from tests.sources.conftest import fixture_json
from trawl.config import Config
from trawl.domain.units import WorkUnit
from trawl.pipeline.worker import Worker

NOW = dt.datetime(2026, 12, 5, 8, tzinfo=dt.UTC)
GH = "https://boards-api.greenhouse.io/v1/boards/acmeinfra/jobs"
LEVER = "https://api.lever.co/v0/postings/larsenbuild"


def worker(tmp_path, sink):
    config = Config.parse(
        {"landing": tmp_path.as_uri(), "rate_limits": {"default": {"rate": 1000, "burst": 1000}}}
    )
    return Worker(config, sink=sink, now=lambda: NOW)


@respx.mock
async def test_units_run_concurrently_and_known_keys_carry_over(tmp_path):
    respx.get(GH).respond(200, json=fixture_json("greenhouse_jobs.json"))
    respx.get(LEVER).respond(500)
    sink = MemorySink()
    w = worker(tmp_path, sink)
    gh = WorkUnit.board(
        "run-1", "greenhouse", "https://boards.greenhouse.io/acmeinfra", "Acme Infra"
    )
    lever = WorkUnit.board("run-1", "lever", "https://jobs.lever.co/larsenbuild")
    try:
        runs = await w.run_units([gh, lever])
        assert [r.status for r in runs] == ["SUCCESS", "FAILED"]
        assert all(r.delivered for r in runs)
        assert len(sink.records("jobs.posting@v1")) == 2
        assert len(sink.records("ops.unit_outcome@v1")) == 2

        again = await w.run_unit(
            WorkUnit.board("run-2", "greenhouse", gh.param("url"), "Acme Infra"),
            deadline=__import__("trawl.pipeline.deadline", fromlist=["Deadline"]).Deadline.never(),
        )
        assert (again.result.report.new, again.result.report.known) == (0, 2)
        assert len(sink.records("jobs.sighting@v1")) == 2
    finally:
        await w.aclose()


@respx.mock
async def test_warehouse_index_is_used(tmp_path):
    respx.get(GH).respond(200, json=fixture_json("greenhouse_jobs.json"))
    storage = LocalStorage(tmp_path)
    known = [l["id"] for l in fixture_json("greenhouse_jobs.json")["jobs"]][:1]
    from trawl.domain.keys import job_key

    storage.put(
        KeyIndex.object_key(JobPostingV1),
        KeyIndex.from_keys([job_key("greenhouse", str(known[0]), "")]).dumps(),
    )
    sink = MemorySink()
    w = worker(tmp_path, sink)
    try:
        (run,) = await w.run_units(
            [WorkUnit.board("run-1", "greenhouse", "https://boards.greenhouse.io/acmeinfra")]
        )
        assert (run.result.report.new, run.result.report.known) == (1, 1)
    finally:
        await w.aclose()


async def test_publish_failure_is_undelivered(tmp_path):
    class Broken:
        def write(self, batch):
            raise OSError("disk full")

    w = worker(tmp_path, Broken())
    try:
        (run,) = await w.run_units([WorkUnit.search("run-1", "nope", "x")])
        assert not run.delivered
        assert run.status == "UNDELIVERED"
        assert "disk full" in run.error
    finally:
        await w.aclose()
