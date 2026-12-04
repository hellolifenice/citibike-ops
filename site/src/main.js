import * as Plot from "@observablehq/plot";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "@fontsource-variable/archivo/wdth.css";
import "@fontsource-variable/inter";
import "./style.css";
import { heroFlow, weekdayStory, countUp, reveal, scrollEffects, ticker } from "./motion.js";

// ---------------------------------------------------------------- helpers
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const C = () => ({
  s1: css("--series-1"), s2: css("--series-2"), s3: css("--series-3"), ink: css("--ink"), ink2: css("--ink-2"),
  grid: css("--grid"), surface: css("--surface-1"), good: css("--good"), warning: css("--warning"),
  serious: css("--serious"), critical: css("--critical"),
});
const rainText = (we) => we.rain_p_value >= 0.05
  ? "no clear effect from rain"
  : `${pct(Math.abs(we.rain_effect_pct_per_inch))} ${we.rain_effect_pct_per_inch < 0 ? "fewer" : "more"} trips per inch of rain`;
const n0 = (x) => (x == null ? "–" : Math.round(x).toLocaleString("en-US"));
const n1 = (x) => (x == null ? "–" : (+x).toFixed(1));
const pct = (x, d = 0) => (x == null ? "–" : `${(+x).toFixed(d)}%`);
const pct01 = (x, d = 0) => (x == null ? "–" : `${(100 * x).toFixed(d)}%`);
const day = (s) => new Date(`${String(s).slice(0, 10)}T12:00:00`);
const fmtDate = (s, o = { month: "short", day: "numeric", year: "numeric" }) => day(s).toLocaleDateString("en-US", o);
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const width = (el) => Math.max(320, el.clientWidth);
const tile = (k, v, n = "", cls = "") => `<div class="tile ${cls}"><div class="k">${k}</div><div class="v">${v}</div>${n ? `<div class="n">${n}</div>` : ""}</div>`;
const legend = (items) => `<div class="legend">${items.map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join("")}</div>`;
const plotStyle = () => ({ background: "transparent", color: C().ink2, fontSize: "12px", overflow: "visible", fontFamily: css("--body") });

async function load(name) {
  const r = await fetch(`./data/${name}.json`);
  if (!r.ok) throw new Error(`${name}: ${r.status}`);
  return r.json();
}

function mount(el, plot, legendItems) {
  el.replaceChildren(plot);
  if (legendItems) el.insertAdjacentHTML("afterbegin", legend(legendItems));
}

function table(el, cols, rows) {
  el.innerHTML = `<table><thead><tr>${cols.map((c) => `<th class="${c.num ? "num" : ""}">${c.label}</th>`).join("")}</tr></thead>
  <tbody>${rows.map((r) => `<tr>${cols.map((c) => `<td class="${c.num ? "num" : ""}">${c.html ? c.html(r) : esc(c.fmt ? c.fmt(r[c.key]) : r[c.key])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}

function baseMap(el, center = [40.735, -73.99], zoom = 12) {
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const map = L.map(el, { scrollWheelZoom: false, attributionControl: true }).setView(center, zoom);
  // OpenStreetMap tiles need no API key. In dark mode they are inverted and greyed with CSS.
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19, className: dark ? "tiles-dark" : "tiles-light",
  }).addTo(map);
  return map;
}

// ---------------------------------------------------------------- sections
function overview(ov, findings, live, daily) {
  if (ov.is_sample_data) $("sample-banner").hidden = false;
  const month = { month: "short", year: "numeric" };
  $("lede").innerHTML = `Built from <b>${n0(ov.trips_in_window)}</b> trips (${fmtDate(ov.data_from, month)} – ${fmtDate(ov.data_to, month)}),
    live snapshots of every station every 30 minutes, and daily weather.
    <span class="muted">Live status refreshes every 30 minutes. Citi Bike publishes each month's trips a few weeks after the month ends,
    and new months load automatically.</span>`;
  $("tiles").innerHTML = [
    tile("Trips analysed", n0(ov.trips_in_window), `${n0(ov.avg_weekday_trips)} per weekday on average`),
    tile("Stations", n0(ov.stations_total), "New York City + Jersey City / Hoboken"),
    tile("Empty right now", n0(ov.live_empty_now), `of ${n0(ov.stations_live)} stations${ov.live_offline_now ? ` · ${n0(ov.live_offline_now)} offline` : ""}`, "empty"),
    tile("Full right now", n0(ov.live_full_now), "no free dock to return a bike", "full"),
    tile("Members", pct(ov.member_share_pct), `e-bikes: ${pct(ov.ebike_share_pct)} of trips`),
  ].join("");
  const months = Math.max(1, Math.round((day(ov.data_to) - day(ov.data_from)) / (30.44 * 864e5)));
  $("trips-month").textContent = `~${(ov.trips_in_window / months / 1e6).toFixed(1)}M`;
  $("story-window").textContent = `${fmtDate(ov.data_from)} to ${fmtDate(ov.data_to)}`;
  $("findings").innerHTML = findings.findings.map((f) => `<li>${esc(f)}</li>`).join("");
  $("live-sub").textContent = ov.live_snapshot_at
    ? `Live snapshot from ${new Date(ov.live_snapshot_at).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })} (New York time). Click a dot for details.`
    : "Live snapshot not collected yet.";

  // live map
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const popup = (s) => {
    const out = [s.bikes_disabled && plural(s.bikes_disabled, "bike"), s.docks_disabled && plural(s.docks_disabled, "dock")].filter(Boolean);
    const total = s.capacity ? ` · ${s.capacity} docks total` : "";
    return `<b>${esc(s.name)}</b><br>${esc(s.city)} · ${esc(s.station_type || "")}<br>
      ${plural(s.bikes_available, "bike")} (${s.ebikes_available} e-bikes) · ${s.docks_available} free docks${total}
      ${out.length ? `<br><span class="muted-small">${out.join(" and ")} out of service</span>` : ""}
      ${!s.is_in_service ? "<br><b>Offline</b> (not renting or returning bikes)" : s.is_empty ? "<br><b>Empty</b>" : s.is_full ? "<br><b>Full</b>" : ""}`;
  };
  const c = C();
  const map = baseMap($("map"));
  const offline = (s) => !s.is_in_service;
  const col = (s) => (offline(s) ? c.ink2 : s.is_empty ? c.critical : s.is_full ? c.serious : c.s1);
  const pts = live.filter((s) => s.lat && s.lon);
  pts.sort((a, b) => (a.is_empty || a.is_full) - (b.is_empty || b.is_full)); // problems drawn on top
  for (const s of pts) {
    L.circleMarker([s.lat, s.lon], {
      radius: s.is_empty || s.is_full ? 5 : 3.5, color: c.surface, weight: 1, fillColor: col(s),
      fillOpacity: offline(s) ? 0.45 : 0.95,
    }).bindPopup(popup(s)).addTo(map);
  }
  if (pts.length) map.fitBounds(L.latLngBounds(pts.map((s) => [s.lat, s.lon])), { padding: [10, 10] });
  $("map-legend").innerHTML = legend([[c.critical, "Empty — no bikes"], [c.serious, "Full — no free docks"], [c.s1, "Has bikes and docks"], [c.ink2, "Offline"]]).replace(/^<div class="legend">|<\/div>$/g, "");

  // daily trips
  const el = $("chart-daily");
  const rows = daily.map((d) => ({ ...d, date: day(d.day) }));
  mount(el, Plot.plot({
    width: width(el), height: 280, marginLeft: 56, style: plotStyle(),
    y: { grid: true, label: "Trips per day", tickFormat: "s" }, x: { label: null },
    marks: [
      Plot.ruleY([0], { stroke: c.grid }),
      Plot.lineY(rows, { x: "date", y: "trips", stroke: c.s1, strokeWidth: 1.5, strokeOpacity: 0.55 }),
      Plot.lineY(rows, { x: "date", y: "trips_7d_avg", stroke: c.s2, strokeWidth: 2 }),
      Plot.tip(rows, Plot.pointerX({ x: "date", y: "trips", title: (d) =>
        `${fmtDate(d.day, { weekday: "short", month: "short", day: "numeric", year: "numeric" })}\n${n0(d.trips)} trips (7-day avg ${n0(d.trips_7d_avg)})\nHigh ${n0(d.tmax_f)}°F · rain ${n1(d.precip_in)} in` })),
    ],
  }), [[c.s1, "Daily trips"], [c.s2, "7-day average"]]);
}

function stations(rb, seg) {
  const c = C();
  $("stations-lede").innerHTML = !rb.ranking_ready
    ? `Live status is recorded every 30 minutes, starting ${fmtDate(rb.snapshots_since, { month: "short", day: "numeric", year: "numeric" })}
       (<b>${n0(rb.snapshots)}</b> snapshots so far). The ranking of stations that fail riders most often appears here once a full week has been collected.`
    : `The <b>10 worst stations</b> account for <b>${pct(rb.top10_share_of_unusable_time_pct)}</b> of all the time stations sat empty or full.
    <b>${rb.stations_unusable_over_20pct}</b> of ${n0(rb.stations_measured)} stations were unusable more than 20% of the time.`;
  document.querySelector("#table-problems").closest(".card").style.display = rb.ranking_ready ? "" : "none";
  const maxU = Math.max(...rb.problem_stations.map((r) => r.pct_time_empty + r.pct_time_full), 0.01);
  const bar = (v, color) => `<span class="bar" style="width:${Math.round(70 * v / maxU)}px;background:${color}"></span>`;
  table($("table-problems"), [
    { label: "#", key: "problem_rank", num: true },
    { label: "Station", key: "name" },
    { label: "City", key: "city" },
    { label: "Type", key: "station_type" },
    { label: "Empty", num: true, html: (r) => `${pct01(r.pct_time_empty)}${bar(r.pct_time_empty, c.critical)}` },
    { label: "Full", num: true, html: (r) => `${pct01(r.pct_time_full)}${bar(r.pct_time_full, c.serious)}` },
    { label: "Empty at AM rush", num: true, html: (r) => pct01(r.pct_empty_am_peak) },
    { label: "Full at AM rush", num: true, html: (r) => pct01(r.pct_full_am_peak) },
  ], rb.problem_stations.slice(0, 15));

  const nSeg = seg.counts.length;
  const words = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"];
  if (nSeg) $("segments-title").textContent = `${words[nSeg] ?? nSeg} kinds of station`;
  $("segments-sub").textContent = `Stations grouped by ${seg.method}. Lines show the share of a station's daily activity in each hour (weekdays).`;
  const el = $("chart-segments");
  const segs = [...new Set(seg.curves.map((d) => d.segment))];
  const long = seg.curves.flatMap((d) => [
    { segment: d.segment, hour: d.hour, kind: "Departures (bikes taken)", v: 100 * d.departures },
    { segment: d.segment, hour: d.hour, kind: "Arrivals (bikes returned)", v: 100 * d.arrivals },
  ]);
  mount(el, Plot.plot({
    width: width(el), height: 270, marginLeft: 40, marginTop: 30, style: plotStyle(),
    fx: { label: null, domain: segs, padding: 0.12 },
    x: { label: "Hour of day", ticks: [0, 6, 12, 18] }, y: { label: null, grid: true, tickFormat: (d) => d + "%" },
    color: { domain: ["Departures (bikes taken)", "Arrivals (bikes returned)"], range: [c.s1, c.s2] },
    marks: [
      Plot.lineY(long, { fx: "segment", x: "hour", y: "v", stroke: "kind", strokeWidth: 2, tip: { format: { fx: true } } }),
      Plot.ruleY([0], { stroke: c.grid }),
    ],
  }), [[c.s1, "Departures (bikes taken)"], [c.s2, "Arrivals (bikes returned)"]]);
  $("segments-counts").innerHTML = seg.counts.map((s) => `<span class="pill">${esc(s.segment)}: <b>${s.stations}</b> stations</span>`).join("");
}

function demand(hourly, we, rd, routes) {
  const c = C();
  // hourly
  let el = $("chart-hourly");
  const h = hourly.map((d) => ({ ...d, kind: d.is_weekend ? "Weekend" : "Weekday" }));
  mount(el, Plot.plot({
    width: width(el), height: 260, marginLeft: 48, style: plotStyle(),
    x: { label: "Hour of day", ticks: [0, 3, 6, 9, 12, 15, 18, 21] }, y: { label: "Avg trips per hour", grid: true, tickFormat: "s" },
    color: { domain: ["Weekday", "Weekend"], range: [c.s1, c.s2] },
    marks: [Plot.ruleY([0], { stroke: c.grid }), Plot.lineY(h, { x: "hour", y: "avg_trips", stroke: "kind", strokeWidth: 2 }),
      Plot.tip(h, Plot.pointerX({ x: "hour", y: "avg_trips", stroke: "kind", title: (d) => `${d.kind}, ${d.hour}:00\n${n0(d.avg_trips)} trips/hour\nMembers ${pct(d.member_share_pct)}` }))],
  }), [[c.s1, "Weekday"], [c.s2, "Weekend"]]);

  // weather
  $("weather-sub").innerHTML = `Each dot is one day. A regression on ${we.n_days} days (R² ${n1(we.r2)}) estimates
    <b>${rainText(we)}</b> (95% CI ${pct(Math.abs(we.rain_effect_ci[1]))}–${pct(Math.abs(we.rain_effect_ci[0]))}),
    holding temperature and day of week constant.`;
  el = $("chart-weather");
  const pts = we.points.map((d) => ({ ...d, kind: d.precip_in >= 0.1 ? "Rainy (≥ 0.1 in)" : "Dry" }));
  mount(el, Plot.plot({
    width: width(el), height: 260, marginLeft: 48, style: plotStyle(),
    x: { label: "Daily high (°F)" }, y: { label: "Trips that day", grid: true, tickFormat: "s" },
    color: { domain: ["Dry", "Rainy (≥ 0.1 in)"], range: [c.s1, c.s2] },
    marks: [Plot.dot(pts, { x: "tmax_f", y: "trips", fill: "kind", r: 4, stroke: c.surface, strokeWidth: 1,
      tip: true, title: (d) => `${fmtDate(d.day)}\n${n0(d.trips)} trips\nHigh ${n0(d.tmax_f)}°F · rain ${n1(d.precip_in)} in` })],
  }), [[c.s1, "Dry"], [c.s2, "Rainy (≥ 0.1 in)"]]);

  // riders
  $("riders-sub").innerHTML = `Casual riders average <b>${n1(rd.casual_avg_duration)} min</b> per trip vs <b>${n1(rd.member_avg_duration)} min</b> for members
    (Welch t-test p ${rd.duration_p_value < 0.001 ? "< 0.001" : "= " + rd.duration_p_value.toFixed(3)}). They are ${pct(rd.casual_share_weekend_pct)} of weekend trips vs ${pct(rd.casual_share_weekday_pct)} on weekdays.`;
  el = $("chart-riders");
  const order = ["<10 min", "10-20", "20-30", "30-45", "45+"];
  const hist = rd.duration_histogram.map((d) => ({ ...d, who: d.member_type === "member" ? "Members" : "Casual riders" }));
  mount(el, Plot.plot({
    width: width(el), height: 250, marginLeft: 44, style: plotStyle(),
    fx: { domain: order, label: "Trip length (minutes)", padding: 0.15 }, x: { axis: null, domain: ["Members", "Casual riders"], padding: 0.1 },
    y: { label: "% of their trips", grid: true },
    color: { domain: ["Members", "Casual riders"], range: [c.s1, c.s2] },
    marks: [Plot.barY(hist, { fx: "bucket", x: "who", y: "pct", fill: "who", rx: 2, tip: true,
      title: (d) => `${d.who}, ${d.bucket}\n${pct(d.pct, 1)} of trips` }), Plot.ruleY([0], { stroke: css("--axis") })],
  }), [[c.s1, "Members"], [c.s2, "Casual riders"]]);

  table($("table-routes"), [
    { label: "From", key: "start_name" }, { label: "To", key: "end_name" },
    { label: "Trips", key: "trips", num: true, fmt: n0 }, { label: "Km", key: "distance_km", num: true, fmt: n1 },
    { label: "Median min", key: "median_duration_min", num: true, fmt: n1 },
  ], routes.filter((r) => !r.is_round_trip).slice(0, 10));
}

function forecast(fc) {
  const c = C();
  const better = fc.improvement_pct > 0;
  $("forecast-lede").innerHTML = `${esc(fc.method)}. Error is measured as WAPE (total absolute error ÷ total trips) on days the model never saw.
    ${better ? `It beats the simple "same weekday last week" baseline by <b>${pct(fc.improvement_pct)}</b>.` : `Here the simple baseline still wins — more history is needed.`}`;
  $("forecast-tiles").innerHTML = [
    tile("Model error (system, daily)", pct(fc.wape_model_pct, 1), fc.selected_model),
    tile("Baseline error", pct(fc.wape_baseline_pct, 1), "same weekday last week"),
    tile("Station-level error", pct(fc.station_level.wape_model_pct, 1), `${fc.station_level.stations} busiest stations · baseline ${pct(fc.station_level.wape_baseline_pct, 1)}`),
  ].join("");
  const el = $("chart-forecast");
  const long = fc.test.flatMap((d) => [
    { date: day(d.day), v: d.actual, k: "Actual" }, { date: day(d.day), v: d.forecast, k: "Model forecast" }, { date: day(d.day), v: d.baseline, k: "Baseline" },
  ]);
  mount(el, Plot.plot({
    width: width(el), height: 280, marginLeft: 56, style: plotStyle(),
    y: { grid: true, label: "Trips per day", tickFormat: "s" }, x: { label: null },
    color: { domain: ["Actual", "Model forecast", "Baseline"], range: [c.s1, c.s2, c.s3] },
    marks: [
      Plot.lineY(long.filter((d) => d.k === "Baseline"), { x: "date", y: "v", stroke: "k", strokeWidth: 2, strokeDasharray: "5,4" }),
      Plot.lineY(long.filter((d) => d.k !== "Baseline"), { x: "date", y: "v", stroke: "k", strokeWidth: 2 }),
      Plot.dot(long.filter((d) => d.k === "Actual"), { x: "date", y: "v", fill: c.s1, r: 4, stroke: c.surface }),
      Plot.tip(fc.test.map((d) => ({ ...d, date: day(d.day) })), Plot.pointerX({ x: "date", y: "actual",
        title: (d) => `${fmtDate(d.day, { weekday: "short", month: "short", day: "numeric" })}\nActual ${n0(d.actual)}\nForecast ${n0(d.forecast)}\nBaseline ${n0(d.baseline)}` })),
    ],
  }), [[c.s1, "Actual"], [c.s2, "Model forecast"], [c.s3, "Baseline (dashed)"]]);
}

function rebalancing(rb) {
  const c = C();
  const peaks = Object.keys(rb.plans);
  if (!peaks.length) { $("plan-tiles").innerHTML = `<p class="sub">Not enough live snapshots yet.</p>`; return; }
  const map = baseMap($("map-moves"));
  const layer = L.layerGroup().addTo(map);
  const show = (peak) => {
    const p = rb.plans[peak];
    document.querySelectorAll("#peak-switch button").forEach((b) => b.classList.toggle("on", b.dataset.peak === peak));
    $("plan-tiles").innerHTML = [
      tile("Stations needing bikes", n0(p.stations_needing_bikes)),
      tile("Stations with too many", n0(p.stations_with_too_many)),
      tile("Bikes moved station → station", n0(p.bikes_moved_between_stations), `${n1(p.station_km)} km of driving between stations`),
      tile("From / to the depot", `${n0(p.bikes_from_depot)} / ${n0(p.bikes_to_depot)}`, "needs no nearby match"),
      tile("Van trips", n0(p.van_trips), `${rb.truck_capacity} bikes per van`),
    ].join("");
    layer.clearLayers();
    const bounds = [];
    for (const m of p.moves) {
      L.polyline([[m.from_lat, m.from_lon], [m.to_lat, m.to_lon]], { color: c.ink2, weight: 1 + Math.min(4, m.bikes / 4), opacity: 0.6 })
        .bindPopup(`Move <b>${m.bikes}</b> bikes<br>from ${esc(m.from)}<br>to ${esc(m.to)} (${n1(m.km)} km)`).addTo(layer);
      L.circleMarker([m.from_lat, m.from_lon], { radius: 5, color: c.surface, weight: 1, fillColor: c.s2, fillOpacity: 1 }).bindPopup(`Pick up from ${esc(m.from)}`).addTo(layer);
      L.circleMarker([m.to_lat, m.to_lon], { radius: 5, color: c.surface, weight: 1, fillColor: c.s1, fillOpacity: 1 }).bindPopup(`Deliver to ${esc(m.to)}`).addTo(layer);
      bounds.push([m.from_lat, m.from_lon], [m.to_lat, m.to_lon]);
    }
    if (bounds.length) map.fitBounds(bounds, { padding: [20, 20] });
    table($("table-moves"), [
      { label: "Bikes", key: "bikes", num: true }, { label: "From (too many)", key: "from" }, { label: "To (needs bikes)", key: "to" }, { label: "Km", key: "km", num: true, fmt: n1 },
    ], p.moves.slice(0, 12));
    if (!p.moves.length) $("table-moves").innerHTML = `<p class="sub">No nearby station pairs for this peak — all moves go via the depot.</p>`;
  };
  peaks.sort((a, b) => rb.plans[b].moves.length - rb.plans[a].moves.length || a.localeCompare(b));  // open on the peak with moves
  $("peak-switch").innerHTML = peaks.map((p) => `<button data-peak="${esc(p)}">${esc(p)}</button>`).join("");
  $("peak-switch").addEventListener("click", (e) => e.target.dataset.peak && show(e.target.dataset.peak));
  $("map-moves").insertAdjacentHTML("afterend", legend([[c.s2, "Pick up (too many bikes)"], [c.s1, "Deliver (needs bikes)"]]));
  show(peaks[0]);
}

function methods(dq, ov) {
  table($("table-quality"), [
    { label: "Month", key: "month" }, { label: "Raw rows", key: "rows_total", num: true, fmt: n0 },
    { label: "Kept", key: "pct_kept", num: true, fmt: (v) => pct(v, 1) },
    { label: "< 1 min", key: "under_1_min", num: true, fmt: n0 }, { label: "> 24 h", key: "over_24h", num: true, fmt: n0 },
    { label: "No end station", key: "missing_end_station", num: true, fmt: n0 },
  ], dq);
  $("built-at").textContent = `Site last rebuilt ${new Date(ov.built_at).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })} (New York time) · ${n0(ov.snapshots_collected)} live snapshots collected.`;
}

function navHighlight() {
  const links = [...document.querySelectorAll("#tabs a")];
  const obs = new IntersectionObserver((es) => es.forEach((e) => {
    if (e.isIntersecting) links.forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `#${e.target.id}`));
  }), { rootMargin: "-40% 0px -55% 0px" });
  document.querySelectorAll("section").forEach((s) => obs.observe(s));
}

// ---------------------------------------------------------------- boot
const names = ["overview", "findings", "live_status", "daily", "hourly_profile", "weather_effect", "riders", "forecast",
  "segments", "rebalancing", "top_routes", "data_quality", "stations"];
Promise.all(names.map(load)).then(([ov, fi, live, daily, hourly, we, rd, fc, seg, rb, routes, dq, st]) => {
  const run = (f) => { try { f(); } catch (e) { console.error(e); } };   // one broken chart never blanks the page
  run(() => overview(ov, fi, live, daily));
  run(() => stations(rb, seg));
  run(() => demand(hourly, we, rd, routes));
  run(() => forecast(fc));
  run(() => rebalancing(rb));
  run(() => methods(dq, ov));
  run(() => heroFlow($("hero-flow"), $("hero-dots"), st, hourly, $("hero-clock"), $("hero-caption")));
  run(() => weekdayStory($("story"), hourly, st, n0));
  run(() => ticker($("ticker"), [
    `<b>${n0(ov.live_empty_now)}</b> stations empty right now`, `<b>${n0(ov.live_full_now)}</b> stations full`,
    `<b>${n0(ov.trips_in_window)}</b> trips analysed`, `ridership forecast within <b>${pct(fc.wape_model_pct, 1)}</b>`, `weather model: <b>${rainText(we)}</b>`,
    `<b>${n0(ov.stations_total)}</b> stations · NYC + Jersey City`, `live status every <b>30 min</b>`,
  ]));
  run(() => countUp());
  run(() => reveal());
  run(() => scrollEffects($("hero-text")));
  navHighlight();
}).catch((e) => { $("app").insertAdjacentHTML("afterbegin", `<div class="banner">Could not load data: ${esc(e.message)}</div>`); });
