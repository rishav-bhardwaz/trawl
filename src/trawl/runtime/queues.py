"""Fan work units out to SQS, one queue per source family.

Families get separate queues because they fail differently: boards block and
need low, steady concurrency; ATS APIs are fast and tolerant; career pages are
slow. Each queue's event-source mapping sets its own maximum concurrency.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from trawl.domain.units import WorkUnit
from trawl.errors import ConfigError
from trawl.sources.registry import SourceRegistry

BATCH = 10
MAX_ATTEMPTS = 3


def route(
    units: Iterable[WorkUnit], registry: SourceRegistry, queue_urls: Mapping[str, str]
) -> dict[str, list[WorkUnit]]:
    routed: dict[str, list[WorkUnit]] = defaultdict(list)
    for unit in units:
        family = registry.get(unit.source).family.value
        url = queue_urls.get(family)
        if not url:
            raise ConfigError(f"no queue configured for the {family!r} family (unit {unit.label})")
        routed[url].append(unit)
    return dict(routed)


def send(client: Any, queue_url: str, units: list[WorkUnit]) -> int:
    """send_message_batch in tens, retrying only the entries SQS reports as failed."""
    sent = 0
    for start in range(0, len(units), BATCH):
        pending = {str(i): unit for i, unit in enumerate(units[start : start + BATCH])}
        for _ in range(MAX_ATTEMPTS):
            response = client.send_message_batch(
                QueueUrl=queue_url,
                Entries=[
                    {"Id": key, "MessageBody": unit.to_message()} for key, unit in pending.items()
                ],
            )
            sent += len(response.get("Successful", []))
            failed = {f["Id"] for f in response.get("Failed", []) if not f.get("SenderFault")}
            fatal = [f for f in response.get("Failed", []) if f.get("SenderFault")]
            if fatal:
                raise RuntimeError(f"SQS rejected messages: {fatal}")
            pending = {key: unit for key, unit in pending.items() if key in failed}
            if not pending:
                break
        else:
            raise RuntimeError(
                f"{len(pending)} messages could not be queued after {MAX_ATTEMPTS} attempts"
            )
    return sent
