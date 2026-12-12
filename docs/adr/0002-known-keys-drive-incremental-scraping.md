# 2. The warehouse's key index drives incremental scraping

Status: accepted

## Context

Most listings a scheduled scraper sees were seen yesterday. Re-fetching their
detail pages wastes requests - and requests are what get scrapers blocked.
Keeping a separate "seen" store in the scraper duplicates warehouse state and
drifts from it.

## Decision

strata publishes the set of job keys in raw as a compact index. trawl loads it
at start, treats listed keys as known, skips their detail fetches, publishes a
light `jobs.sighting` for them, and stops paging newest-first sources when a
page holds nothing new.

## Consequences

- Detail fetches scale with *new* jobs, not with total jobs.
- The warehouse stays the single source of truth; losing a worker loses nothing.
- A job first seen after the last index publish may be fetched twice within a
  cycle; the session set covers one invocation, and raw dedupes the rest.
