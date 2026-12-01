"""trawl - an incremental, plugin-based job scraper.

Layers, each depending only on the ones above it:

    domain     work units, listings, outcomes, keys        (pure)
    text       parsing salaries, experience, dates, HTML    (pure)
    fetch      rate-limited, retrying, block-aware HTTP + optional browser
    sources    one plugin per site or ATS
    pipeline   plan -> execute -> enrich -> publish (through strata contracts)
    runtime    Lambda handlers, SQS fan-out, local runner, CLI
"""

__version__ = "0.1.0"
