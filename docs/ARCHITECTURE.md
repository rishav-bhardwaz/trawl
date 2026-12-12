# Architecture

## Layers

```
domain  ->  text  ->  fetch  ->  sources  ->  pipeline  ->  runtime / cli
```

Each layer imports only from layers to its left. `domain` and `text` are pure
functions over values - no I/O - which is why most of the test suite runs in
milliseconds. strata is imported only in `pipeline` (contracts, publisher, key
index) and `runtime`.

## A run

1. **Plan.** The planner expands `trawl.yaml` into work units: one per
   (source, term, location) search and one per board URL. A unit's id hashes
   *what it is*, not the run, so the same search has the same id every day and
   its outcome history lines up in the warehouse.
2. **Fan out.** Units go to one SQS queue per source family. Families fail
   differently, so each queue's Lambda has its own concurrency, batch size and
   timeout (boards: 2 at a time, one unit per invocation, browser enabled).
3. **Execute.** For each unit the executor pages through the source:
   - every listing gets a stable `job_key` (source + external id, or source +
     canonical URL);
   - keys in the strata key index - or published earlier in this invocation -
     are *known*;
   - newest-first sources stop at the first page with nothing new (`caught_up`);
   - limits on pages and listings, and a deadline derived from the Lambda's
     remaining time, end paging early but cleanly.
4. **Enrich.** Only new listings that need it get a detail fetch, at bounded
   concurrency and inside the deadline. A block during details stops further
   details; listings are still published without descriptions.
5. **Publish.** Through strata's `Publisher` into the landing zone:
   `jobs.posting@v1` for new listings (normalised: work mode, employment type,
   experience, salary, country and skills inferred where the site did not say),
   `jobs.sighting@v1` for known ones, and one `ops.unit_outcome@v1`.
6. **Acknowledge.** The SQS message is deleted if the outcome landed - whatever
   the unit's status. Otherwise it is reported in `batchItemFailures`,
   redelivered, and eventually dead-lettered.

## Unit status

| status | meaning |
|---|---|
| `SUCCESS` | listings found, no errors |
| `EMPTY` | the source answered normally with nothing - real or a silent block; strata's `mart_ops__source_health` decides against the source's history |
| `PARTIAL` | listings found, then a block or an error |
| `BLOCKED` | blocked before finding anything |
| `FAILED` | an error (broken source, exhausted retries) before finding anything |

`stop_reason` says why paging ended: `exhausted`, `caught_up`, `max_pages`,
`max_listings`, `deadline`, `blocked` or `error`.

## Fetching

`Fetcher` is one shared `httpx.AsyncClient` per worker:

- **per-host token buckets** - steady rate with short bursts; a 429 halves the
  host's rate for a cooldown period;
- **full-jitter retries** for network errors, 5xx and 429 (honouring
  `Retry-After`, capped);
- **block detection** on every response, including challenge pages served as
  200 and redirects to login walls - blocks raise `Blocked` and are not retried;
- **sticky identity** - one user agent per host for the worker's lifetime;
- **metering** through a context variable, so concurrent units on one client
  each get their own request counts.

`PageLoader` adds an optional Playwright browser: a host that blocks plain HTTP
switches to the browser for the rest of the invocation.

## Idempotency

A unit can run twice (SQS is at-least-once). Batches are partitioned by
`{run_id, unit_id}` and their ids hash the records' content minus volatile
fields such as `scraped_at`, so a re-run publishes identical batch ids for
identical content and strata's loader receipts make the second copy a no-op.
