"""Work units - the payload of one queue message and one worker invocation.

A unit is either a keyword search on a board or one career board/page. Its
`unit_id` hashes what it *is* (source, kind, parameters) and not the run it
belongs to, so the same search has the same id every week: outcome history in
the warehouse lines up run over run.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self


class UnitKind(StrEnum):
    SEARCH = "search"
    BOARD = "board"


@dataclass(frozen=True)
class WorkUnit:
    run_id: str
    source: str
    kind: UnitKind
    params: tuple[tuple[str, str], ...]

    @classmethod
    def create(
        cls, run_id: str, source: str, kind: UnitKind, params: Mapping[str, str | None]
    ) -> Self:
        clean = tuple(sorted((k, str(v)) for k, v in params.items() if v not in (None, "")))
        return cls(run_id=run_id, source=source, kind=UnitKind(kind), params=clean)

    @classmethod
    def search(cls, run_id: str, source: str, term: str, location: str | None = None) -> Self:
        return cls.create(run_id, source, UnitKind.SEARCH, {"term": term, "location": location})

    @classmethod
    def board(cls, run_id: str, source: str, url: str, employer: str | None = None) -> Self:
        return cls.create(run_id, source, UnitKind.BOARD, {"url": url, "employer": employer})

    def param(self, name: str, default: str | None = None) -> str | None:
        return dict(self.params).get(name, default)

    @property
    def unit_id(self) -> str:
        identity = json.dumps(
            [self.source, self.kind.value, list(self.params)], separators=(",", ":")
        )
        return hashlib.sha256(identity.encode()).hexdigest()[:24]

    @property
    def label(self) -> str:
        if self.kind is UnitKind.SEARCH:
            where = self.param("location")
            return f"{self.source}: {self.param('term')}" + (f" @ {where}" if where else "")
        return f"{self.source}: {self.param('url')}"

    def to_message(self) -> str:
        return json.dumps(
            {
                "v": 1,
                "run_id": self.run_id,
                "source": self.source,
                "kind": self.kind.value,
                "params": dict(self.params),
                "unit_id": self.unit_id,
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )

    @classmethod
    def from_message(cls, body: str | Mapping[str, Any]) -> Self:
        payload = json.loads(body) if isinstance(body, str) else dict(body)
        if payload.get("v") != 1:
            raise ValueError(f"unsupported work unit version {payload.get('v')!r}")
        missing = [k for k in ("run_id", "source", "kind") if not payload.get(k)]
        if missing:
            raise ValueError(f"work unit is missing {', '.join(missing)}")
        unit = cls.create(
            payload["run_id"],
            payload["source"],
            UnitKind(payload["kind"]),
            payload.get("params") or {},
        )
        if payload.get("unit_id") not in (None, unit.unit_id):
            raise ValueError("unit_id does not match the unit's content")
        return unit
