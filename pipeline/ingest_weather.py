"""Daily weather for Central Park (NYC) and Newark (NJ) from NOAA — no API key needed.
Writes data/weather/daily.parquet covering the same window as the trip data."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd
import requests

from config import DATA, HEADERS, MONTHS_TO_KEEP, NOAA_URL, WEATHER_STATIONS


def main() -> None:
    end = dt.date.today()
    start = (end.replace(day=1) - dt.timedelta(days=31 * (MONTHS_TO_KEEP + 1))).replace(day=1)
    if Path(NOAA_URL).exists():
        rows = json.loads(Path(NOAA_URL).read_text())
    else:
        r = requests.get(NOAA_URL, headers=HEADERS, timeout=120, params={
            "dataset": "daily-summaries", "stations": ",".join(WEATHER_STATIONS),
            "startDate": start.isoformat(), "endDate": end.isoformat(),
            "dataTypes": "TMAX,TMIN,PRCP,SNOW,AWND", "units": "standard", "format": "json"})
        r.raise_for_status()
        rows = r.json()
    df = pd.DataFrame(rows)
    df["day"] = pd.to_datetime(df["DATE"]).dt.date
    for c in ["TMAX", "TMIN", "PRCP", "SNOW", "AWND"]:
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    df["station_name"] = df["STATION"].map(WEATHER_STATIONS)
    out = df.rename(columns={"STATION": "weather_station", "TMAX": "tmax_f", "TMIN": "tmin_f",
                             "PRCP": "precip_in", "SNOW": "snow_in", "AWND": "wind_mph"})
    out = out[["weather_station", "station_name", "day", "tmax_f", "tmin_f", "precip_in", "snow_in", "wind_mph"]]
    (DATA / "weather").mkdir(parents=True, exist_ok=True)
    out.to_parquet(DATA / "weather" / "daily.parquet", index=False)
    print(f"weather: {len(out)} station-days {out['day'].min()} .. {out['day'].max()}")


if __name__ == "__main__":
    main()
