"""Lambda entry points.

`plan`  - scheduled: plan a run from the config and queue its units.
`work`  - SQS-triggered: run a batch of units, report partial batch failures.

A unit is reported failed (and redelivered, then dead-lettered) only when its
outcome did not reach the landing zone. A unit that was *blocked* or *failed*
at the source is delivered - the warehouse records it - and is deliberately
not retried: hammering a site that just blocked us is how a block becomes a ban.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from functools import cache
from typing import Any

from trawl.config import Config
from trawl.domain.units import WorkUnit
from trawl.pipeline.deadline import Deadline
from trawl.pipeline.planner import new_run_id, plan
from trawl.pipeline.worker import Worker
from trawl.runtime import queues
from trawl.runtime.secrets import source_secrets
from trawl.sources.registry import default_registry

logging.getLogger().setLevel(os.environ.get("TRAWL_LOG_LEVEL", "INFO"))
log = logging.getLogger("trawl.lambda")
FAMILIES = ("board", "ats", "web")


def load_config() -> Config:
    path = os.environ.get("TRAWL_CONFIG", "/var/task/trawl.yaml")
    config = Config.load(path)
    secrets = source_secrets()
    if secrets:
        merged = {
            name: {**config.sources.get(name, {}), **values}
            for name, values in {**config.sources, **secrets}.items()
        }
        config = config.model_copy(update={"sources": merged})
    return config


@cache
def _loop() -> asyncio.AbstractEventLoop:
    return asyncio.new_event_loop()


@cache
def _worker() -> Worker:
    browser = None
    if os.environ.get("TRAWL_BROWSER") == "1":
        from trawl.fetch import PlaywrightBrowser

        browser = PlaywrightBrowser()
    return Worker(load_config(), browser=browser)


def queue_urls() -> dict[str, str]:
    return {f: url for f in FAMILIES if (url := os.environ.get(f"TRAWL_QUEUE_{f.upper()}"))}


def plan_handler(
    event: dict[str, Any] | None, context: Any = None, *, sqs: Any = None
) -> dict[str, Any]:
    event = event or {}
    config = load_config()
    registry = default_registry()
    run_id = event.get("run_id") or new_run_id()
    units = plan(config, registry, run_id)
    only = set(event.get("sources") or [])
    if only:
        units = [u for u in units if u.source in only]
    if sqs is None:
        import boto3

        sqs = boto3.client("sqs")
    sent = {
        url: queues.send(sqs, url, batch)
        for url, batch in queues.route(units, registry, queue_urls()).items()
    }
    log.info("run %s: queued %d units %s", run_id, len(units), json.dumps(sent))
    return {"run_id": run_id, "units": len(units), "queued": sent}


def work_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    records = event.get("Records") or []
    failures: list[dict[str, str]] = []
    units: dict[str, WorkUnit] = {}
    for record in records:
        try:
            units[record["messageId"]] = WorkUnit.from_message(record["body"])
        except (KeyError, ValueError) as exc:
            log.error("malformed work unit %s: %s", record.get("messageId"), exc)
            failures.append({"itemIdentifier": record.get("messageId", "")})
    remaining = context.get_remaining_time_in_millis() if context is not None else 900_000
    deadline = Deadline.from_lambda(
        remaining, reserve_seconds=float(os.environ.get("TRAWL_RESERVE_SECONDS", "45"))
    )
    ids = list(units)
    runs = _loop().run_until_complete(_worker().run_units([units[i] for i in ids], deadline))
    for message_id, run in zip(ids, runs, strict=True):
        if not run.delivered:
            failures.append({"itemIdentifier": message_id})
    summary: dict[str, int] = {}
    for run in runs:
        summary[run.status] = summary.get(run.status, 0) + 1
    log.info("batch of %d: %s", len(records), json.dumps(summary))
    return {"batchItemFailures": failures}
