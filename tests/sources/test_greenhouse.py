import datetime as dt

import pytest
import respx

from tests.sources.conftest import collect, fixture_json
from trawl.domain.units import WorkUnit
from trawl.errors import SourceBroken
from trawl.sources.greenhouse import Greenhouse, board_token

API = "https://boards-api.greenhouse.io/v1/boards/acmeinfra/jobs"


@pytest.mark.parametrize(
    ("url", "token"),
    [
        ("https://boards.greenhouse.io/acmeinfra", "acmeinfra"),
        ("https://job-boards.greenhouse.io/acmeinfra/jobs/123", "acmeinfra"),
        ("https://boards.greenhouse.io/embed/job_board?for=acmeinfra", "acmeinfra"),
        ("https://job-boards.eu.greenhouse.io/acmeinfra", "acmeinfra"),
        ("https://boards.greenhouse.io/embed/job_app", None),
        ("https://greenhouse.io.evil.com/acme", None),
    ],
)
def test_board_token(url, token):
    assert board_token(url) == token


@respx.mock
async def test_board(ctx):
    respx.get(API).respond(200, json=fixture_json("greenhouse_jobs.json"))
    unit = WorkUnit.board("r", "greenhouse", "https://boards.greenhouse.io/acmeinfra", "Acme Infra")
    first, second = await collect(Greenhouse(), unit, ctx)

    assert first.external_id == "4012345"
    assert first.company == "Acme Infra"
    assert first.locations == ("Pune, Maharashtra, India",)
    assert first.description == "Own the Primavera P6 schedule for a metro package.\n\n- 6+ years"
    assert first.employment_type == "full_time"
    assert first.posted_at == dt.date(2026, 11, 28)
    assert first.attributes["departments"] == ["Projects"]
    assert not first.needs_detail

    assert second.locations == ("Mumbai, Maharashtra, India",)
    assert second.work_mode == "hybrid"
    assert second.description is None


@respx.mock
async def test_unexpected_shape_is_a_broken_source(ctx):
    respx.get(API).respond(200, json={"error": "not found"})
    with pytest.raises(SourceBroken):
        await collect(
            Greenhouse(),
            WorkUnit.board("r", "greenhouse", "https://boards.greenhouse.io/acmeinfra"),
            ctx,
        )
