# 3. Blocks are outcomes, not retries

Status: accepted

## Context

Bot walls rarely return honest errors: a challenge page arrives as HTTP 200,
an auth wall as a redirect. A scraper that treats these as "no results"
reports success while collecting nothing; one that retries them deepens the
block.

## Decision

Blocks are detected on every response and raised as `Blocked`. The unit stops,
reports `BLOCKED` or `PARTIAL` with the reason, and its message is acknowledged
- no SQS retry. Zero results without a detectable block is reported as `EMPTY`,
and strata's source-health mart compares it with the source's own history.

## Consequences

- Silent blocks become visible within one run.
- A transient block costs one run's data for that unit instead of a longer ban.
- Operators get a reason string per unit, not a log search.
