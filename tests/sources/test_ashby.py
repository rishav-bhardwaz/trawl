import datetime as dt

import respx

from tests.sources.conftest import collect, fixture_json
from trawl.domain.units import WorkUnit
from trawl.sources.ashby import Ashby, board_of


def test_board_of():
    assert board_of("https://jobs.ashbyhq.com/godrejworks/abc") == "godrejworks"
    assert board_of("https://ashbyhq.com/godrejworks") is None


@respx.mock
async def test_board(ctx):
    respx.get("https://api.ashbyhq.com/posting-api/job-board/godrejworks").respond(
        200, json=fixture_json("ashby_board.json")
    )
    unit = WorkUnit.board("r", "ashby", "https://jobs.ashbyhq.com/godrejworks", "Godrej Works")
    analyst, intern = await collect(Ashby(), unit, ctx)  # unlisted job dropped

    assert analyst.locations == ("Bengaluru, Karnataka", "Remote - India")
    assert analyst.country == "IN"
    assert analyst.work_mode == "hybrid"
    assert analyst.employment_type == "full_time"
    assert (analyst.salary.min, analyst.salary.max, analyst.salary.period) == (
        1800000,
        2600000,
        "year",
    )
    assert analyst.salary.text == "\u20b918L \u2013 \u20b926L"
    assert analyst.posted_at == dt.date(2026, 12, 2)

    assert intern.work_mode == "remote"
    assert intern.employment_type == "internship"
    assert intern.description == "Learn on site."
