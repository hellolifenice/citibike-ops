# Citi Bike Ops Intelligence: NYC & Jersey City

**Live dashboard → https://hellolifenice.github.io/citibike-ops/**

An end-to-end analytics project built on Citi Bike's public data. It answers one operations question:

> **Which stations run out of bikes or docks, when does it happen, and how many bikes should a rebalancing crew move before each rush hour?**

The site records Citi Bike's live feed every 30 minutes, rebuilds itself every hour, and checks for newly published trip history every day. Nobody has to run anything by hand.

---

## What the dashboard shows

| Section | Question it answers | Method |
|---|---|---|
| **Overview** | How busy is the system, and how is that trending? | Daily trips with a 7-day average, member vs casual share |
| **Problem stations** | Which stations are empty or full most often, and at which rush hour? | Snapshots of all 2,500+ stations every 30 minutes; share of snapshots empty/full (published once a full week is collected) |
| **Four kinds of station** | Which stations behave alike? | k-means on each station's weekday hourly pattern of departures and arrivals |
| **What drives demand** | How much do rain, cold and weekends cut ridership? Do members ride differently from casual riders? | OLS on log(trips) with robust (HC3) errors; Welch t-test and Mann-Whitney U |
| **Forecast** | How many trips tomorrow, overall and per station? | Gradient boosting vs ridge regression, picked on a validation window and scored (WAPE) against a seasonal-naive baseline |
| **Rebalancing plan** | Where should bikes go before the AM and PM peaks, and how many van trips is that? | Net-flow targets per station, then greedy nearest-neighbour pairing of surplus and deficit stations (≤ 4 km), 20 bikes per van |
| **How it's built** | Can I trust the numbers? | Data-quality table (rows dropped and why), dbt tests, link to the data model docs |

## Architecture

```mermaid
flowchart LR
  A[Citi Bike GBFS<br/>live station feed] -->|every 30 min| P1[snapshot_status.py]
  B[Citi Bike trip history<br/>public S3, monthly zips] -->|daily| P2[ingest_trips.py]
  C[NOAA daily weather] -->|daily| P3[ingest_weather.py]
  P1 & P2 & P3 --> D[(Parquet files<br/>data branch)]
  D --> E[dbt + DuckDB<br/>staging → intermediate → marts<br/>41 tests]
  E --> F[analysis/run_analysis.py<br/>statsmodels · scipy · scikit-learn]
  F --> G[JSON]
  G --> H[Static site<br/>Vite · Observable Plot · Leaflet]
  H --> I[GitHub Pages]
```

**Why this design:** everything runs free on GitHub Actions and GitHub Pages. The site is static, so it never sleeps or cold-starts when a recruiter opens the link. Raw monthly trip files (millions of rows) are reduced to small daily and hourly aggregates during ingest, so the warehouse rebuilds in seconds. The collected data lives on a separate `data` branch that is replaced on each update, so the repository doesn't grow with every snapshot.

## Tech stack

- **Ingestion:** Python, `requests`, DuckDB SQL over raw CSVs inside zip files, Parquet
- **Warehouse:** dbt-core + dbt-duckdb, a star schema (`dim_station`, `fct_station_day`, `fct_station_status`, …), generic and singular tests, a source freshness check, and auto-generated docs
- **Analysis:** pandas, statsmodels (OLS, HC3), scipy (hypothesis tests), scikit-learn (k-means, HistGradientBoosting, RidgeCV)
- **Front end:** Vite, Observable Plot, Leaflet, light and dark mode, colour-blind-checked palette
- **Automation:** GitHub Actions (30-minute collector, hourly rebuild, daily ingest) and GitHub Pages

## Data model (dbt)

| Layer | Models |
|---|---|
| **Staging** (views over Parquet) | `stg_trip_station_day`, `stg_trip_system_hour`, `stg_trip_station_profile`, `stg_trip_od_top`, `stg_trip_rider_day`, `stg_trip_quality`, `stg_trip_stations`, `stg_station_information`, `stg_station_status`, `stg_weather_daily` |
| **Intermediate** | `int_stations_unified` (matches stations across trip files and the live feed), `int_station_weekday_profile` |
| **Marts** | `dim_station`: one row per station with a behaviour type<br>`fct_station_day`: daily departures, arrivals and net flow, with weather<br>`fct_system_day`: system totals with a 7-day average<br>`fct_station_status`: live snapshots with `is_empty` / `is_full`<br>`mart_station_reliability`: share of time empty or full, ranked<br>`mart_station_needs`: bikes to deliver (+) or remove (−) before each peak<br>`mart_hourly_profile`, `mart_top_routes`, `mart_data_quality` |

Tests cover unique keys, non-null keys, accepted values, relationships between facts and stations, non-negative counts, bikes within dock capacity, and that every station has AM and PM peak targets. The full lineage graph is on the dashboard under **How it's built → Data model documentation**.

## Data cleaning rules

Rows dropped from the trip files, with counts reported per month on the dashboard:

- duration under 1 minute or over 24 hours
- missing start station
- start time outside the file's month (late uploads)
- duplicate `ride_id`

Jersey City/Hoboken files are tagged by source file. Station keys use the short id shared by the trip files and the live feed.

Issues found by the tests on the real data, and how they're handled:

- Some trip rows drop the trailing zero from station ids (`5980.1` instead of `5980.10`), which split one station into two. Ids are normalized in one dbt macro (`station_key`).
- Some stations only ever appear as trip end points, so the station dimension is built from every source, not just trip starts.
- The live feed lists 26 closed or temporary stations with 0 docks. Their capacity is treated as unknown, and stations reporting no bikes and no docks count as offline, not as "empty and full".

## How it runs

Citi Bike publishes each month's trip file a few weeks after the month ends, so trip history runs about one month behind. Live station status is current to within 30 minutes.

| Workflow | Schedule | What it does |
|---|---|---|
| `snapshot.yml` | runs continuously | Snapshot of every station every 30 minutes → save to `data` branch → start a rebuild every hour. Each run lasts about 5.5 hours, then starts the next one (GitHub's scheduler alone is too unreliable for frequent jobs) |
| `update.yml` | hourly (from the collector), on every push, daily backup | `dbt build` (with tests) → analysis → build the site → deploy to Pages |
| `ingest.yml` | daily, or manually | Load any newly published monthly trip files (keeps the latest 12 months) and NOAA weather → save to `data` branch → trigger `update.yml` |

If a dbt test fails, the deploy stops and the last good version stays live.

## Run it locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Option A: real data (downloads about 12 months of trip files, roughly 30–60 min)
python pipeline/snapshot_status.py
./run_pipeline.sh --ingest

# Option B: offline sample data in the same file formats (about 1 min)
python tests/make_sample_data.py /tmp/cb_sample
python tests/make_sample_data.py /tmp/cb_sample status 2026-10-15T08:00:00
export TRIPS_BUCKET=/tmp/cb_sample/tripdata NOAA_URL=/tmp/cb_sample/noaa.json \
       GBFS_ROOT=/tmp/cb_sample/gbfs/gbfs.json SNAPSHOT_DAYS=9999 SAMPLE_DATA=1
python pipeline/snapshot_status.py && ./run_pipeline.sh --ingest

cd site && npm install && npm run dev      # open http://localhost:5173
```

## Repository layout

```
pipeline/     ingestion scripts (live status, trip history, weather)
warehouse/    dbt project: models, tests, macros
analysis/     statistics, forecasting, clustering, rebalancing → JSON
site/         dashboard (Vite + Observable Plot + Leaflet)
tests/        sample-data generator for offline runs
scripts/      data-branch helper used by the workflows
.github/      scheduled workflows
```

## Limitations

- The live feed is sampled every 30 minutes, so shorter empty spells can be missed.
- Rebalancing targets come from average weekday net flow. They don't model real truck routes, traffic or crew shifts.
- Weather is one daily reading for the whole city (Central Park, plus Newark for New Jersey).

---

Data: [Citi Bike System Data](https://citibikenyc.com/system-data) (Lyft) and [NOAA NCEI](https://www.ncei.noaa.gov/). This project isn't affiliated with Citi Bike.
Built by [Krishna Patel](https://www.linkedin.com/in/krishnapatel711/).
