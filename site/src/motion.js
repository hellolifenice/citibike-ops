// Motion layer: the animated commute map in the hero, the scroll-driven weekday story,
// counters, reveal-on-scroll and the scroll progress bar. Everything here is decoration
// on top of the data; with prefers-reduced-motion it settles into a static frame.

const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// ------------------------------------------------------------------ hero: commute flow
// Stations that lose bikes at the rush hour (net departures) send particles to nearby
// stations that gain bikes. Morning uses each station's AM net flow, evening the PM one.
// Rush-hour peaks from the hourly profile, so the labels follow the data.
export function peakHours(hourly) {
  const wk = hourly.filter((h) => !h.is_weekend).sort((a, b) => a.hour - b.hour);
  const v = (h) => wk.find((d) => d.hour === h)?.avg_trips ?? 0;
  const best = (a, b) => { let m = a; for (let h = a; h <= b; h++) if (v(h) > v(m)) m = h; return m; };
  return { am: best(5, 11), pm: best(14, 21) };
}
export const clock = (h) => `${((h + 11) % 12) + 1}:00 ${h < 12 ? "AM" : "PM"}`;

export function heroFlow(canvas, dots, stations, hourly, clockEl, captionEl) {
  const pts = stations.filter((s) => s.lat && s.lon);
  if (!pts.length) return;
  const ctx = canvas.getContext("2d");
  const dctx = dots.getContext("2d");

  // Manhattan's street grid runs ~29° off true north; rotating the map stands it upright.
  const ANGLE = (-29 * Math.PI) / 180;
  const lat0 = 40.74, k = Math.cos((lat0 * Math.PI) / 180);
  const raw = pts.map((s) => {
    const x = (s.lon + 73.98) * k, y = -(s.lat - lat0);
    return [x * Math.cos(ANGLE) - y * Math.sin(ANGLE), x * Math.sin(ANGLE) + y * Math.cos(ANGLE)];
  });
  const xs = raw.map((p) => p[0]).sort((a, b) => a - b), ys = raw.map((p) => p[1]).sort((a, b) => a - b);
  const q = (arr, f) => arr[Math.floor(f * (arr.length - 1))];
  const bx = [q(xs, 0.01), q(xs, 0.99)], by = [q(ys, 0.01), q(ys, 0.99)];   // ignore a few far-out stations

  let W = 0, H = 0, P = [];
  function layout() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = canvas.clientWidth; H = canvas.clientHeight; parts = [];
    for (const c of [canvas, dots]) { c.width = W * dpr; c.height = H * dpr; }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); dctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const wide = W > 900;
    const area = wide ? { x: W * 0.46, y: H * 0.06, w: W * 0.52, h: H * 0.88 } : { x: W * 0.05, y: H * 0.05, w: W * 0.9, h: H * 0.9 };
    const s = Math.min(area.w / (bx[1] - bx[0]), area.h / (by[1] - by[0]));
    const ox = area.x + (area.w - s * (bx[1] - bx[0])) / 2, oy = area.y + (area.h - s * (by[1] - by[0])) / 2;
    P = raw.map(([x, y]) => [ox + (x - bx[0]) * s, oy + (y - by[0]) * s]);
    dctx.clearRect(0, 0, W, H);
    dctx.fillStyle = "rgba(160, 205, 255, 0.28)";
    for (const [x, y] of P) { dctx.beginPath(); dctx.arc(x, y, 1.15, 0, 7); dctx.fill(); }
  }

  // sources and nearby sinks for one rush hour
  function plan(field) {
    const src = [], snk = [];
    pts.forEach((s, i) => { const f = s[field] ?? 0; if (f < -1) src.push([i, -f]); else if (f > 1) snk.push([i, f]); });
    const near = src.map(([i]) => {
      const a = pts[i];
      return snk.map(([j, w]) => {
        const b = pts[j], d = Math.hypot((a.lat - b.lat) * 111, (a.lon - b.lon) * 84);
        return [j, w, d];
      }).filter((t) => t[2] > 0.4 && t[2] < 7).sort((x, y) => x[2] - y[2]).slice(0, 14);
    });
    const total = src.reduce((t, [, w]) => t + w, 0);
    return { src, near, total, snk: snk.length };
  }
  const plans = { am: plan("am_peak_net_flow"), pm: plan("pm_peak_net_flow") };

  function pick(p) {
    let r = Math.random() * p.total, n = 0;
    while (n < p.src.length - 1 && (r -= p.src[n][1]) > 0) n++;
    const cand = p.near[n]; if (!cand.length) return null;
    let tw = cand.reduce((t, c) => t + c[1] / (0.5 + c[2]), 0), r2 = Math.random() * tw, m = 0;
    while (m < cand.length - 1 && (r2 -= cand[m][1] / (0.5 + cand[m][2])) > 0) m++;
    return [p.src[n][0], cand[m][0]];
  }

  const pk = peakHours(hourly);
  const nf = (x) => x.toLocaleString("en-US");
  const PHASES = [
    { key: "am", clock: clock(pk.am), color: [120, 190, 255],
      caption: `Morning peak · bikes drain from ${nf(plans.am.src.length)} stations and pile into ${nf(plans.am.snk)}` },
    { key: "pm", clock: clock(pk.pm), color: [255, 160, 90],
      caption: `Evening peak · the flow reverses: ${nf(plans.pm.src.length)} stations drain, ${nf(plans.pm.snk)} fill` },
  ];
  let phase = 0, phaseStart = performance.now(), parts = [], running = true;
  const PHASE_MS = 7000;
  const target = () => (W > 900 ? 320 : 150);

  function spawn(now) {
    const pr = pick(plans[PHASES[phase].key]); if (!pr) return;
    const [a, b] = pr, A = P[a], B = P[b];
    const dx = B[0] - A[0], dy = B[1] - A[1], len = Math.hypot(dx, dy) || 1;
    const bend = (Math.random() - 0.5) * 0.5 * len;
    parts.push({ A, B, C: [(A[0] + B[0]) / 2 - (dy / len) * bend, (A[1] + B[1]) / 2 + (dx / len) * bend],
      t0: now, dur: 900 + len * 9 + Math.random() * 600, col: PHASES[phase].color });
  }

  function setPhaseText() {
    clockEl.textContent = PHASES[phase].clock;
    captionEl.textContent = PHASES[phase].caption;
    clockEl.parentElement.dataset.phase = PHASES[phase].key;
  }

  function frame(now) {
    if (!running) return;
    if (now - phaseStart > PHASE_MS) { phase = (phase + 1) % PHASES.length; phaseStart = now; setPhaseText(); }
    // fade old trails, keep the station layer crisp
    ctx.globalCompositeOperation = "destination-out";
    ctx.fillStyle = "rgba(0,0,0,0.16)"; ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = "lighter";
    const ramp = Math.min(1, (now - phaseStart) / 900);
    while (parts.length < target() * ramp) spawn(now);
    parts = parts.filter((p) => {
      const t = (now - p.t0) / p.dur; if (t >= 1) return false;
      const e = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2, u = 1 - e;
      const x = u * u * p.A[0] + 2 * u * e * p.C[0] + e * e * p.B[0], y = u * u * p.A[1] + 2 * u * e * p.C[1] + e * e * p.B[1];
      const a = Math.sin(Math.PI * t);
      ctx.fillStyle = `rgba(${p.col[0]},${p.col[1]},${p.col[2]},${0.9 * a})`;
      ctx.beginPath(); ctx.arc(x, y, 1.6, 0, 7); ctx.fill();
      return true;
    });
    ctx.globalCompositeOperation = "source-over";
    requestAnimationFrame(frame);
  }

  layout(); setPhaseText();
  let rt; window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(layout, 150); });

  if (reduced()) {   // one still frame of the morning flow
    for (let i = 0; i < 400; i++) spawn(0);
    ctx.globalCompositeOperation = "lighter";
    for (const p of parts) {
      ctx.strokeStyle = "rgba(120,190,255,0.25)"; ctx.beginPath();
      ctx.moveTo(...p.A); ctx.quadraticCurveTo(...p.C, ...p.B); ctx.stroke();
    }
    return;
  }
  new IntersectionObserver(([e]) => {
    const was = running; running = e.isIntersecting;
    if (running && !was) { phaseStart = performance.now(); requestAnimationFrame(frame); }
  }).observe(canvas);
  requestAnimationFrame(frame);
}

// ------------------------------------------------------------------ weekday story (scrollytelling)
export function weekdayStory(root, hourly, stations, n0) {
  const wk = hourly.filter((h) => !h.is_weekend).sort((a, b) => a.hour - b.hour);
  const we = hourly.filter((h) => h.is_weekend).sort((a, b) => a.hour - b.hour);
  if (wk.length < 24) return;
  const v = (h) => wk[h].avg_trips;
  const argmin = (a, b) => { let m = a; for (let h = a; h <= b; h++) if (v(h) < v(m)) m = h; return m; };
  const { am, pm } = peakHours(hourly);
  const mid = argmin(Math.min(am + 1, pm), Math.max(am + 1, pm - 1)), low = argmin(0, 6);
  const hh = (h) => `${((h + 11) % 12) + 1}${h < 12 ? " AM" : " PM"}`;
  const memb = (h) => wk[h].member_share_pct;
  const busiest = v(pm) >= v(am) ? pm : am;
  const times = (a, b) => (v(b) > 0 ? `${Math.round(v(a) / v(b))}× the quiet hour` : "far above the quiet hour");
  const flows = (field) => {
    const f = stations.map((s) => s[field]).filter((x) => x != null);
    return { drain: f.filter((x) => x < -1).length, fill: f.filter((x) => x > 1).length };
  };
  const fa = flows("am_peak_net_flow"), fp = flows("pm_peak_net_flow");
  const steps = [
    { h: low, title: `${hh(low)} · the quiet hour`,
      body: `About <b>${n0(v(low))}</b> trips an hour across the whole system, the lowest of the day.` },
    { h: am, title: `${hh(am)} · the morning rush`,
      body: `Ridership climbs to <b>${n0(v(am))}</b> trips an hour, ${times(am, low)}; <b>${Math.round(memb(am))}%</b> are by members.
        Over the morning peak <b>${n0(fa.drain)}</b> stations lose bikes while <b>${n0(fa.fill)}</b> gain them.` },
    { h: mid, title: `${hh(mid)} · the midday lull`,
      body: `Demand eases to <b>${n0(v(mid))}</b> an hour, the natural window to move bikes back before the evening.` },
    { h: pm, title: `${hh(pm)} · the evening rush`,
      body: `<b>${n0(v(pm))}</b> trips an hour${busiest === pm ? ", the busiest hour of the day" : ""}.
        The flow reverses: <b>${n0(fp.drain)}</b> stations drain and <b>${n0(fp.fill)}</b> fill as riders head home.` },
  ];

  root.innerHTML = `
    <div class="story-sticky"><div class="story-chart card">
      <div class="story-clock"><span id="story-hour">${hh(steps[0].h)}</span><small>average weekday, trips per hour</small></div>
      <svg id="story-svg" role="img" aria-label="Average trips per hour on weekdays and weekends"></svg>
      <div class="legend"><span><i style="background:var(--series-1)"></i>Weekday</span><span><i class="dash"></i>Weekend</span></div>
    </div></div>
    <div class="story-steps">${steps.map((s, i) => `<div class="story-step" data-i="${i}"><div class="card"><h3>${s.title}</h3><p>${s.body}</p></div></div>`).join("")}</div>`;

  const svg = root.querySelector("#story-svg");
  const draw = () => {
    const W = svg.clientWidth || 600, H = 300, m = { l: 44, r: 16, t: 16, b: 28 };
    const max = Math.max(...wk.map((d) => d.avg_trips), ...we.map((d) => d.avg_trips)) * 1.08;
    const X = (h) => m.l + (h / 23) * (W - m.l - m.r), Y = (y) => H - m.b - (y / max) * (H - m.t - m.b);
    const line = (a) => a.map((d, i) => `${i ? "L" : "M"}${X(d.hour).toFixed(1)},${Y(d.avg_trips).toFixed(1)}`).join("");
    const ticks = [0, 6, 12, 18, 23].map((h) => `<text x="${X(h)}" y="${H - 8}" text-anchor="middle">${h === 0 ? "12 AM" : hh(h)}</text>`).join("");
    const mag = 10 ** Math.floor(Math.log10(Math.max(1, max / 2))), stepY = Math.ceil(max / 2 / mag) * mag;
    const lab = (y) => (y >= 1000 ? `${+(y / 1000).toFixed(y % 1000 ? 1 : 0)}k` : `${y}`);
    const yt = [0, stepY, 2 * stepY].filter((y) => y <= max).map((y) => `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(y)}" y2="${Y(y)}" class="g"/><text x="${m.l - 8}" y="${Y(y) + 4}" text-anchor="end">${lab(y)}</text>`).join("");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("height", H);
    svg.innerHTML = `<defs><linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--series-1)" stop-opacity=".45"/><stop offset="1" stop-color="var(--series-1)" stop-opacity="0"/></linearGradient></defs>
      ${yt}<path d="${line(wk)}L${X(23)},${Y(0)}L${X(0)},${Y(0)}Z" fill="url(#sg)"/>
      <path d="${line(we)}" class="we"/><path d="${line(wk)}" class="wk"/>${ticks}
      <g id="story-mark"><rect class="band" y="${m.t}" height="${H - m.t - m.b}" width="${(W - m.l - m.r) / 23}" x="${-(W - m.l - m.r) / 46}"/>
      <line y1="${m.t}" y2="${H - m.b}" class="cursor"/><circle r="6" class="dot"/></g>`;
    svg._X = X; svg._Y = Y;
  };
  const go = (i) => {
    const s = steps[i], mark = svg.querySelector("#story-mark");
    mark.style.transform = `translateX(${svg._X(s.h)}px)`;
    mark.querySelector(".dot").setAttribute("cy", svg._Y(v(s.h)));
    root.querySelector("#story-hour").textContent = hh(s.h);
    root.querySelectorAll(".story-step").forEach((el) => el.classList.toggle("on", +el.dataset.i === i));
  };
  draw(); go(0);
  let cur = 0;
  window.addEventListener("resize", () => { draw(); go(cur); });
  const obs = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { cur = +e.target.dataset.i; go(cur); } }),
    { rootMargin: "-45% 0px -45% 0px" });
  root.querySelectorAll(".story-step").forEach((el) => obs.observe(el));
}

// ------------------------------------------------------------------ small effects
export function countUp(scope = document) {
  const els = [...scope.querySelectorAll(".tile .v")];
  const run = (el) => {
    const m = el.textContent.trim().match(/^([\d,]+(?:\.\d+)?)(.*)$/); if (!m) return;
    const end = parseFloat(m[1].replace(/,/g, "")), dec = (m[1].split(".")[1] || "").length, tail = m[2];
    const fmt = (x) => x.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
    if (reduced()) return;
    const t0 = performance.now(), dur = 1400;
    const step = (now) => {
      const t = Math.min(1, (now - t0) / dur), e = 1 - (1 - t) ** 4;
      el.textContent = fmt(end * e) + tail;
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };
  const obs = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { run(e.target); obs.unobserve(e.target); } }), { threshold: 0.6 });
  els.forEach((el) => obs.observe(el));
}

export function reveal() {
  if (reduced()) return;
  const els = document.querySelectorAll("main .card, main .tile, main .section-title, main .eyebrow, main .lede-s, main .step, .story-step .card");
  els.forEach((el) => {
    el.classList.add("reveal");
    const sib = [...el.parentElement.children].filter((c) => c.classList.contains("reveal"));
    el.style.transitionDelay = `${Math.min(sib.indexOf(el), 5) * 70}ms`;
  });
  const obs = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); obs.unobserve(e.target); } }),
    { rootMargin: "0px 0px -8% 0px" });
  els.forEach((el) => obs.observe(el));
}

export function scrollEffects(heroText) {
  const bar = document.getElementById("progress");
  let ticking = false;
  const update = () => {
    const h = document.documentElement, max = h.scrollHeight - h.clientHeight;
    if (bar) bar.style.transform = `scaleX(${max > 0 ? h.scrollTop / max : 0})`;
    if (heroText && !reduced()) {
      const y = Math.min(window.scrollY, 700);
      heroText.style.transform = `translateY(${y * 0.25}px)`;
      heroText.style.opacity = String(Math.max(0, 1 - y / 600));
    }
    ticking = false;
  };
  window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
  update();
}

export function ticker(el, items) {
  const row = items.map((t) => `<span>${t}</span>`).join("<i>●</i>");
  el.innerHTML = `<div class="ticker-track">${row}<i>●</i>${row}<i>●</i></div>`;
}
