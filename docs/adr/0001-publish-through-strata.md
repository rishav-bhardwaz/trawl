# 1. Publish through strata contracts, never to a database

Status: accepted

## Context

Scrapers that insert into a database directly need credentials, network
access and a driver in every worker, and leave half-written state when a
Lambda is killed. Schema drift between scraper and database surfaces as
runtime errors or, worse, silently wrong columns.

## Decision

trawl depends on strata's SDK only. It validates rows against strata's
contracts, writes content-addressed batches to the landing zone, and reads the
key index strata publishes. It holds no database credentials.

## Consequences

- A worker needs `s3:PutObject` on `landing/*` and `s3:GetObject` on `indexes/*`.
- Contract changes are versioned in strata and pinned here by tag.
- Data reaches the marts one warehouse cycle after the scrape.
