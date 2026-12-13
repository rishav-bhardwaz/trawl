import respx
from strata.storage.local import LocalStorage
from typer.testing import CliRunner

from tests.sources.conftest import fixture_json
from trawl.cli import app

runner = CliRunner()
GH = "https://boards-api.greenhouse.io/v1/boards/acmeinfra/jobs"


def test_sources_and_detect():
    out = runner.invoke(app, ["sources"]).output
    assert "linkedin" in out
    assert "newest-first" in out
    assert runner.invoke(app, ["detect", "https://jobs.lever.co/x"]).output.strip() == "lever"


def test_plan(tmp_path):
    config = tmp_path / "trawl.yaml"
    config.write_text("searches: [{sources: [naukri], terms: [qs], locations: [Pune, Delhi]}]\n")
    result = runner.invoke(app, ["plan", "-c", str(config)])
    assert result.exit_code == 0
    assert "naukri: qs @ Delhi" in result.output


@respx.mock
def test_run_publishes_to_the_landing_zone(tmp_path):
    respx.get(GH).respond(200, json=fixture_json("greenhouse_jobs.json"))
    config = tmp_path / "trawl.yaml"
    config.write_text("boards: [{url: 'https://boards.greenhouse.io/acmeinfra', employer: Acme}]\n")
    landing = tmp_path / "landing"
    result = runner.invoke(app, ["run", "-c", str(config), "--landing", landing.as_uri()])
    assert result.exit_code == 0, result.output
    assert "\nSUCCESS " in result.output
    keys = LocalStorage(landing).list("landing/")
    assert {k.split("/")[1] for k in keys} == {"jobs.posting", "ops.unit_outcome"}


@respx.mock
def test_try_is_a_dry_run(tmp_path):
    respx.get(GH).respond(200, json=fixture_json("greenhouse_jobs.json"))
    result = runner.invoke(
        app, ["try", "auto", "https://boards.greenhouse.io/acmeinfra", "--show", "1"]
    )
    assert result.exit_code == 0, result.output
    assert '"title": "Senior Planning Engineer"' in result.output
    assert '"skills": [\n    "Primavera P6"' in result.output


@respx.mock
def test_run_stops_at_its_timeout_and_still_reports(tmp_path):
    config = tmp_path / "trawl.yaml"
    config.write_text("boards: [{url: 'https://boards.greenhouse.io/acmeinfra'}]\n")
    result = runner.invoke(
        app, ["run", "-c", str(config), "--landing", (tmp_path / "l").as_uri(), "--timeout", "0"]
    )
    assert result.exit_code == 0, result.output
    assert "EMPTY" in result.output
    assert "stop=deadline" in result.output
