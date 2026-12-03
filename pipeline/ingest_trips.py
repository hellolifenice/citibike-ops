"""Download Citi Bike monthly trip files (NYC + Jersey City) and aggregate them with DuckDB.

Raw files are ~4-5 million trips per month, far too big to keep in a repo, so each month is
reduced to compact Parquet tables that keep everything the analysis needs:

  data/trips/station_day/month=YYYY-MM.parquet      departures/arrivals per station per day
  data/trips/station_profile/month=YYYY-MM.parquet  avg hourly departures/arrivals (weekday vs weekend)
  data/trips/system_hour/month=YYYY-MM.parquet      whole-system trips per hour (for forecasting/weather)
  data/trips/od_top/month=YYYY-MM.parquet           top 500 origin->destination station pairs
  data/trips/stations/month=YYYY-MM.parquet         station names + coordinates seen in trips
  data/trips/quality/month=YYYY-MM.parquet          data-quality counts (nulls, negative / >24h trips)
  data/trips/rider_day/month=YYYY-MM.parquet        trips + trip-length stats per day, member/casual, e-bike/classic

Idempotent: months already aggregated are skipped. Usage:
  python pipeline/ingest_trips.py            # newest MONTHS_TO_KEEP months
  python pipeline/ingest_trips.py 2025-10    # one specific month
"""
from __future__ import annotations

import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import duckdb
import requests

from config import DATA, HEADERS, MONTHS_TO_KEEP, TRIPS_BUCKET

OUT = DATA / "trips"
TABLES = ["station_day", "station_profile", "system_hour", "od_top", "stations", "quality", "rider_day"]


# --------------------------------------------------------------------------- discovery
def list_bucket() -> list[str]:
    """All object keys in the trip bucket (S3 XML listing, or a local folder when testing)."""
    if Path(TRIPS_BUCKET).is_dir():
        return sorted(p.name for p in Path(TRIPS_BUCKET).iterdir())
    try:
        return _list_s3()
    except Exception as e:  # noqa: BLE001 — listing blocked: probe the usual file names instead
        print(f"bucket listing failed ({e}); probing expected file names")
        import datetime as dt
        keys, d = [], dt.date.today().replace(day=1)
        for _ in range(MONTHS_TO_KEEP + 3):
            d = (d - dt.timedelta(days=1)).replace(day=1)
            for k in (f"{d:%Y%m}-citibike-tripdata.zip", f"JC-{d:%Y%m}-citibike-tripdata.csv.zip",
                      f"{d:%Y}-citibike-tripdata.zip"):
                if k not in keys and requests.head(f"{TRIPS_BUCKET}/{k}", headers=HEADERS, timeout=30).ok:
                    keys.append(k)
        return keys


def _list_s3() -> list[str]:
    keys, token = [], None
    while True:
        url = TRIPS_BUCKET + "/?list-type=2" + (f"&continuation-token={requests.utils.quote(token)}" if token else "")
        r = requests.get(url, headers=HEADERS, timeout=60)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        ns = {"s3": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
        find = (lambda e, t: e.findall(f"s3:{t}", ns)) if ns else (lambda e, t: e.findall(t))
        keys += [c.find("s3:Key", ns).text if ns else c.find("Key").text for c in find(root, "Contents")]
        trunc = root.find("s3:IsTruncated", ns) if ns else root.find("IsTruncated")
        if trunc is None or trunc.text != "true":
            break
        nxt = root.find("s3:NextContinuationToken", ns) if ns else root.find("NextContinuationToken")
        token = nxt.text
    return keys


def files_by_month(keys: list[str]) -> dict[str, list[str]]:
    """{'2025-10': ['202510-citibike-tripdata.zip', 'JC-202510-citibike-tripdata.csv.zip'], ...}
    Older NYC months are sometimes re-published inside one yearly zip ('2025-citibike-tripdata.zip');
    those are listed as 'YEARLY:2025-citibike-tripdata.zip' for every month of that year."""
    months: dict[str, list[str]] = {}
    for k in keys:
        m = re.match(r"^(?:JC-)?(\d{4})(\d{2})-citibike-tripdata(?:_\d+)?(?:\.csv)?\.zip$", k)
        if m:
            months.setdefault(f"{m[1]}-{m[2]}", []).append(k)
    for k in keys:
        y = re.match(r"^(\d{4})-citibike-tripdata\.zip$", k)
        if y:
            for mm in range(1, 13):
                month = f"{y[1]}-{mm:02d}"
                nyc_monthly = [f for f in months.get(month, []) if not f.startswith("JC-")]
                if not nyc_monthly:
                    months.setdefault(month, []).append("YEARLY:" + k)
    return dict(sorted(months.items()))


# --------------------------------------------------------------------------- download
def download(key: str, dest: Path) -> Path:
    if Path(TRIPS_BUCKET).is_dir():
        return Path(TRIPS_BUCKET) / key
    target = dest / key
    if target.exists():                      # yearly zips are reused across months
        return target
    with requests.get(f"{TRIPS_BUCKET}/{key}", headers=HEADERS, stream=True, timeout=600) as r:
        r.raise_for_status()
        with open(target, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return target


def fetch(key: str, workdir: Path, cache: Path, month: str) -> list[Path]:
    """Download one zip and extract its CSVs (zips can contain nested zips/folders).
    For a yearly archive, only the members for `month` are extracted."""
    yearly = key.startswith("YEARLY:")
    key = key.removeprefix("YEARLY:")
    zpath = download(key, cache if yearly else workdir)
    csvs: list[Path] = []
    _extract(zpath, workdir / (key + "_x"), csvs, month.replace("-", "") if yearly else None)
    if not yearly and not Path(TRIPS_BUCKET).is_dir():
        zpath.unlink(missing_ok=True)
    return csvs


def _extract(zpath: Path, dest: Path, out: list[Path], only: str | None = None) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():
            if name.startswith("__MACOSX") or name.endswith("/"):
                continue
            if only and only not in name and not name.endswith(".zip"):
                continue
            if only and name.endswith(".zip") and only not in name:
                continue
            p = Path(z.extract(name, dest))
            if p.suffix == ".zip":
                _extract(p, dest / (p.stem + "_x"), out)
            elif p.suffix == ".csv":
                out.append(p)


# --------------------------------------------------------------------------- aggregate
def aggregate(month: str, csvs: list[Path], jc_csvs: set[Path]) -> None:
    con = duckdb.connect()
    files = [str(p) for p in csvs]
    jc = {str(p) for p in jc_csvs}
    con.execute(f"""
        create table raw as
        select *, filename in ({",".join(repr(f) for f in jc) or "''"}) as is_jc_file
        from read_csv({files}, header=true, all_varchar=true, union_by_name=true, filename=true)
    """)
    con.execute("""
        create table t as
        select
            ride_id,
            lower(rideable_type)                                   as rideable_type,
            try_cast(started_at as timestamp)                      as started_at,
            try_cast(ended_at   as timestamp)                      as ended_at,
            nullif(trim(start_station_id), '')                     as start_id,
            nullif(trim(start_station_name), '')                   as start_name,
            nullif(trim(end_station_id), '')                       as end_id,
            nullif(trim(end_station_name), '')                     as end_name,
            try_cast(start_lat as double) as start_lat, try_cast(start_lng as double) as start_lng,
            try_cast(end_lat   as double) as end_lat,   try_cast(end_lng   as double) as end_lng,
            lower(member_casual)                                   as member_type,
            date_diff('second', try_cast(started_at as timestamp), try_cast(ended_at as timestamp)) / 60.0 as duration_min,
            is_jc_file
        from raw
    """)
    m0 = f"{month}-01"
    # Data-quality counts are computed on ALL rows, before any filtering.
    q = con.execute(f"""
        select '{month}' as month,
               count(*)                                                as rows_total,
               count(*) filter (where started_at is null or ended_at is null) as bad_timestamps,
               count(*) filter (where start_id is null)                as missing_start_station,
               count(*) filter (where end_id is null)                  as missing_end_station,
               count(*) filter (where duration_min < 1)                as under_1_min,
               count(*) filter (where duration_min > 1440)             as over_24h,
               count(*) - count(distinct ride_id)                      as duplicate_ride_ids
        from t
    """).df()
    # Clean trips: valid times inside the month, 1 min .. 24 h, known start station.
    con.execute(f"""
        create table c as
        select distinct on (ride_id) * from t
        where started_at >= date '{m0}' and started_at < date '{m0}' + interval 1 month
          and duration_min between 1 and 1440 and start_id is not null
    """)
    q["rows_clean"] = con.execute("select count(*) from c").fetchone()[0]

    res = {
        "quality": q,
        "station_day": con.execute("""
            with dep as (
                select start_id as station_id, cast(started_at as date) as day,
                       count(*) as departures,
                       count(*) filter (where member_type = 'member') as member_departures,
                       count(*) filter (where rideable_type like '%electric%') as ebike_departures,
                       avg(duration_min) as avg_duration_min
                from c group by 1, 2),
            arr as (
                select end_id as station_id, cast(ended_at as date) as day, count(*) as arrivals
                from c where end_id is not null group by 1, 2)
            select coalesce(dep.station_id, arr.station_id) as station_id,
                   coalesce(dep.day, arr.day)               as day,
                   coalesce(departures, 0)  as departures,
                   coalesce(arrivals, 0)    as arrivals,
                   coalesce(member_departures, 0) as member_departures,
                   coalesce(ebike_departures, 0)  as ebike_departures,
                   avg_duration_min
            from dep full join arr using (station_id, day)
        """).df(),
        "station_profile": con.execute("""
            with ev as (
                select start_id as station_id, started_at as ts, 1 as dep, 0 as arr from c
                union all
                select end_id, ended_at, 0, 1 from c where end_id is not null),
            days as (
                select isodow(d) in (6, 7) as is_weekend, count(*) as n_days
                from (select distinct cast(started_at as date) as d from c) group by 1)
            select station_id, isodow(ts) in (6, 7) as is_weekend, hour(ts) as hour,
                   sum(dep) / any_value(n_days) as avg_departures,
                   sum(arr) / any_value(n_days) as avg_arrivals
            from ev join days on (isodow(ts) in (6, 7)) = days.is_weekend
            group by 1, 2, 3
        """).df(),
        "system_hour": con.execute("""
            select date_trunc('hour', started_at) as hour_ts, count(*) as trips,
                   count(*) filter (where member_type = 'member') as member_trips,
                   avg(duration_min) as avg_duration_min,
                   count(*) filter (where is_jc_file) as jc_trips
            from c group by 1
        """).df(),
        "rider_day": con.execute("""
            select cast(started_at as date) as day, member_type,
                   case when rideable_type like '%electric%' then 'e-bike' else 'classic' end as bike_type,
                   count(*) as trips,
                   avg(duration_min) as avg_duration_min,
                   median(duration_min) as median_duration_min,
                   quantile_cont(duration_min, 0.9) as p90_duration_min,
                   count(*) filter (where duration_min < 10) as trips_under_10,
                   count(*) filter (where duration_min >= 10 and duration_min < 20) as trips_10_20,
                   count(*) filter (where duration_min >= 20 and duration_min < 30) as trips_20_30,
                   count(*) filter (where duration_min >= 30 and duration_min < 45) as trips_30_45,
                   count(*) filter (where duration_min >= 45) as trips_45_plus
            from c group by 1, 2, 3
        """).df(),
        "od_top": con.execute("""
            select start_id, end_id, count(*) as trips, median(duration_min) as median_duration_min
            from c where end_id is not null group by 1, 2 order by trips desc limit 500
        """).df(),
        "stations": con.execute("""
            select start_id as station_id, mode(start_name) as name,
                   median(start_lat) as lat, median(start_lng) as lon,
                   bool_or(is_jc_file) as seen_in_jc_file, count(*) as departures
            from c group by 1
        """).df(),
    }
    for name, df in res.items():
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        df.to_parquet(d / f"month={month}.parquet", index=False)
    print(f"{month}: {q['rows_total'][0]:,} rows -> {q['rows_clean'][0]:,} clean trips, "
          f"{res['stations'].shape[0]:,} stations")


def done(month: str) -> bool:
    return all((OUT / t / f"month={month}.parquet").exists() for t in TABLES)


CACHE = Path(tempfile.gettempdir()) / "citibike_yearly_cache"


def main(argv: list[str]) -> None:
    CACHE.mkdir(exist_ok=True)
    months = files_by_month(list_bucket())
    wanted = argv[1:] or list(months)[-MONTHS_TO_KEEP:]
    for month in wanted:
        if month not in months:
            print(f"{month}: no files published yet")
            continue
        if done(month):
            print(f"{month}: already aggregated, skipping")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            csvs, jc = [], set()
            for key in months[month]:
                got = fetch(key, Path(tmp), CACHE, month)
                csvs += got
                if key.startswith("JC-"):
                    jc.update(got)
            if csvs:
                aggregate(month, csvs, jc)
    # retention: drop months that fell out of the window
    keep = set(list(months)[-MONTHS_TO_KEEP:]) | set(argv[1:])
    for t in TABLES:
        for f in (OUT / t).glob("month=*.parquet"):
            if f.stem.split("=")[1] not in keep:
                f.unlink()


if __name__ == "__main__":
    main(sys.argv)
