"""Generate FAKE sample inputs in Citi Bike's / NOAA's exact file formats, for offline testing.

Never used for the live site — the real pipeline downloads real data. Usage:
  python tests/make_sample_data.py /tmp/sample      # then point the pipeline at it, see tests/run_offline.sh
"""
import csv
import datetime as dt
import io
import json
import math
import random
import sys
import zipfile
from pathlib import Path

random.seed(7)
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/citibike_sample")
MONTHS = ["2026-08", "2026-09", "2026-10"]
TRIPS_PER_DAY = 2500

# ---- stations: business core (Midtown/FiDi), residential ring, Jersey City / Hoboken ----
stations = []
for i in range(260):
    jc = i >= 220
    if jc:
        lat, lon = 40.715 + random.uniform(-0.03, 0.04), -74.045 + random.uniform(-0.02, 0.015)
        kind = "residential" if random.random() < 0.7 else "business"
    else:
        lat, lon = 40.70 + random.uniform(0, 0.10), -73.99 + random.uniform(-0.02, 0.04)
        kind = "business" if (40.745 < lat < 40.765 or lat < 40.712) and random.random() < 0.7 else "residential"
    if random.random() < 0.08:
        kind = "leisure"
    stations.append(dict(id=f"{'JC' if jc else 'NY'}{1000 + i}", sid=f"st-{i:04d}",
                         name=f"{'JC' if jc else 'NYC'} Sample St & Ave {i}", lat=round(lat, 6), lon=round(lon, 6),
                         capacity=random.choice([19, 23, 27, 31, 39, 47]), kind=kind, jc=jc))
by_kind = {k: [s for s in stations if s["kind"] == k] for k in ("business", "residential", "leisure")}

# ---- weather: daily, with rainy days ------------------------------------------------------
weather = {}
d = dt.date(2026, 8, 1)
while d <= dt.date(2026, 11, 30):
    season = 82 - (d - dt.date(2026, 8, 1)).days * 0.22
    tmax = round(season + random.gauss(0, 5), 1)
    rain = round(random.choice([0] * 6 + [0.05, 0.2, 0.6, 1.4]) * random.random() * 1.5, 2)
    weather[d] = dict(tmax=tmax, tmin=round(tmax - random.uniform(10, 18), 1), prcp=rain, snow=0.0, awnd=round(random.uniform(3, 15), 1))
    d += dt.timedelta(days=1)


def hour_weight(h, weekend):
    if weekend:
        return math.exp(-((h - 14) ** 2) / 18)
    return 0.15 + 1.6 * math.exp(-((h - 8.3) ** 2) / 2) + 1.4 * math.exp(-((h - 17.8) ** 2) / 3) + 0.4 * math.exp(-((h - 13) ** 2) / 8)


def pick(pool):
    return random.choice(pool)


def make_month(month: str) -> tuple[list, list]:
    y, m = map(int, month.split("-"))
    day = dt.date(y, m, 1)
    rows_nyc, rows_jc = [], []
    hours = list(range(24))
    while day.month == m:
        wkend = day.weekday() >= 5
        w = weather[day]
        n = TRIPS_PER_DAY * (0.75 if wkend else 1.0) * max(0.25, 1 - 0.45 * min(w["prcp"], 1.5)) * (0.6 + w["tmax"] / 200)
        weights = [hour_weight(h, wkend) for h in hours]
        for _ in range(int(n)):
            h = random.choices(hours, weights)[0]
            morning, evening = 6 <= h <= 10, 16 <= h <= 20
            if not wkend and morning:
                a, b = pick(by_kind["residential"]), pick(by_kind["business"])
            elif not wkend and evening:
                a, b = pick(by_kind["business"]), pick(by_kind["residential"])
            else:
                a, b = pick(stations), pick(by_kind["leisure"] + stations)
            dist = math.hypot((a["lat"] - b["lat"]) * 111, (a["lon"] - b["lon"]) * 84)
            member = random.random() < (0.85 if not wkend else 0.62)
            dur = max(1.5, random.gauss(dist * (4.2 if member else 5.5) + 3, 3)) * (1.0 if member else 1.35)
            start = dt.datetime(day.year, day.month, day.day, h, random.randint(0, 59), random.randint(0, 59))
            end = start + dt.timedelta(minutes=dur)
            ebike = random.random() < 0.6
            row = dict(ride_id=f"{random.getrandbits(64):016X}", rideable_type="electric_bike" if ebike else "classic_bike",
                       started_at=start.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], ended_at=end.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                       start_station_name=a["name"], start_station_id=a["id"], end_station_name=b["name"], end_station_id=b["id"],
                       start_lat=a["lat"], start_lng=a["lon"], end_lat=b["lat"], end_lng=b["lon"],
                       member_casual="member" if member else "casual")
            if random.random() < 0.004:      # dirty rows, like the real files
                row["end_station_id"] = row["end_station_name"] = ""
            if random.random() < 0.002:
                row["ended_at"] = row["started_at"]
            (rows_jc if a["jc"] else rows_nyc).append(row)
        day += dt.timedelta(days=1)
    return rows_nyc, rows_jc


def write_zip(path: Path, inner_name: str, rows: list) -> None:
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    wr.writeheader()
    wr.writerows(rows)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(inner_name, buf.getvalue())


def main():
    trips = OUT / "tripdata"
    trips.mkdir(parents=True, exist_ok=True)
    for month in MONTHS:
        nyc, jc = make_month(month)
        ym = month.replace("-", "")
        write_zip(trips / f"{ym}-citibike-tripdata.zip", f"{ym}-citibike-tripdata_1.csv", nyc)
        write_zip(trips / f"JC-{ym}-citibike-tripdata.csv.zip", f"JC-{ym}-citibike-tripdata.csv", jc)
        print(month, len(nyc), "NYC +", len(jc), "JC trips")

    # NOAA format
    rows = []
    for st in ["USW00094728", "USW00014734"]:
        for d, w in weather.items():
            rows.append(dict(DATE=d.isoformat(), STATION=st, TMAX=str(w["tmax"]), TMIN=str(w["tmin"]),
                             PRCP=str(w["prcp"]), SNOW="0.0", AWND=str(w["awnd"])))
    (OUT / "noaa.json").write_text(json.dumps(rows))

    # GBFS format: discovery + station_information + system_regions (+ status written per snapshot)
    g = OUT / "gbfs"
    g.mkdir(exist_ok=True)
    feeds = {"data": {"en": {"feeds": [{"name": n, "url": str(g / f"{n}.json")} for n in
                                       ("station_information", "station_status", "system_regions")]}}}
    (g / "gbfs.json").write_text(json.dumps(feeds))
    (g / "system_regions.json").write_text(json.dumps({"data": {"regions": [
        {"region_id": "71", "name": "NYC District"}, {"region_id": "70", "name": "JC District"}]}}))
    (g / "station_information.json").write_text(json.dumps({"data": {"stations": [
        dict(station_id=s["sid"], short_name=s["id"], name=s["name"], lat=s["lat"], lon=s["lon"],
             capacity=s["capacity"], region_id="70" if s["jc"] else "71") for s in stations]}}))
    (OUT / "stations_meta.json").write_text(json.dumps(stations))
    print("sample written to", OUT)


def write_status(ts: dt.datetime):
    """One GBFS station_status file at time ts (business stations drain in the evening, fill in the morning)."""
    st = json.loads((OUT / "stations_meta.json").read_text())
    h = ts.hour + ts.minute / 60
    out = []
    for s in st:
        cap = s["capacity"]
        if s["kind"] == "business":
            fill = 0.85 if 9 <= h <= 16 else (0.15 if h >= 19 or h <= 6 else 0.5)
        elif s["kind"] == "residential":
            fill = 0.10 if 9 <= h <= 16 else (0.8 if h >= 19 or h <= 6 else 0.45)
        else:
            fill = 0.5
        bikes = max(0, min(cap, round(cap * fill + random.gauss(0, cap * 0.12))))
        if random.random() < 0.05:
            bikes = random.choice([0, cap])
        disabled = 1 if random.random() < 0.03 else 0
        out.append(dict(station_id=s["sid"], num_bikes_available=bikes, num_ebikes_available=round(bikes * 0.4),
                        num_docks_available=cap - bikes - disabled, num_bikes_disabled=disabled, num_docks_disabled=0,
                        is_renting=1, is_returning=1, last_reported=int(ts.timestamp())))
    (OUT / "gbfs" / "station_status.json").write_text(json.dumps({"last_updated": int(ts.timestamp()), "data": {"stations": out}}))


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[2] == "status":
        write_status(dt.datetime.fromisoformat(sys.argv[3]))
    else:
        main()
