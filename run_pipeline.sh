#!/usr/bin/env bash
# Full rebuild: ingest (optional) -> dbt build + tests -> analysis -> website data.
#   ./run_pipeline.sh            # rebuild from data already in data/
#   ./run_pipeline.sh --ingest   # also download new trips + weather first
set -euo pipefail
cd "$(dirname "$0")"
export DATA_DIR="$PWD/data" DUCKDB_PATH="$PWD/warehouse/citibike.duckdb" DBT_PROFILES_DIR="$PWD/warehouse"
if [[ "${1:-}" == "--ingest" ]]; then
  (cd pipeline && python ingest_trips.py && python ingest_weather.py)
fi
(cd warehouse && dbt build --fail-fast && dbt docs generate --static >/dev/null)
python analysis/run_analysis.py
