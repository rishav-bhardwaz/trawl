"""Publish a unit's result through strata contracts.

Per unit, in order:

1. `jobs.posting@v1`   - one full record per *new* listing,
2. `jobs.sighting@v1`  - one light record per *known* listing,
3. `ops.unit_outcome@v1` - exactly one, last, so it can report rejections.

All three share the partition `{run_id, unit_id}`. Batch ids are content
hashes, so a unit re-run after an SQS redelivery lands the same batches and
the warehouse loads them once. The outcome is mandatory: if it cannot be
published, the unit is not done and the error propagates (the message will be
redelivered).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from strata.contracts.jobs import JobPostingV1, JobSightingV1
from strata.contracts.ops import UnitOutcomeV1
from strata.sdk import Publisher, PublishReport

from trawl import __version__
from trawl.pipeline.executor import UnitResult
from trawl.pipeline.normalize import Normalizer
from trawl.sources.registry import SourceRegistry


class OutcomeNotPublished(RuntimeError):
    pass


@dataclass(frozen=True)
class Published:
    postings: PublishReport
    sightings: PublishReport
    outcome: PublishReport
    published_keys: tuple[str, ...]


class ResultPublisher:
    def __init__(
        self,
        publisher: Publisher,
        normalizer: Normalizer,
        registry: SourceRegistry,
        *,
        producer: str = "trawl",
    ) -> None:
        self.publisher = publisher
        self.normalizer = normalizer
        self.registry = registry
        self.producer = producer

    def publish(self, result: UnitResult, *, at: dt.datetime) -> Published:
        unit, report = result.unit, result.report
        partition = {"run_id": unit.run_id, "unit_id": unit.unit_id}
        default_country = (
            self.registry.get(result.source).default_country
            if result.source in self.registry
            else None
        )

        postings = [
            self.normalizer.posting(x, unit=unit, scraped_at=at, default_country=default_country)
            for x in result.new
        ]
        posted = self.publisher.publish(JobPostingV1, postings, partition=partition)
        if posted.rejected:
            first = posted.rejections[0]
            report.add_error(
                f"{posted.rejected} postings rejected by {posted.contract}: {'; '.join(first.errors[:3])}"
            )
        rejected = {postings[r.index]["job_key"] for r in posted.rejections}
        published_keys = (
            tuple(p["job_key"] for p in postings if p["job_key"] not in rejected)
            if len(posted.rejections) == posted.rejected
            else ()
        )

        sightings = [
            {
                "job_key": key,
                "source": result.source,
                "run_id": unit.run_id,
                "unit_id": unit.unit_id,
                "seen_at": at,
            }
            for key in result.known
        ]
        sighted = self.publisher.publish(JobSightingV1, sightings, partition=partition)

        record = report.to_record(
            run_id=unit.run_id,
            unit_id=unit.unit_id,
            source=result.source,
            kind=unit.kind.value,
            label=unit.label,
            producer=self.producer,
            version=__version__,
        )
        outcome = self.publisher.publish(UnitOutcomeV1, [record], partition=partition)
        if outcome.accepted != 1:
            reasons = (
                "; ".join(outcome.rejections[0].errors) if outcome.rejections else "not accepted"
            )
            raise OutcomeNotPublished(f"outcome for unit {unit.unit_id} was rejected: {reasons}")
        return Published(posted, sighted, outcome, published_keys)
