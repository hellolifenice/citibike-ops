"""Statistics, forecasting, segmentation and the rebalancing plan.

Reads the dbt marts from the DuckDB warehouse and writes small JSON files for the website
(site/src/data/*.json). Every number on the site comes from here, so the site always reflects the
latest data the pipeline collected.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats
from sklearn.cluster import KMeans
from sklearn.ensemble import HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parent.parent
DB = os.getenv("DUCKDB_PATH", str(ROOT / "warehouse" / "citibike.duckdb"))
OUT = ROOT / "site" / "public" / "data"
OUT.mkdir(parents=True, exist_ok=True)
MIN_SNAPSHOT_DAYS = 7  # empty/full ranking needs a full week of live snapshots
con = duckdb.connect(DB, read_only=True)
q = lambda sql: con.execute(sql).df()  # noqa: E731
TRUCK = 20  # bikes per van trip


def save(name: str, obj) -> None:
    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, list):
            return [clean(v) for v in o]
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating, float)):
            return None if (o is None or math.isnan(o) or math.isinf(o)) else round(float(o), 4)
        if isinstance(o, (pd.Timestamp,)):
            return o.isoformat()
        if hasattr(o, "isoformat"):
            return o.isoformat()
        if isinstance(o, np.bool_):
            return bool(o)
        return o
    (OUT / f"{name}.json").write_text(json.dumps(clean(obj), indent=1))


def records(df: pd.DataFrame) -> list[dict]:
    return df.to_dict(orient="records")


# ------------------------------------------------------------------ 1. overview + live status
def overview_and_live() -> dict:
    sysday = q("select * from marts.fct_system_day order by day")
    live = q("""
        with last as (select max(snapshot_at) as ts from marts.fct_station_status)
        select s.station_key, s.name, s.city, s.station_type, s.capacity, d.lat, d.lon,
               s.bikes_available, s.ebikes_available, s.docks_available, s.bikes_disabled, s.docks_disabled, s.is_empty, s.is_full, s.is_in_service, s.snapshot_at
        from marts.fct_station_status s join last on s.snapshot_at = last.ts
        left join marts.dim_station d using (station_key)
    """)
    riders = q("select member_type, bike_type, sum(trips) as trips from marts.fct_rider_day group by all")
    total = riders.trips.sum()
    ov = {
        "data_from": sysday.day.min(), "data_to": sysday.day.max(),
        "trips_in_window": int(sysday.trips.sum()),
        "avg_daily_trips": float(sysday.trips.mean()),
        "avg_weekday_trips": float(sysday[~sysday.is_weekend].trips.mean()),
        "avg_weekend_trips": float(sysday[sysday.is_weekend].trips.mean()),
        "member_share_pct": 100 * riders[riders.member_type == "member"].trips.sum() / total,
        "ebike_share_pct": 100 * riders[riders.bike_type == "e-bike"].trips.sum() / total,
        "nj_share_pct": 100 * sysday.jc_trips.sum() / sysday.trips.sum(),
        "stations_total": int(q("select count(*) from marts.dim_station").iloc[0, 0]),
        "stations_live": int(len(live)),
        "live_snapshot_at": live.snapshot_at.max() if len(live) else None,
        "live_empty_now": int(live.is_empty.sum()), "live_full_now": int(live.is_full.sum()),
        "live_offline_now": int((~live.is_in_service.astype(bool)).sum()),
        "live_bikes_available": int(live.bikes_available.sum()),
        "snapshots_collected": int(q("select count(distinct snapshot_at) from marts.fct_station_status").iloc[0, 0]),
        "busiest_day": records(sysday.nlargest(1, "trips")[["day", "trips", "tmax_f", "precip_in"]])[0],
        "is_sample_data": os.getenv("SAMPLE_DATA") == "1",
        "built_at": pd.Timestamp.now(tz="America/New_York").isoformat(),
    }
    save("overview", ov)
    save("live_status", records(live.drop(columns=["snapshot_at"])))
    save("daily", records(sysday[["day", "trips", "trips_7d_avg", "member_share_pct", "tmax_f", "precip_in", "is_weekend", "weekday"]]))
    save("hourly_profile", records(q("select * from marts.mart_hourly_profile")))
    return ov


# ------------------------------------------------------------------ 2. weather regression
def weather_effect() -> dict:
    d = q("select * from marts.fct_system_day where tmax_f is not null order by day")
    d["log_trips"] = np.log(d.trips)
    d["temp10"] = d.tmax_f / 10
    d["weekend"] = d.is_weekend.astype(int)
    m = smf.ols("log_trips ~ temp10 + I(temp10**2) + precip_in + weekend + C(weekday)", data=d).fit(cov_type="HC3")
    m_simple = smf.ols("log_trips ~ temp10 + precip_in + weekend", data=d).fit(cov_type="HC3")
    pct = lambda b: 100 * (math.exp(b) - 1)  # noqa: E731  log-model coefficient -> % change
    ci = m.conf_int().loc["precip_in"]
    rain = d.groupby("is_rainy").trips.mean()
    res = {
        "n_days": len(d), "r2": m.rsquared, "r2_simple": m_simple.rsquared,
        "rain_effect_pct_per_inch": pct(m.params["precip_in"]),
        "rain_effect_ci": [pct(ci[0]), pct(ci[1])], "rain_p_value": m.pvalues["precip_in"],
        "temp_effect_pct_per_10f_simple": pct(m_simple.params["temp10"]),
        "weekend_effect_pct": pct(m_simple.params["weekend"]),
        "avg_trips_rainy_day": float(rain.get(True, np.nan)), "avg_trips_dry_day": float(rain.get(False, np.nan)),
        "model": "OLS on log(daily trips): temperature (+ squared), precipitation, weekday dummies; robust (HC3) errors",
        "points": records(d[["day", "trips", "tmax_f", "precip_in", "is_weekend"]]),
    }
    save("weather_effect", res)
    return res


# ------------------------------------------------------------------ 3. member vs casual
def riders() -> dict:
    r = q("select * from marts.fct_rider_day")
    day = r.groupby(["day", "member_type", "is_weekend"]).apply(
        lambda g: pd.Series({"trips": g.trips.sum(), "avg_duration_min": np.average(g.avg_duration_min, weights=g.trips)}),
        include_groups=False).reset_index()
    mem, cas = day[day.member_type == "member"], day[day.member_type == "casual"]
    t = stats.ttest_ind(cas.avg_duration_min, mem.avg_duration_min, equal_var=False)
    u = stats.mannwhitneyu(cas.avg_duration_min, mem.avg_duration_min)
    share = day.pivot_table(index=["day", "is_weekend"], columns="member_type", values="trips").reset_index()
    share["casual_share"] = share.casual / (share.casual + share.member)
    t2 = stats.ttest_ind(share[share.is_weekend].casual_share, share[~share.is_weekend].casual_share, equal_var=False)
    bins = ["trips_under_10", "trips_10_20", "trips_20_30", "trips_30_45", "trips_45_plus"]
    hist = r.groupby("member_type")[bins].sum()
    hist = (hist.div(hist.sum(axis=1), axis=0) * 100).reset_index().melt("member_type", var_name="bucket", value_name="pct")
    hist["bucket"] = hist.bucket.map({"trips_under_10": "<10 min", "trips_10_20": "10-20", "trips_20_30": "20-30",
                                      "trips_30_45": "30-45", "trips_45_plus": "45+"})
    res = {
        "member_avg_duration": float(np.average(mem.avg_duration_min, weights=mem.trips)),
        "casual_avg_duration": float(np.average(cas.avg_duration_min, weights=cas.trips)),
        "duration_welch_t": t.statistic, "duration_p_value": t.pvalue, "duration_mannwhitney_p": u.pvalue,
        "casual_share_weekday_pct": 100 * share[~share.is_weekend].casual_share.mean(),
        "casual_share_weekend_pct": 100 * share[share.is_weekend].casual_share.mean(),
        "casual_share_p_value": t2.pvalue,
        "duration_histogram": records(hist),
        "ebike_share_by_rider": records(r.groupby(["member_type", "bike_type"]).trips.sum().reset_index()),
    }
    save("riders", res)
    return res


# ------------------------------------------------------------------ 4. forecasting (backtest)
def forecast() -> dict:
    d = q("select day, trips, tmax_f, precip_in, isodow(day) as dow from marts.fct_system_day order by day").set_index("day")
    d.index = pd.to_datetime(d.index)
    d["lag7"] = d.trips.shift(7)
    d["lag1"] = d.trips.shift(1)
    d["roll7"] = d.trips.shift(1).rolling(7).mean()
    d["doy"] = d.index.dayofyear
    d = d.dropna()
    feats = ["dow", "tmax_f", "precip_in", "lag7", "lag1", "roll7", "doy"]
    test_days = int(min(28, max(7, len(d) // 4)))
    train, test = d.iloc[:-test_days], d.iloc[-test_days:]
    wape = lambda y, p: float(np.abs(y - p).sum() / np.abs(y).sum() * 100)  # noqa: E731

    # Candidate models, chosen on a validation window carved from the END of the training data
    # (never on the test set), then refit on all training data.
    from sklearn.linear_model import RidgeCV
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    from sklearn.compose import make_column_transformer
    num = ["tmax_f", "precip_in", "lag7", "lag1", "roll7"]
    candidates = {
        "Gradient-boosted trees": lambda: HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_depth=4, random_state=0),
        "Ridge regression (weekday + weather + lags)": lambda: make_pipeline(
            make_column_transformer((OneHotEncoder(handle_unknown="ignore"), ["dow"]), (StandardScaler(), num)),
            RidgeCV(alphas=np.logspace(-2, 3, 20))),
    }
    val_days = int(min(14, max(7, len(train) // 5)))
    tr_in, val = train.iloc[:-val_days], train.iloc[-val_days:]
    val_scores = {n: wape(val.trips.values, f().fit(tr_in[feats], tr_in.trips).predict(val[feats])) for n, f in candidates.items()}
    best = min(val_scores, key=val_scores.get)
    model = candidates[best]().fit(train[feats], train.trips)
    pred = model.predict(test[feats])
    base = test.lag7.values  # seasonal naive: same weekday last week
    res = {
        "method": f"{best} on day-of-week, weather and recent ridership; picked from {len(candidates)} candidates on a "
                  f"{val_days}-day validation window; trained on {len(train)} days, tested on the last {test_days} days it never saw",
        "selected_model": best, "validation_wape_pct": val_scores,
        "baseline": "Seasonal naive: same weekday last week",
        "wape_model_pct": wape(test.trips.values, pred), "wape_baseline_pct": wape(test.trips.values, base),
        "test": [{"day": i.date(), "actual": int(a), "forecast": float(p), "baseline": float(b)}
                 for i, a, p, b in zip(test.index, test.trips, pred, base)],
    }
    res["improvement_pct"] = 100 * (res["wape_baseline_pct"] - res["wape_model_pct"]) / res["wape_baseline_pct"]

    # Station level: next-day departures for the 40 busiest stations, one pooled model.
    sd = q("""select station_key, day, departures, tmax_f, precip_in, isodow(day) as dow from marts.fct_station_day
              where station_key in (select station_key from marts.fct_station_day group by 1 order by sum(departures) desc limit 40)
              order by station_key, day""")
    sd["day"] = pd.to_datetime(sd.day)
    parts = []
    for key, g in sd.set_index("day").groupby("station_key"):
        g = g.asfreq("D")
        g["station_key"] = key
        g["departures"] = g["departures"].fillna(0)
        g["dow"] = g.index.dayofweek + 1
        parts.append(g)
    sd = pd.concat(parts)
    sd["lag7"] = sd.groupby("station_key").departures.shift(7)
    sd["roll7"] = sd.groupby("station_key").departures.transform(lambda s: s.shift(1).rolling(7).mean())
    sd["st_mean"] = sd.groupby("station_key").departures.transform("mean")
    sd = sd.dropna(subset=["lag7", "roll7", "tmax_f"])
    cut = sd.index.max() - pd.Timedelta(days=int(test_days))
    tr, te = sd[sd.index <= cut], sd[sd.index > cut]
    f2 = ["dow", "tmax_f", "precip_in", "lag7", "roll7", "st_mean"]
    m2 = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=0).fit(tr[f2], tr.departures)
    res["station_level"] = {"stations": 40, "wape_model_pct": wape(te.departures.values, m2.predict(te[f2])),
                            "wape_baseline_pct": wape(te.departures.values, te.lag7.values)}
    save("forecast", res)
    return res


# ------------------------------------------------------------------ 5. station segments (k-means)
def segments() -> dict:
    p = q("""select station_key, hour, avg_departures, avg_arrivals from intermediate.int_station_weekday_profile
             where not is_weekend""")
    dep = p.pivot_table(index="station_key", columns="hour", values="avg_departures", fill_value=0)
    arr = p.pivot_table(index="station_key", columns="hour", values="avg_arrivals", fill_value=0)
    tot = dep.sum(axis=1) + arr.sum(axis=1)
    keep = tot[tot >= 5].index
    X = pd.concat([dep.loc[keep].div(tot[keep], axis=0), arr.loc[keep].div(tot[keep], axis=0)], axis=1).values
    k = 4
    km = KMeans(n_clusters=k, n_init=20, random_state=0).fit(X)
    lab = pd.Series(km.labels_, index=keep)
    cent = km.cluster_centers_
    names = {}
    for c in range(k):
        d, a = cent[c][:24], cent[c][24:]
        am = a[7:11].sum() - d[7:11].sum()
        pm = a[16:20].sum() - d[16:20].sum()
        if am > 0.05 and pm < -0.05:
            names[c] = "Work hubs: fill AM, drain PM"
        elif am < -0.05 and pm > 0.05:
            names[c] = "Home areas: drain AM, fill PM"
        elif (d[11:16].sum() + a[11:16].sum()) > 0.35:
            names[c] = "Midday & leisure"
        else:
            names[c] = "All-day balanced"
    # de-duplicate names if two clusters share a label
    seen: dict[str, int] = {}
    for c in range(k):
        seen[names[c]] = seen.get(names[c], 0) + 1
        if seen[names[c]] > 1:
            names[c] += " (busier)" if cent[c].max() >= max(cent[o].max() for o in range(c) if names[o].startswith(names[c].split(" (")[0])) else " (quieter)"
    dim = q("select station_key, name, city, lat, lon, station_type from marts.dim_station").set_index("station_key")
    st = dim.loc[keep].assign(segment=lab.map(names)).reset_index()
    curves = [{"segment": names[c], "hour": h, "departures": cent[c][h], "arrivals": cent[c][24 + h]}
              for c in range(k) for h in range(24)]
    res = {"k": k, "method": "k-means on each station's weekday hourly share of departures and arrivals",
           "counts": records(st.segment.value_counts().rename_axis("segment").reset_index(name="stations")),
           "curves": curves, "stations": records(st[["station_key", "name", "city", "lat", "lon", "segment"]]),
           "agreement_with_rules_pct": None}
    save("segments", res)
    return res


# ------------------------------------------------------------------ 6. rebalancing plan
def haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def rebalancing() -> dict:
    needs = q("select * from marts.mart_station_needs where status in ('Needs bikes', 'Too many bikes')")
    plans = {}
    for peak, g in needs.groupby("peak"):
        give = [dict(r, left=-r["bikes_to_move"]) for r in records(g[g.bikes_to_move < 0])]
        take = [dict(r, left=r["bikes_to_move"]) for r in records(g[g.bikes_to_move > 0].sort_values("bikes_to_move", ascending=False))]
        moves = []
        for t in take:  # greedy: serve the biggest need from the nearest station with spare bikes
            while t["left"] > 0:
                cand = [s for s in give if s["left"] > 0]
                if not cand:
                    break
                s = min(cand, key=lambda s: haversine((s["lat"], s["lon"]), (t["lat"], t["lon"])))
                km_ = haversine((s["lat"], s["lon"]), (t["lat"], t["lon"]))
                if km_ > 4:  # too far to be worth it; send from the depot instead
                    break
                n = int(min(s["left"], t["left"]))
                moves.append({"from": s["name"], "to": t["name"], "bikes": n, "km": km_,
                              "from_lat": s["lat"], "from_lon": s["lon"], "to_lat": t["lat"], "to_lon": t["lon"]})
                s["left"] -= n
                t["left"] -= n
        unmet = int(sum(t["left"] for t in take))
        surplus = int(sum(s["left"] for s in give))
        bikes = sum(m["bikes"] for m in moves)
        plans[peak] = {
            "stations_needing_bikes": len(take), "stations_with_too_many": len(give),
            "bikes_moved_between_stations": bikes, "bikes_from_depot": unmet, "bikes_to_depot": surplus,
            "van_trips": math.ceil((bikes + unmet + surplus) / TRUCK), "station_km": sum(m["km"] for m in moves),
            "moves": sorted(moves, key=lambda m: -m["bikes"])[:40],
        }
    rel = q("select * from marts.mart_station_reliability order by problem_rank")
    top10 = rel.head(10)
    share_top10 = (top10.pct_time_unusable.sum() / rel.pct_time_unusable.sum() * 100) if rel.pct_time_unusable.sum() else 0
    res = {"plans": plans, "truck_capacity": TRUCK,
           "problem_stations": records(rel.head(25)[["name", "city", "station_type", "capacity", "pct_time_empty",
                                                     "pct_time_full", "pct_empty_am_peak", "pct_full_am_peak",
                                                     "pct_empty_pm_peak", "pct_full_pm_peak", "problem_rank"]]),
           "top10_share_of_unusable_time_pct": share_top10,
           "stations_unusable_over_20pct": int((rel.pct_time_unusable > 0.2).sum()),
           "stations_measured": len(rel),
           **q("""select count(distinct snapshot_at) as snapshots, count(distinct cast(snapshot_at as date)) as snapshot_days,
                         min(snapshot_at) as snapshots_since from marts.fct_station_status""").iloc[0].to_dict()}
    res["snapshots"] = int(res["snapshots"]); res["snapshot_days"] = int(res["snapshot_days"])
    res["snapshots_since"] = str(res["snapshots_since"])
    res["ranking_ready"] = res["snapshot_days"] >= MIN_SNAPSHOT_DAYS
    save("rebalancing", res)
    return res


# ------------------------------------------------------------------ 7. small tables
def tables() -> None:
    save("top_routes", records(q("select * from marts.mart_top_routes limit 25")))
    save("data_quality", records(q("select * from marts.mart_data_quality")))
    save("station_types", records(q("""select station_type, city, count(*) as stations,
                                              round(avg(avg_weekday_departures), 1) as avg_weekday_departures
                                       from marts.dim_station group by all order by stations desc""")))
    save("stations", records(q("""select station_key, name, city, lat, lon, capacity, station_type,
                                         avg_weekday_departures, am_peak_net_flow, pm_peak_net_flow
                                  from marts.dim_station where lat is not null""")))


def rain_sentence(we) -> str:
    """Worded from the estimate itself, so it stays true if the effect changes size or direction."""
    eff, p = we["rain_effect_pct_per_inch"], we.get("rain_p_value", 1.0)
    fit = f"(regression on {we['n_days']} days, R² = {we['r2']:.2f})"
    if p >= 0.05:
        return f"Rain shows no clear effect on daily ridership once temperature and day of week are accounted for {fit}."
    return f"Each inch of rain {'cuts' if eff < 0 else 'raises'} daily ridership by about {abs(eff):.0f}% {fit}."


def findings(ov, we, rd, fc, rb) -> None:
    f = [
        f"{ov['trips_in_window']:,} trips analysed across {ov['stations_total']:,} stations in NYC and Jersey City/Hoboken "
        f"({pd.Timestamp(ov['data_from']):%b %Y} – {pd.Timestamp(ov['data_to']):%b %Y}).",
        (f"The 10 worst stations account for {rb['top10_share_of_unusable_time_pct']:.0f}% of all time stations sat empty or full; "
         f"{rb['stations_unusable_over_20pct']} stations were unusable more than 20% of the time "
         f"({rb['snapshots']:,} live snapshots over {rb['snapshot_days']} days)."
         if rb["ranking_ready"] else
         f"Live station status has been recorded every 30 minutes since {pd.Timestamp(rb['snapshots_since']):%b %-d, %Y} "
         f"({rb['snapshots']:,} snapshots so far); the empty/full ranking is published once {MIN_SNAPSHOT_DAYS} days are collected."),
        rain_sentence(we),
        f"Casual riders take trips {abs(rd['casual_avg_duration'] - rd['member_avg_duration']):.1f} minutes "
        f"{'longer' if rd['casual_avg_duration'] >= rd['member_avg_duration'] else 'shorter'} than members on average "
        f"(p {'< 0.001' if rd['duration_p_value'] < 0.001 else '= ' + format(rd['duration_p_value'], '.3f')}), and make up "
        f"{rd['casual_share_weekend_pct']:.0f}% of weekend trips vs {rd['casual_share_weekday_pct']:.0f}% on weekdays.",
        (f"The daily ridership forecast ({fc['selected_model'].lower()}) is off by {fc['wape_model_pct']:.1f}% on days it never saw, "
         f"vs {fc['wape_baseline_pct']:.1f}% for a same-weekday-last-week baseline — {fc['improvement_pct']:.0f}% more accurate."
         if fc["improvement_pct"] > 0 else
         f"On days it never saw, the simple same-weekday-last-week baseline ({fc['wape_baseline_pct']:.1f}% error) beat the "
         f"{fc['selected_model'].lower()} ({fc['wape_model_pct']:.1f}%) — more history is needed before a model adds value."),
    ]
    for peak, p in rb["plans"].items():
        deliver = p["bikes_moved_between_stations"] + p["bikes_from_depot"]
        pick_up = p["bikes_moved_between_stations"] + p["bikes_to_depot"]
        parts = []
        if deliver:
            parts.append(f"deliver {deliver:,} bikes to {p['stations_needing_bikes']} stations")
        if pick_up:
            parts.append(f"clear {pick_up:,} bikes from {p['stations_with_too_many']} overfull stations")
        if parts:
            f.append(f"Before the {peak.split(' (')[0]}: " + " and ".join(parts) + f" — about {p['van_trips']} van trips.")
    save("findings", {"findings": f})
    print("\n".join("• " + x for x in f))


if __name__ == "__main__":
    ov = overview_and_live()
    we = weather_effect()
    rd = riders()
    fc = forecast()
    segments()
    rb = rebalancing()
    tables()
    findings(ov, we, rd, fc, rb)
