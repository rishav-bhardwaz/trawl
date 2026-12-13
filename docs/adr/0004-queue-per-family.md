# 4. One queue and worker per source family

Status: accepted

## Context

Job boards tolerate a request every few seconds and block bursts. ATS APIs
answer hundreds of requests a minute. Career pages are slow and sometimes need
a browser. One queue with one concurrency setting is wrong for all three.

## Decision

The planner routes units to `board`, `ats` and `web` queues. Each has its own
Lambda (same image, different settings): boards run two at a time with a
browser, ATS ten at a time without, careers four.

## Consequences

- A blocked board never slows ATS scraping.
- Concurrency is a Terraform variable per family, not code.
- Three queues and DLQs to watch instead of one - covered by one alarm each.
