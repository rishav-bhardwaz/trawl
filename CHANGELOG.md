# Changelog

## 0.1.0

First release.

- Sources: LinkedIn, Naukri, Indeed, Greenhouse, Lever, Ashby, Workday,
  SmartRecruiters, Workable, Recruitee, and generic careers pages (JSON-LD,
  embedded-ATS delegation, link crawl), discovered through entry points.
- Fetching: per-host token buckets with 429 back-off, full-jitter retries,
  block detection including 200-served challenges, sticky browser fallback.
- Pipeline: incremental scraping from strata's key index, newest-first early
  stop, bounded detail enrichment, deadlines, normalisation into
  `jobs.posting@v1`, sightings, and one `ops.unit_outcome@v1` per unit.
- Runtime: plan and work Lambdas, per-family SQS queues with partial batch
  failures, Secrets Manager source settings, `trawl` CLI with a dry-run `try`.
- Infra: Terraform worker fleet with DLQ alarms and a disabled-by-default schedule.
- Requires strata 0.1.1.
