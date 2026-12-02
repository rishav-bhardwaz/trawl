import datetime as dt

import pytest
from strata.contracts.ops import UnitOutcomeV1

from trawl.domain.outcome import StopReason, UnitReport, UnitStatus

T0 = dt.datetime(2026, 12, 2, tzinfo=dt.UTC)


def report(**fields):
    r = UnitReport(started_at=T0)
    for name, value in fields.items():
        if name == "errors":
            for e in value:
                r.add_error(e)
        else:
            setattr(r, name, value)
    return r


@pytest.mark.parametrize(
    ("fields", "status"),
    [
        ({"found": 10, "new": 3, "known": 7}, UnitStatus.SUCCESS),
        ({}, UnitStatus.EMPTY),
        ({"blocked_reason": "HTTP 403"}, UnitStatus.BLOCKED),
        ({"blocked_reason": "HTTP 429", "found": 20}, UnitStatus.PARTIAL),
        ({"errors": ["boom"]}, UnitStatus.FAILED),
        ({"errors": ["page 3 broke"], "found": 40}, UnitStatus.PARTIAL),
    ],
)
def test_status_rule(fields, status):
    assert report(**fields).status is status


def test_errors_are_deduplicated_and_capped():
    r = report(errors=["a", "a", "b", "c", "d", "e", "f"])
    assert r.errors == ["a", "b", "c", "d", "e"]


def test_record_satisfies_the_strata_contract():
    r = report(found=5, new=2, known=3, pages=1, requests=2, stop_reason=StopReason.CAUGHT_UP)
    r.finish(T0 + dt.timedelta(seconds=2.5))
    record = r.to_record(
        run_id="r",
        unit_id="u",
        source="linkedin",
        kind="search",
        label="linkedin: x",
        producer="trawl",
        version="0.1.0",
    )
    model = UnitOutcomeV1.model_validate(record)
    assert model.duration_ms == 2500
    assert model.stop_reason == "caught_up"


def test_blocked_record_satisfies_the_contract():
    r = report(blocked_reason="challenge page")
    record = r.to_record(
        run_id="r",
        unit_id="u",
        source="indeed",
        kind="search",
        label="indeed: x",
        producer="trawl",
        version="0.1.0",
    )
    assert UnitOutcomeV1.model_validate(record).status == "BLOCKED"
