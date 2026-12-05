import json

import pytest

from trawl.domain.units import UnitKind, WorkUnit


def test_unit_id_is_stable_across_runs_and_param_order():
    a = WorkUnit.search("run-1", "linkedin", "site engineer", "Pune")
    b = WorkUnit.create(
        "run-2", "linkedin", UnitKind.SEARCH, {"location": "Pune", "term": "site engineer"}
    )
    assert a.unit_id == b.unit_id
    assert a.unit_id != WorkUnit.search("run-1", "naukri", "site engineer", "Pune").unit_id


def test_empty_params_are_dropped():
    unit = WorkUnit.search("r", "linkedin", "engineer", None)
    assert unit.params == (("term", "engineer"),)
    assert unit.label == "linkedin: engineer"


def test_labels():
    assert WorkUnit.search("r", "naukri", "qs", "Delhi").label == "naukri: qs @ Delhi"
    assert WorkUnit.board("r", "greenhouse", "https://x").label == "greenhouse: https://x"


def test_message_round_trip():
    unit = WorkUnit.board("r", "careers", "https://acme.com/careers", "Acme")
    assert WorkUnit.from_message(unit.to_message()) == unit


@pytest.mark.parametrize(
    "case",
    [
        (lambda m: m.update(v=2), "unsupported"),
        (lambda m: m.pop("run_id"), "missing run_id"),
        (lambda m: m.update(unit_id="forged"), "does not match"),
        (lambda m: m.update(kind="crawl"), "crawl"),
    ],
)
def test_bad_messages_are_rejected(case):
    mutate, error = case
    message = json.loads(WorkUnit.search("r", "linkedin", "x").to_message())
    mutate(message)
    with pytest.raises(ValueError, match=error):
        WorkUnit.from_message(json.dumps(message))
