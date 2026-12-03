"""Take one snapshot of every Citi Bike station's live status (bikes, e-bikes, open docks).

Run on a schedule (hourly in GitHub Actions). Each run appends rows to
data/status/date=YYYY-MM-DD.parquet and refreshes data/stations/station_information.parquet.
Snapshots older than SNAPSHOT_DAYS_TO_KEEP are deleted so the repo stays small.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd
import requests

from config import DATA, GBFS_ROOT, HEADERS, SNAPSHOT_DAYS_TO_KEEP


def _get_json(url: str) -> dict:
    if url.startswith("file://") or Path(url).exists():
        return json.loads(Path(url.replace("file://", "")).read_text())
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def feed_urls(root: str) -> dict[str, str]:
    feeds = _get_json(root)["data"]
    lang = "en" if "en" in feeds else next(iter(feeds))
    return {f["name"]: f["url"] for f in feeds[lang]["feeds"]}


def main() -> None:
    urls = feed_urls(GBFS_ROOT)
    info = pd.DataFrame(_get_json(urls["station_information"])["data"]["stations"])
    status_json = _get_json(urls["station_status"])
    status = pd.DataFrame(status_json["data"]["stations"])
    regions = {}
    if "system_regions" in urls:
        regions = {r["region_id"]: r["name"] for r in _get_json(urls["system_regions"])["data"]["regions"]}

    # ---- station dimension (latest) ----------------------------------------------------
    keep = [c for c in ["station_id", "short_name", "name", "lat", "lon", "capacity", "region_id"] if c in info]
    info = info[keep].copy()
    info["region_name"] = info.get("region_id", pd.Series(dtype=str)).map(regions).fillna("")
    info["city"] = info.apply(_city, axis=1)
    out = DATA / "stations"
    out.mkdir(parents=True, exist_ok=True)
    info.to_parquet(out / "station_information.parquet", index=False)

    # ---- status snapshot --------------------------------------------------------------
    taken_at = dt.datetime.fromtimestamp(status_json.get("last_updated", dt.datetime.now().timestamp()), dt.timezone.utc)
    cols = ["station_id", "num_bikes_available", "num_ebikes_available", "num_docks_available",
            "num_bikes_disabled", "num_docks_disabled", "is_renting", "is_returning", "last_reported"]
    snap = status[[c for c in cols if c in status]].copy()
    for c in cols:
        if c not in snap:
            snap[c] = 0
    snap["snapshot_at"] = pd.Timestamp(taken_at).tz_convert("America/New_York").tz_localize(None)
    snap["is_renting"] = snap["is_renting"].astype(int)
    snap["is_returning"] = snap["is_returning"].astype(int)

    sdir = DATA / "status"
    sdir.mkdir(parents=True, exist_ok=True)
    day_file = sdir / f"date={snap['snapshot_at'].iloc[0]:%Y-%m-%d}.parquet"
    if day_file.exists():
        old = pd.read_parquet(day_file)
        snap = pd.concat([old, snap]).drop_duplicates(["station_id", "snapshot_at"])
    snap.to_parquet(day_file, index=False)

    # ---- retention --------------------------------------------------------------------
    cutoff = dt.date.today() - dt.timedelta(days=SNAPSHOT_DAYS_TO_KEEP)
    for f in sdir.glob("date=*.parquet"):
        if dt.date.fromisoformat(f.stem.split("=")[1]) < cutoff:
            f.unlink()

    print(f"snapshot {snap['snapshot_at'].iloc[-1]}: {len(status)} stations, "
          f"{(status.get('num_bikes_available', 0) == 0).sum()} empty")


def _city(row) -> str:
    region = str(row.get("region_name", "")).lower()
    if "jc" in region or "jersey" in region or "hoboken" in region:
        return "Jersey City / Hoboken"
    if "nyc" in region or "new york" in region:
        return "New York City"
    # No region: fall back on coordinates. New Jersey is west of the Hudson, but Bay Ridge
    # (Brooklyn) and Governors Island sit just as far west further south, so latitude matters too.
    try:
        lat, lon = float(row["lat"]), float(row["lon"])
    except (TypeError, ValueError, KeyError):
        return "New York City"
    in_nj = (lon < -74.02 and lat >= 40.70) or (lon < -74.03 and lat >= 40.66)
    return "Jersey City / Hoboken" if in_nj else "New York City"


if __name__ == "__main__":
    main()
