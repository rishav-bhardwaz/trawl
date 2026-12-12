#!/usr/bin/env bash
# trawl -> strata end to end: mocked sites, real everything else, then strata's dbt build.
# Needs the strata repo next to this one (or STRATA_DIR).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
strata="${STRATA_DIR:-$here/../strata}"
work="$here/.e2e"
rm -rf "$work" && mkdir -p "$work"

TRAWL_E2E_WAREHOUSE="$work/warehouse.duckdb" uv run --project "$here" pytest -q "$here/tests/e2e"

cd "$strata/transform"
STRATA_DUCKDB_PATH="$work/warehouse.duckdb" STRATA_DBT_TARGET=duckdb \
  uv run --project "$strata" --all-extras dbt build --profiles-dir . --quiet
uv run --project "$strata" --all-extras python - "$work/warehouse.duckdb" <<'PY'
import sys, duckdb
con = duckdb.connect(sys.argv[1], read_only=True)
print(con.sql("select title, company, sources, times_seen, salary_min, salary_max, work_mode from marts.mart_jobs__postings order by title"))
print(con.sql("select source, run_id, units, listings_found, listings_new, health from marts.mart_ops__source_health order by 1, 2"))
PY
