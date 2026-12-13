"""The `trawl` command."""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from pathlib import Path
from typing import Annotated

import typer
from strata.sdk import MemorySink
from strata.storage.local import LocalStorage

from trawl.config import Config
from trawl.domain.units import WorkUnit
from trawl.errors import TrawlError
from trawl.pipeline.deadline import Deadline
from trawl.pipeline.planner import new_run_id, plan
from trawl.pipeline.worker import UnitRun, Worker
from trawl.sources.registry import default_registry

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Incremental, plugin-based job scraping into strata.",
)
ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", envvar="TRAWL_CONFIG", help="trawl.yaml")
]


@app.callback()
def _main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per request drowns the units


@app.command()
def sources() -> None:
    """List installed source plugins."""
    for source in default_registry():
        kinds = ",".join(sorted(k.value for k in source.kinds))
        typer.echo(
            f"{source.name:<16} {source.family.value:<6} {kinds:<14} {'newest-first' if source.ordered_by_recency else ''}"
        )


@app.command()
def detect(url: str) -> None:
    """Which source would handle a board URL."""
    typer.echo(default_registry().for_board(url).name)


@app.command("plan")
def plan_cmd(config: ConfigOption = Path("trawl.yaml")) -> None:
    """Print the work units a run would contain."""
    for unit in plan(Config.load(config), default_registry(), new_run_id()):
        typer.echo(f"{unit.unit_id}  {unit.label}")


def _print_run(run: UnitRun) -> None:
    report = run.result.report if run.result else None
    detail = (
        f"found={report.found} new={report.new} known={report.known} details={report.details_fetched} "
        f"requests={report.requests} stop={report.stop_reason.value if report.stop_reason else '-'}"
        if report
        else ""
    )
    reason = (report.blocked_reason or report.error_text or "") if report else run.error or ""
    typer.echo(f"{run.status:<11} {run.unit.label:<60} {detail} {reason}".rstrip())


@app.command()
def run(
    config: ConfigOption = Path("trawl.yaml"),
    source: Annotated[
        list[str] | None, typer.Option("--source", "-s", help="Only these sources")
    ] = None,
    landing: Annotated[
        str | None, typer.Option(envvar="TRAWL_LANDING_URI", help="Override the landing zone")
    ] = None,
    timeout: Annotated[
        float, typer.Option(help="Seconds for the whole run; units stop cleanly and still report")
    ] = 900,
) -> None:
    """Plan and run every unit locally, publishing to the landing zone.

    Each unit prints a line as it finishes.
    """
    cfg = Config.load(config)
    if landing:
        cfg = cfg.model_copy(update={"landing": landing})
    units = plan(cfg, default_registry(), new_run_id())
    if source:
        units = [u for u in units if u.source in set(source)]

    async def go() -> list:  # type: ignore[type-arg]
        worker = Worker(cfg)
        try:
            return await worker.run_units(units, Deadline.after(timeout), on_done=_print_run)
        finally:
            await worker.aclose()

    typer.echo(f"running {len(units)} units (timeout {timeout:.0f}s)", err=True)
    runs = asyncio.run(go())
    if any(not r.delivered for r in runs):
        raise typer.Exit(1)


@app.command("try")
def try_cmd(
    source: str,
    target: Annotated[str, typer.Argument(help="Search term, or board URL")],
    location: Annotated[str | None, typer.Option("--location", "-l")] = None,
    limit: Annotated[int, typer.Option(help="Max listings")] = 20,
    show: Annotated[int, typer.Option(help="Print this many postings as JSON")] = 2,
) -> None:
    """Run one unit without publishing anywhere, and print what would be published."""
    registry = default_registry()
    if target.startswith(("http://", "https://")):
        unit = WorkUnit.board(
            "try", source if source != "auto" else registry.for_board(target).name, target
        )
    else:
        unit = WorkUnit.search("try", source, target, location)
    cfg = Config.parse({"limits": {"max_listings": limit, "max_details": limit}})
    sink = MemorySink()

    async def go() -> list:  # type: ignore[type-arg]
        with tempfile.TemporaryDirectory() as empty:  # no key index: nothing is known
            worker = Worker(cfg, storage=LocalStorage(empty), sink=sink)
            try:
                return await worker.run_units([unit], Deadline.after(300), on_done=_print_run)
            finally:
                await worker.aclose()

    asyncio.run(go())
    for record in sink.records("jobs.posting@v1")[:show]:
        typer.echo(json.dumps(record, indent=2, ensure_ascii=False, default=str))


def run_cli() -> None:
    try:
        app()
    except TrawlError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise SystemExit(2) from exc
