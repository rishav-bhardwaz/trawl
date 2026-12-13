# trawl

**An incremental, plugin-based job scraper that publishes through data contracts.**
trawl runs keyword searches on job boards and reads company career sites and
ATS APIs, and lands every result in a [strata](https://github.com/rishav-bhardwaz/strata)
warehouse as validated, content-addressed batches. It never talks to the database.

```mermaid
flowchart LR
    S[EventBridge schedule] --> P[plan Lambda]
    P -- "one message per unit" --> QB[(board queue)] & QA[(ats queue)] & QW[(web queue)]
    QB & QA & QW --> W[work Lambdas<br/>per-family concurrency]
    W -- "fetch: rate limit, retry,<br/>block detection, browser" --> SITES((sites & ATS APIs))
    I[(strata key index)] -. "known job keys" .-> W
    W -- "jobs.posting / jobs.sighting /<br/>ops.unit_outcome" --> L[(strata landing zone)]
    L --> WH[strata: load, reconcile, dbt]
    WH -. "publishes" .-> I
```

## What makes it different

| | |
|---|---|
| **Incremental by design** | The warehouse publishes the set of job keys it already has. trawl fetches detail pages only for new jobs, records known ones as cheap *sightings*, and stops paging newest-first sources at the first page with nothing new. A steady-state run costs a fraction of the first. |
| **Blocks are first-class** | Cloudflare challenges, captchas, auth walls and HTTP 999 are detected even when served as 200, reported as `BLOCKED`, and never retried into. Zero results is `EMPTY`, not `SUCCESS` - and the warehouse compares it with history to catch silent blocks. |
| **Exactly-once without coordination** | Batches are content-addressed. An SQS redelivery re-runs a unit and lands the same batch ids; strata loads them once. |
| **Every unit reports** | Each unit publishes an outcome - status, stop reason, requests, 429s, detail counts - even when it fails. Only an outcome that could not be published makes the message retry. |
| **Sources are small plugins** | A source turns a work unit into pages of listings. Paging policy, budgets, deadlines, deduplication and publishing live in the pipeline. Sources register through entry points; the built-ins do too. |

## Sources

| source | family | kind | how |
|---|---|---|---|
| `linkedin` | board | search | public guest search + posting pages, newest-first |
| `naukri` | board | search | the web app's JSON API; recaptcha demands surface as blocks |
| `indeed` | board | search | browser-first; embedded card JSON with HTML fallback |
| `greenhouse` | ats | board | Job Board API (handles entity-escaped descriptions) |
| `lever` | ats | board | Postings API, incl. EU sites and salary ranges |
| `ashby` | ats | board | posting API with compensation tiers |
| `workday` | ats | board | CXS search with offset cursors + detail pages |
| `smartrecruiters` | ats | board | Posting API, offset paging, section details |
| `workable` | ats | board | continuation-token paging + details |
| `recruitee` | ats | board | offers API |
| `careers` | web | board | any careers page: JSON-LD, embedded-ATS delegation, link crawl |

Board URLs are routed automatically: `trawl detect https://jobs.lever.co/acme` prints `lever`.

## Quick start

```bash
uv sync --all-extras                 # needs read access to the private strata repo
uv run trawl sources                 # installed source plugins
uv run trawl detect https://jobs.lever.co/<company>                # which source handles a URL

# Dry runs: scrape one unit, publish nothing, print what would be published.
uv run trawl try auto https://boards.greenhouse.io/<board> --limit 5
uv run trawl try linkedin "site engineer" -l Pune --limit 5

# A real run into a local landing zone.
cp trawl.example.yaml trawl.yaml     # then edit: the example boards are placeholders,
                                     # and its searches expand to 24 units
uv run trawl plan -c trawl.yaml      # the units a run would contain
uv run trawl run -c trawl.yaml --landing file://$PWD/.landing --timeout 600
```

`run` prints one line per unit as it finishes - status, counts, stop reason
and, for blocked or failed units, why. A unit that is `BLOCKED` or `FAILED` is
still a successful *delivery*: its outcome is in the landing zone for the
warehouse to see. The command exits non-zero only if an outcome could not be
written.

Load the result from a strata checkout:

```bash
uv run strata sync -w duckdb:///$PWD/wh.duckdb -l file://<trawl>/.landing
```

**Where you run it matters.** ATS APIs (Greenhouse, Lever, Ashby, Workday...)
are public and answer anywhere. Job boards judge the client: from a cloud or
datacenter IP, Naukri typically answers with a recaptcha demand (reported as
`BLOCKED`) and LinkedIn starts rate limiting after a few runs (`BLOCKED`, HTTP
429/999). Keep board rates low (`rate_limits.hosts`), run boards from the
`board` worker with the browser enabled, and supply fresh Naukri client
headers through `sources.naukri.headers` if needed.

`make check` runs ruff, mypy --strict and ~260 tests. `make e2e` runs two
scrapes (sites mocked) through strata's real loader, index and reconciliation
and finishes with strata's dbt build.

## Layout

```
src/trawl/
  domain/     work units, listings, keys, outcome status rule       (pure)
  text/       salary, experience, dates, HTML, JSON-LD, classifiers (pure)
  fetch/      rate limiter, retry policy, block detector, HTTP client, browser fallback
  sources/    plugin contract, registry, one module per site/ATS
  pipeline/   known keys, executor, normalizer, publisher, planner, worker
  runtime/    Lambda handlers, SQS fan-out, Secrets Manager settings
  config.py   trawl.yaml
  cli.py      the `trawl` command
infra/        Terraform: per-family queues + DLQs, workers, planner, schedule, alarms
docs/         architecture, writing a source, operations, decision records
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Writing a source](docs/SOURCES.md)
- [Operations](docs/OPERATIONS.md)
- [Decision records](docs/adr/)
