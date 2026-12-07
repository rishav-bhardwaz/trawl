import datetime as dt

import pytest
from strata.sdk import MemorySink, Producer, Publisher

from trawl.domain.listing import Family, Listing
from trawl.domain.outcome import UnitReport
from trawl.domain.units import WorkUnit
from trawl.pipeline.executor import UnitResult
from trawl.pipeline.normalize import Normalizer
from trawl.pipeline.publish import OutcomeNotPublished, ResultPublisher
from trawl.sources.registry import SourceRegistry

AT = dt.datetime(2026, 12, 5, 9, tzinfo=dt.UTC)
UNIT = WorkUnit.search("run-7", "naukri", "planning engineer", "Pune")


def result(new=(), known=(), **report):
    r = UnitReport(
        started_at=AT, found=len(new) + len(known), new=len(new), known=len(known), **report
    )
    r.finish(AT)
    return UnitResult(unit=UNIT, source="naukri", report=r, new=list(new), known=list(known))


def listing(n, **extra):
    return Listing(
        source="naukri",
        family=Family.BOARD,
        url=f"https://www.naukri.com/j-{n}",
        title=f"Planner {n}",
        external_id=str(n),
        locations=("Pune",),
        **extra,
    )


@pytest.fixture
def sink():
    return MemorySink()


@pytest.fixture
def publisher(sink):
    return ResultPublisher(
        Publisher(sink, Producer("trawl", "test")), Normalizer(), SourceRegistry.discover()
    )


def test_postings_sightings_and_outcome(sink, publisher):
    published = publisher.publish(result([listing(1), listing(2)], ["c" * 64]), at=AT)
    assert (
        published.postings.accepted,
        published.sightings.accepted,
        published.outcome.accepted,
    ) == (2, 1, 1)
    assert set(published.published_keys) == {listing(1).job_key, listing(2).job_key}

    (outcome,) = sink.records("ops.unit_outcome@v1")
    assert (outcome["status"], outcome["listings_new"], outcome["listings_known"]) == (
        "SUCCESS",
        2,
        1,
    )
    assert sink.records("jobs.posting@v1")[0]["country"] == "IN"  # naukri's default country
    assert {b.partition["unit_id"] for b in sink.batches} == {UNIT.unit_id}


def test_republishing_is_content_identical(sink, publisher):
    first = publisher.publish(result([listing(1)]), at=AT)
    again = publisher.publish(result([listing(1)]), at=AT + dt.timedelta(minutes=5))
    assert first.postings.batches == again.postings.batches


def test_rejections_are_reported_in_the_outcome(sink, publisher):
    bad = listing(2, salary=__import__("trawl.domain.listing", fromlist=["Salary"]).Salary(min=-5))
    published = publisher.publish(result([listing(1), bad]), at=AT)
    assert published.postings.rejected == 1
    assert published.published_keys == (listing(1).job_key,)
    (outcome,) = sink.records("ops.unit_outcome@v1")
    assert outcome["status"] == "PARTIAL"
    assert "rejected by jobs.posting@v1" in outcome["error"]


def test_an_unpublishable_outcome_raises(publisher):
    broken = result()
    broken.report.blocked_reason = None
    broken.report.found = -1
    with pytest.raises(OutcomeNotPublished):
        publisher.publish(broken, at=AT)
