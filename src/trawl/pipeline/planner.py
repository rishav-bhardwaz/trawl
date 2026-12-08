"""Config -> work units for one run.

Every (source, term, location) search and every board becomes one unit. Units
are deduplicated by `unit_id` and returned in a stable order, so a plan is a
pure function of the config and the run id. Source names and unit kinds are
checked here, at plan time, not when a worker picks the message up.
"""

from __future__ import annotations

import datetime as dt
import secrets

from trawl.config import Config
from trawl.domain.units import UnitKind, WorkUnit
from trawl.errors import ConfigError
from trawl.sources.registry import SourceRegistry


def new_run_id(now: dt.datetime | None = None) -> str:
    moment = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)
    return f"{moment:%Y%m%dT%H%M}Z-{secrets.token_hex(3)}"


def plan(config: Config, registry: SourceRegistry, run_id: str) -> list[WorkUnit]:
    units: dict[str, WorkUnit] = {}
    for search in config.searches:
        for name in search.sources:
            source = registry.get(name)
            if UnitKind.SEARCH not in source.kinds:
                raise ConfigError(f"source {name!r} does not support searches")
            for term in search.terms:
                for location in search.locations:
                    unit = WorkUnit.search(run_id, name, term, location)
                    units.setdefault(unit.unit_id, unit)
    for board in config.boards:
        source = registry.get(board.source) if board.source else registry.for_board(board.url)
        if UnitKind.BOARD not in source.kinds:
            raise ConfigError(f"source {source.name!r} does not support boards")
        unit = WorkUnit.board(run_id, source.name, board.url, board.employer)
        units.setdefault(unit.unit_id, unit)
    return sorted(units.values(), key=lambda u: (u.source, u.kind.value, u.params))
