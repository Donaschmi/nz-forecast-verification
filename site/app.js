// Static front end for the NZ forecast verification marts.
// Reads the JSON written by `python -m nzweather export-site site/data`.

import { NZ_COAST } from "./nz-coast.js";

const MODELS = {
  ecmwf_ifs025: { label: "ECMWF", long: "ECMWF IFS 0.25° (Europe)", slot: 1 },
  gfs_seamless: { label: "GFS", long: "NOAA GFS (USA)", slot: 2 },
  icon_seamless: { label: "ICON", long: "DWD ICON (Germany)", slot: 3 },
  ukmo_seamless: { label: "UKMO", long: "Met Office UM (UK)", slot: 4 },
};

const VARIABLES = {
  temp_c: { label: "Temperature", unit: "°C", digits: 1 },
  wind_speed_kt: { label: "Wind speed", unit: "kt", digits: 1 },
  dewpoint_c: { label: "Dew point", unit: "°C", digits: 1 },
  pressure_hpa: { label: "Pressure", unit: "hPa", digits: 1 },
  wind_dir_deg: { label: "Wind direction", unit: "°", digits: 0 },
};

const ALL = "ALL";
const state = { station: "NZWN", variable: "temp_c", source: "previous_runs", baseline: "persistence", mapModel: "ecmwf_ifs025", mapLead: 1 };
let DATA;

// ---------------------------------------------------------------- utilities

const $ = (sel) => document.querySelector(sel);
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const color = (model) => css(`--series-${MODELS[model].slot}`);
const fmt = (v, digits = 1) => (v == null || Number.isNaN(v) ? "–" : v.toFixed(digits));
const fmtInt = (n) => n.toLocaleString("en-NZ");
const svgEl = (tag, attrs = {}) => {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
};

function table(payload) {
  const idx = Object.fromEntries(payload.columns.map((c, i) => [c, i]));
  return payload.rows.map((r) => Object.fromEntries(Object.entries(idx).map(([c, i]) => [c, r[i]])));
}

function niceTicks(min, max, count = 5) {
  const span = max - min || 1;
  const step0 = span / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const ticks = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) ticks.push(+v.toFixed(10));
  return ticks;
}

const nzTime = new Intl.DateTimeFormat("en-NZ", { timeZone: "Pacific/Auckland", weekday: "short", day: "numeric", month: "short", hour: "numeric" });
const nzDay = new Intl.DateTimeFormat("en-NZ", { timeZone: "Pacific/Auckland", day: "numeric", month: "short" });
const utc = (s) => new Date(s + "Z");

// ---------------------------------------------------------------- line chart

/**
 * Minimal SVG line chart with a snapping crosshair and tooltip.
 * series: [{ key, name, color, dashed, points: [[x, y], ...] }]
 */
function lineChart(container, { series, xTicks, xFormat, yUnit, digits, tooltipHead, zeroLine, xDomain, yDomain, yTickFormat }) {
  container.innerHTML = "";
  const width = Math.max(container.clientWidth, 320);
  const height = width < 560 ? 240 : 300;
  const m = { top: 12, right: 16, bottom: 30, left: 48 };
  const w = width - m.left - m.right;
  const h = height - m.top - m.bottom;
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, "aria-hidden": "true" });
  container.appendChild(svg);

  const pts = series.flatMap((s) => s.points.filter((p) => p[1] != null));
  if (!pts.length) {
    const t = svgEl("text", { x: width / 2, y: height / 2, "text-anchor": "middle", class: "empty" });
    t.textContent = "No data for this selection yet.";
    svg.appendChild(t);
    return;
  }
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const [x0, x1] = xDomain || [Math.min(...xs), Math.max(...xs)];
  let [y0, y1] = [Math.min(...ys), Math.max(...ys)];
  let yt;
  if (yDomain) {
    [y0, y1] = yDomain;
    yt = niceTicks(y0, y1);
  } else {
    if (zeroLine) { y0 = Math.min(0, y0); y1 = Math.max(0, y1); }
    const pad = (y1 - y0) * 0.08 || 1;
    yt = niceTicks(y0 - pad, y1 + pad);
    y0 = Math.min(y0 - pad, yt[0]);
    y1 = Math.max(y1 + pad, yt[yt.length - 1]);
  }
  const sx = (x) => m.left + ((x - x0) / (x1 - x0 || 1)) * w;
  const sy = (y) => m.top + h - ((y - y0) / (y1 - y0)) * h;

  const grid = svgEl("g", { class: "grid" });
  for (const t of yt) {
    grid.appendChild(svgEl("line", { x1: m.left, x2: m.left + w, y1: sy(t), y2: sy(t) }));
    const label = svgEl("text", { x: m.left - 8, y: sy(t) + 4, "text-anchor": "end" });
    label.textContent = yTickFormat ? yTickFormat(t) : `${t}${yUnit === "°C" || yUnit === "°" ? "°" : ""}`;
    grid.appendChild(label);
  }
  svg.appendChild(grid);

  const axis = svgEl("g", { class: "axis" });
  axis.appendChild(svgEl("line", { x1: m.left, x2: m.left + w, y1: m.top + h, y2: m.top + h }));
  for (const t of (xTicks || niceTicks(x0, x1, 6)).filter((t) => t >= x0 && t <= x1)) {
    axis.appendChild(svgEl("line", { x1: sx(t), x2: sx(t), y1: m.top + h, y2: m.top + h + 4 }));
    const label = svgEl("text", { x: sx(t), y: m.top + h + 18, "text-anchor": "middle" });
    label.textContent = xFormat(t);
    axis.appendChild(label);
  }
  svg.appendChild(axis);

  for (const s of series) {
    // Break the line at gaps (missing values) instead of bridging them.
    let d = "";
    let pen = false;
    for (const [x, y] of s.points) {
      if (y == null) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`;
      pen = true;
    }
    svg.appendChild(svgEl("path", {
      d, fill: "none", stroke: s.color, "stroke-width": s.dashed ? 2 : 2,
      "stroke-dasharray": s.dashed ? "4 3" : "none", "stroke-linejoin": "round", "stroke-linecap": "round",
    }));
    if (s.points.length <= 12 && !s.dashed) {
      for (const [x, y] of s.points) {
        if (y == null) continue;
        svg.appendChild(svgEl("circle", { cx: sx(x), cy: sy(y), r: 4, fill: s.color, stroke: css("--surface-1"), "stroke-width": 2 }));
      }
    }
  }

  // Crosshair + tooltip, snapped to the nearest x that has data.
  const hovered = series.filter((s) => !s.noTooltip);
  const allX = [...new Set(hovered.flatMap((s) => s.points.map((p) => p[0])))].sort((a, b) => a - b);
  const cross = svgEl("line", { class: "crosshair", y1: m.top, y2: m.top + h, visibility: "hidden" });
  svg.appendChild(cross);
  const dots = hovered.map((s) => {
    const c = svgEl("circle", { r: 4, fill: s.color, stroke: css("--surface-1"), "stroke-width": 2, visibility: "hidden" });
    svg.appendChild(c);
    return c;
  });
  const hit = svgEl("rect", { x: m.left, y: m.top, width: w, height: h, fill: "transparent" });
  svg.appendChild(hit);
  const tip = $("#tooltip");

  const move = (evt) => {
    const rect = svg.getBoundingClientRect();
    const px = ((evt.clientX - rect.left) / rect.width) * width;
    const xv = x0 + ((px - m.left) / w) * (x1 - x0);
    const near = allX.reduce((a, b) => (Math.abs(b - xv) < Math.abs(a - xv) ? b : a));
    cross.setAttribute("x1", sx(near));
    cross.setAttribute("x2", sx(near));
    cross.setAttribute("visibility", "visible");
    let rows = "";
    hovered.forEach((s, i) => {
      const p = s.points.find((q) => q[0] === near);
      if (!p || p[1] == null) { dots[i].setAttribute("visibility", "hidden"); return; }
      dots[i].setAttribute("cx", sx(near));
      dots[i].setAttribute("cy", sy(p[1]));
      dots[i].setAttribute("visibility", "visible");
      const extra = s.extra ? s.extra(near) : "";
      rows += `<div class="t-row"><span><i style="background:${s.color}"></i>${s.name}</span><span>${fmt(p[1], digits)}${yUnit === "%" ? "" : " "}${yUnit}${extra}</span></div>`;
    });
    tip.innerHTML = `<div class="t-head">${tooltipHead(near)}</div>${rows}`;
    tip.hidden = false;
    const tx = evt.clientX + 16 + tip.offsetWidth > window.innerWidth ? evt.clientX - tip.offsetWidth - 16 : evt.clientX + 16;
    tip.style.left = `${tx}px`;
    tip.style.top = `${evt.clientY - 10}px`;
  };
  const leave = () => {
    tip.hidden = true;
    cross.setAttribute("visibility", "hidden");
    dots.forEach((d) => d.setAttribute("visibility", "hidden"));
  };
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerleave", leave);
}

function legend(el, items) {
  el.innerHTML = items
    .map((it) => `<span><i class="${it.dashed ? "dashed" : ""}" style="background:${it.color};color:${it.color}"></i>${it.name}</span>`)
    .join("");
}

// ---------------------------------------------------------------- aggregation

/** Pair-weighted MAE/bias over the selected station(s). */
function skillFor({ station, variable, source, lead }) {
  const out = new Map();
  for (const r of DATA.skill) {
    if (r.variable !== variable || r.forecast_source !== source) continue;
    if (station !== ALL && r.station_id !== station) continue;
    if (lead != null && r.lead_hours !== lead) continue;
    const k = `${r.model}|${r.lead_hours}`;
    const a = out.get(k) || { model: r.model, lead: r.lead_hours, n: 0, abs: 0, err: 0 };
    a.n += r.n_pairs;
    a.abs += r.mae * r.n_pairs;
    a.err += r.bias * r.n_pairs;
    out.set(k, a);
  }
  return [...out.values()].map((a) => ({ ...a, mae: a.abs / a.n, bias: a.err / a.n }));
}

const cityOf = (id) => (id === ALL ? "all seven airports" : DATA.meta.stations.find((s) => s.id === id).city);

// ---------------------------------------------------------------- sections

function renderTiles() {
  const best = skillFor({ station: ALL, variable: "temp_c", source: "previous_runs", lead: 24 }).sort((a, b) => a.mae - b.mae)[0];
  const days = Math.round((utc(DATA.meta.last_valid_at) - utc(DATA.meta.first_valid_at)) / 864e5);
  const tiles = [
    [fmtInt(DATA.meta.n_pairs), "forecast values checked against observations"],
    [`${days} days`, `since ${nzDay.format(utc(DATA.meta.first_valid_at))}`],
    [String(DATA.meta.stations.length), "airports, Auckland to Dunedin"],
    best ? [`${fmt(best.mae)} °C`, `average one-day temperature error of the best model (${MODELS[best.model].label})`] : null,
    decayTile(),
  ].filter(Boolean);
  $("#tiles").innerHTML = tiles.map(([v, l]) => `<div class="tile"><div class="value">${v}</div><div class="label">${l}</div></div>`).join("");
}

// From mart_lead_time_decay: of the models that forecast a full week ahead,
// the one with the smallest one-day temperature error.
function decayTile() {
  const temp = DATA.decay.filter((d) => d.variable === "temp_c");
  const week = temp.filter((d) => d.lead_days === 7 && d.mae_vs_day1 != null);
  const day1 = (m) => temp.find((d) => d.model === m && d.lead_days === 1)?.mae ?? Infinity;
  const r = week.sort((a, b) => day1(a.model) - day1(b.model))[0];
  if (!r) return null;
  return [`${r.mae_vs_day1.toFixed(1)}×`, `how much bigger ${MODELS[r.model].label}'s temperature error is a week ahead than a day ahead`];
}

function renderRecent() {
  const v = VARIABLES[state.variable];
  const station = state.station === ALL ? "NZWN" : state.station;
  const rows = DATA.recent.filter((r) => r.station_id === station && r.variable === state.variable);
  const t = (r) => utc(r.valid_at).getTime();
  const series = [
    ...Object.keys(MODELS).map((m) => ({ key: m, name: MODELS[m].label, color: color(m), points: rows.map((r) => [t(r), r[m]]) })),
    { key: "obs", name: "Observed", color: css("--observed"), dashed: true, points: rows.map((r) => [t(r), r.observed_value]) },
  ];
  $("#recent-title").textContent = `${v.label} in ${cityOf(station)}: forecast vs reality`;
  $("#recent-sub").textContent =
    (state.station === ALL ? "Showing Wellington; pick a place above to change it. " : "") +
    `Each coloured line is what a model predicted one day earlier for that hour; the dashed line is what the airport measured. Times are NZ time.`;
  legend($("#recent-legend"), series);
  const days = [];
  if (rows.length) {
    const start = new Date(t(rows[0]));
    start.setUTCHours(11, 0, 0, 0); // midnight NZDT
    for (let d = start.getTime(); d <= t(rows[rows.length - 1]); d += 2 * 864e5) days.push(d);
  }
  lineChart($("#recent-chart"), {
    series, yUnit: v.unit, digits: v.digits, xTicks: days,
    xFormat: (x) => nzDay.format(new Date(x)),
    tooltipHead: (x) => nzTime.format(new Date(x)),
  });
}

function renderGrowth() {
  const v = VARIABLES[state.variable];
  const live = state.source === "live_snapshot";
  const agg = skillFor({ station: state.station, variable: state.variable, source: state.source });
  const series = Object.keys(MODELS).map((m) => ({
    key: m, name: MODELS[m].label, color: color(m),
    points: agg.filter((a) => a.model === m).sort((a, b) => a.lead - b.lead).map((a) => [live ? a.lead : a.lead / 24, a.mae]),
  }));
  $("#growth-sub").textContent = `Average size of the ${v.label.toLowerCase()} error (${v.unit}) in ${cityOf(state.station)}, by how far ahead the forecast was made. Lower is better.`;
  legend($("#growth-legend"), series);
  lineChart($("#growth-chart"), {
    series, yUnit: v.unit, digits: 2,
    xTicks: live ? [0, 6, 12, 18, 24, 30, 36, 42, 48] : [0, 1, 2, 3, 4, 5, 6, 7],
    xFormat: (x) => (live ? `${x}h` : x === 0 ? "now" : `${x}d`),
    tooltipHead: (x) => (live ? `${x} hours ahead` : x === 0 ? "Latest run" : `${x} day${x > 1 ? "s" : ""} ahead`),
  });
  const n = agg.reduce((s, a) => s + a.n, 0);
  let growth = "";
  if (!live) {
    const ratios = Object.keys(MODELS)
      .map((m) => {
        const d1 = agg.find((a) => a.model === m && a.lead === 24);
        const d7 = agg.find((a) => a.model === m && a.lead === 168);
        return d1 && d7 && d1.mae > 0 ? { m, r: d7.mae / d1.mae } : null;
      })
      .filter(Boolean)
      .sort((a, b) => a.r - b.r);
    if (ratios.length > 1) {
      const lo = ratios[0], hi = ratios[ratios.length - 1];
      growth = ` From one day to seven days ahead the error grows ${lo.r.toFixed(1)}× (${MODELS[lo.m].label}) to ${hi.r.toFixed(1)}× (${MODELS[hi.m].label}).`;
    }
    const short = Object.keys(MODELS).filter((m) => agg.some((a) => a.model === m) && !agg.some((a) => a.model === m && a.lead === 168));
    if (short.length) growth += ` ${short.map((m) => MODELS[m].label).join(" and ")} archive${short.length > 1 ? "s stop" : " stops"} at six days.`;
  }
  $("#growth-note").textContent = live
    ? `Hourly forecasts are captured live, so this view fills in over time (${fmtInt(n)} pairs so far).`
    : `Based on ${fmtInt(n)} forecast/observation pairs.${growth}`;
}

function renderLeaderboard() {
  const v = VARIABLES[state.variable];
  const models = Object.keys(MODELS);
  const head = `<thead><tr><th>Place</th>${models.map((m) => `<th title="${MODELS[m].long}"><span class="swatch" style="background:${color(m)}"></span>${MODELS[m].label}</th>`).join("")}</tr></thead>`;
  const places = [...DATA.meta.stations.map((s) => s.id), ALL];
  const body = places.map((id) => {
    const agg = skillFor({ station: id, variable: state.variable, source: "previous_runs", lead: 24 });
    const best = Math.min(...agg.map((a) => a.mae));
    const cells = models.map((m) => {
      const a = agg.find((x) => x.model === m);
      if (!a) return "<td>–</td>";
      const sign = a.bias > 0 ? "+" : "";
      return `<td class="${a.mae === best ? "best" : ""}">${fmt(a.mae, v.digits === 0 ? 0 : 2)}<span class="bias">${sign}${fmt(a.bias, v.digits === 0 ? 0 : 1)}</span></td>`;
    }).join("");
    const name = id === ALL ? "All airports" : cityOf(id);
    return `<tr class="${id === state.station ? "selected" : ""}"><td>${name}</td>${cells}</tr>`;
  }).join("");
  $("#leaderboard").innerHTML = `${head}<tbody>${body}</tbody><caption class="note" style="caption-side:bottom;text-align:left;padding-top:8px">Values in ${v.unit}; the small number is the bias.</caption>`;
}

// ---------------------------------------------------------------- rain

const pct = (x) => (x == null || Number.isNaN(x) ? "–" : `${Math.round(x * 100)}%`);

function renderRain() {
  const place = cityOf(state.station);
  const sums = new Map();
  for (const r of DATA.rainSkill) {
    if (r.forecast_source !== "previous_runs" || r.lead_hours !== 24) continue;
    if (state.station !== ALL && r.station_id !== state.station) continue;
    const a = sums.get(r.model) || { n: 0, hits: 0, misses: 0, fa: 0 };
    a.n += r.n_hours; a.hits += r.hits; a.misses += r.misses; a.fa += r.false_alarms;
    sums.set(r.model, a);
  }
  const models = Object.keys(MODELS).filter((m) => sums.has(m));
  if (!models.length) {
    $("#rain").hidden = true;
    return;
  }
  $("#rain").hidden = false;
  const any = sums.get(models[0]);
  const rate = (any.hits + any.misses) / any.n;
  $("#rain-title").textContent = `Will it rain in ${place}?`;
  const since = DATA.meta.rain_first_valid_at ? ` since ${nzDay.format(utc(DATA.meta.rain_first_valid_at))}` : "";
  const early = any.n < 2000 ? " That is still a small sample, so treat these as early numbers." : "";
  $("#rain-sub").textContent =
    `Rain or drizzle was reported at some point in ${pct(rate)} of ${fmtInt(any.n)} hours${since}.${early} ` +
    `How each model's one-day-ahead forecast did, hour by hour:`;
  const stats = models.map((m) => {
    const a = sums.get(m);
    return {
      m,
      pod: a.hits / (a.hits + a.misses),
      far: a.fa / (a.hits + a.fa),
      csi: a.hits / (a.hits + a.misses + a.fa),
      bias: (a.hits + a.fa) / (a.hits + a.misses),
    };
  });
  const best = (key, lowIsGood) => (lowIsGood ? Math.min : Math.max)(...stats.map((s) => s[key]).filter((v) => !Number.isNaN(v)));
  const bestPod = best("pod"), bestFar = best("far", true), bestCsi = best("csi");
  const head = `<thead><tr><th>Model</th>
    <th title="Share of rainy hours the model forecast">Rainy hours caught</th>
    <th title="Share of rain forecasts when it stayed dry">False alarms</th>
    <th title="How often rain is forecast, relative to how often it happens">Rain forecast</th>
    <th title="Hits / (hits + misses + false alarms); higher is better">Overall score</th></tr></thead>`;
  const body = stats.map((s) => `<tr>
      <td><span class="swatch" style="display:inline-block;width:10px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px;background:${color(s.m)}"></span>${MODELS[s.m].long}</td>
      <td class="${s.pod === bestPod ? "best" : ""}">${pct(s.pod)}</td>
      <td class="${s.far === bestFar ? "best" : ""}">${pct(s.far)}</td>
      <td>${Number.isFinite(s.bias) ? `${s.bias.toFixed(1)}×` : "–"}<span class="of">${s.bias > 1.15 ? "too often" : s.bias < 0.85 ? "too rarely" : "about right"}</span></td>
      <td class="${s.csi === bestCsi ? "best" : ""}">${pct(s.csi)}</td>
    </tr>`).join("");
  $("#rain-table").innerHTML = `${head}<tbody>${body}</tbody><caption class="note" style="caption-side:bottom;text-align:left;padding-top:8px">
    Best in each column in bold. "Rain forecast 2.0×" means the model forecast rain twice as often as it happened.
    ECMWF's free 0.25° data comes in 3-hour steps, so its rain is spread evenly over each 3 hours; that makes it
    forecast rain in more hours than the hourly models, and partly explains its high catch rate and false alarms.</caption>`;

  // Reliability: pool buckets over the selected places.
  const rel = new Map();
  for (const r of DATA.rainReliability) {
    if (state.station !== ALL && r.station_id !== state.station) continue;
    const k = `${r.model}|${r.probability_bucket_pct}`;
    const a = rel.get(k) || { model: r.model, b: r.probability_bucket_pct, n: 0, wet: 0 };
    a.n += r.n_hours; a.wet += r.n_rainy_hours;
    rel.set(k, a);
  }
  const MIN_HOURS = 20; // fewer hours than this is too noisy to plot
  const relModels = Object.keys(MODELS).filter((m) => [...rel.values()].some((a) => a.model === m));
  const series = relModels.map((m) => {
    const pts = [...rel.values()].filter((a) => a.model === m && a.n >= MIN_HOURS).sort((a, b) => a.b - b.b);
    const counts = Object.fromEntries(pts.map((a) => [a.b, a.n]));
    return {
      key: m, name: MODELS[m].label, color: color(m),
      points: pts.map((a) => [a.b, (100 * a.wet) / a.n]),
      extra: (x) => (counts[x] ? ` <span style="color:var(--text-secondary)">(${fmtInt(counts[x])} h)</span>` : ""),
    };
  });
  // Until enough hours pile up, a few noisy buckets joined by long lines would
  // look like a calibration curve. Show nothing rather than mislead.
  const totalHours = [...rel.values()].reduce((s, a) => s + a.n, 0);
  const enough = totalHours >= 4000;
  const diagonal = { key: "perfect", name: "Perfectly calibrated", color: css("--axis"), dashed: true, noTooltip: true, points: [[0, 0], [100, 100]] };
  legend($("#rel-legend"), [...series, diagonal]);
  lineChart($("#rel-chart"), {
    series: enough ? [diagonal, ...series] : [], yUnit: "%", digits: 0,
    xDomain: [0, 100], yDomain: [0, 100], xTicks: [0, 20, 40, 60, 80, 100],
    xFormat: (x) => `${x}%`, yTickFormat: (t) => `${t}%`,
    tooltipHead: (x) => `Forecast said ${x}% chance of rain; it rained:`,
  });
  const missing = Object.keys(MODELS).filter((m) => !relModels.includes(m)).map((m) => MODELS[m].label);
  $("#rel-note").textContent =
    "Rain probabilities are only in the live hourly forecasts, so this chart fills in as the site keeps running" +
    ` (${fmtInt(totalHours)} forecast hours so far).` +
    (enough ? "" : " The chart appears once there are enough hours to judge calibration.") +
    (missing.length && relModels.length ? ` ${missing.join(" and ")} publish no rain probability.` : "");
}

// ---------------------------------------------------------------- skill vs baselines

const BASELINES = {
  persistence: { short: "same as now", long: "persistence: the weather at the time the forecast was made, at the same hour of day" },
  climatology: { short: "a normal day", long: "climatology: the 2011–2025 average for that airport, month and hour" },
};

function renderSkill() {
  const v = VARIABLES[state.variable];
  const b = BASELINES[state.baseline];
  const pooled = new Map();
  for (const r of DATA.skillScores) {
    if (r.variable !== state.variable || r.baseline !== state.baseline) continue;
    if (state.station !== ALL && r.station_id !== state.station) continue;
    const k = `${r.model}|${r.lead_days}`;
    const a = pooled.get(k) || { model: r.model, lead: r.lead_days, n: 0, sm: 0, sb: 0 };
    a.n += r.n_pairs; a.sm += r.sse_model; a.sb += r.sse_baseline;
    pooled.set(k, a);
  }
  const agg = [...pooled.values()].map((a) => ({ ...a, skill: a.sb > 0 ? 100 * (1 - a.sm / a.sb) : null }));
  const places = state.baseline === "climatology" && state.station === ALL
    ? "Auckland, Wellington, Christchurch and Queenstown"
    : cityOf(state.station);
  $("#skill-sub").textContent =
    `How much smaller each model's ${v.label.toLowerCase()} error is than guessing “${b.short}” (${b.long}), in ${places}. ` +
    "100% would be a perfect forecast; 0% is no better than the guess; below 0% is worse.";
  const series = Object.keys(MODELS).map((m) => ({
    key: m, name: MODELS[m].label, color: color(m),
    points: agg.filter((a) => a.model === m).sort((a, b2) => a.lead - b2.lead).map((a) => [a.lead, a.skill]),
  }));
  const zero = { key: "zero", name: `No better than “${b.short}”`, color: css("--axis"), dashed: true, noTooltip: true, points: [[1, 0], [7, 0]] };
  legend($("#skill-legend"), [...series, zero]);
  const empty = state.variable === "wind_dir_deg";
  lineChart($("#skill-chart"), {
    series: empty ? [] : [zero, ...series], yUnit: "%", digits: 0, zeroLine: true,
    xDomain: [1, 7], xTicks: [1, 2, 3, 4, 5, 6, 7],
    xFormat: (x) => `${x}d`, yTickFormat: (t) => `${t}%`,
    tooltipHead: (x) => `${x} day${x > 1 ? "s" : ""} ahead: skill vs “${b.short}”`,
  });
  // Hours per model (the same hours are scored for every model).
  const perModel = Object.keys(MODELS).map((m) => agg.filter((a) => a.model === m).reduce((s, a) => s + a.n, 0));
  const n = Math.max(0, ...perModel);
  let note;
  if (empty) note = "Wind direction has no meaningful average, so it gets no skill score.";
  else if (!n && state.baseline === "climatology") note = `The METAR archive has too short a record for ${cityOf(state.station)} to build a climatology.`;
  else note = `Skill = 1 − (model's mean squared error ÷ the guess's), on the same hours for both (up to ${fmtInt(n)} per model).`;
  $("#skill-note").textContent = note;
}

// ---------------------------------------------------------------- map

// Sequential ramp for error size: one hue, more ink = bigger error. Dark mode
// gets its own steps (lighter = more contrast on a dark surface).
const RAMP = {
  light: ["#b6d5f8", "#6aabf1", "#257de0", "#1757ac", "#0e3d7e"],
  dark: ["#1757ac", "#2370cd", "#338ced", "#6aabf1", "#b6d5f8"],
};
const isDark = () => matchMedia("(prefers-color-scheme: dark)").matches;
function rampColor(t) {
  const stops = RAMP[isDark() ? "dark" : "light"];
  const x = Math.min(Math.max(t, 0), 1) * (stops.length - 1);
  const i = Math.min(Math.floor(x), stops.length - 2);
  const f = x - i;
  const rgb = (h) => [1, 3, 5].map((k) => parseInt(h.slice(k, k + 2), 16));
  const [a, b] = [rgb(stops[i]), rgb(stops[i + 1])];
  return `rgb(${a.map((c, j) => Math.round(c + (b[j] - c) * f)).join(",")})`;
}

// Equirectangular projection, x squeezed by cos(41°S) so NZ keeps its shape.
const MAP_BOUNDS = { lon: [166.2, 178.8], lat: [-47.5, -34.2] };
const K = Math.cos((41 * Math.PI) / 180);

function renderMap() {
  const v = VARIABLES[state.variable];
  const lead = state.mapLead * 24;
  const container = $("#map");
  container.innerHTML = "";
  const width = Math.max(container.clientWidth, 280);
  const spanX = (MAP_BOUNDS.lon[1] - MAP_BOUNDS.lon[0]) * K;
  const spanY = MAP_BOUNDS.lat[1] - MAP_BOUNDS.lat[0];
  const s = width / spanX;
  const height = spanY * s;
  const px = (lon) => (lon - MAP_BOUNDS.lon[0]) * K * s;
  const py = (lat) => (MAP_BOUNDS.lat[1] - lat) * s;
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}` });
  container.appendChild(svg);
  const d = NZ_COAST.map((ring) => ring.map(([lon, lat], i) => `${i ? "L" : "M"}${px(lon).toFixed(1)},${py(lat).toFixed(1)}`).join("") + "Z").join("");
  svg.appendChild(svgEl("path", { d, class: "land" }));

  // Colour domain: every airport and model at this lead, so switching model
  // keeps the colours comparable.
  const all = DATA.meta.stations.flatMap((st) =>
    skillFor({ station: st.id, variable: state.variable, source: "previous_runs", lead }).map((a) => ({ ...a, id: st.id })),
  );
  const lo = Math.min(...all.map((a) => a.mae));
  const hi = Math.max(...all.map((a) => a.mae));
  const t = (x) => (hi > lo ? (x - lo) / (hi - lo) : 0.5);
  const rows = DATA.meta.stations
    .map((st) => ({ st, a: all.find((a) => a.id === st.id && a.model === state.mapModel) }))
    .filter((r) => r.a);
  const digits = v.digits === 0 ? 0 : 2;
  const tip = $("#tooltip");

  for (const { st, a } of rows) {
    const g = svgEl("g", { class: `marker${st.id === state.station ? " selected" : ""}`, tabindex: 0, role: "button", "aria-label": `${st.city}: ${fmt(a.mae, digits)} ${v.unit} average error` });
    const x = px(st.lon), y = py(st.lat);
    g.appendChild(svgEl("circle", { class: "ring", cx: x, cy: y, r: 13 }));
    g.appendChild(svgEl("circle", { class: "dot", cx: x, cy: y, r: 9, fill: rampColor(t(a.mae)) }));
    g.appendChild(svgEl("circle", { class: "hit", cx: x, cy: y, r: 20 }));
    const name = svgEl("text", { x: x + 16, y: y - 1 });
    name.textContent = st.city;
    const val = svgEl("text", { x: x + 16, y: y + 13, class: "value" });
    val.textContent = `${fmt(a.mae, digits)} ${v.unit}`;
    g.append(name, val);
    const select = () => { state.station = st.id; $("#station").value = st.id; renderAll(); };
    g.addEventListener("click", select);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(); } });
    g.addEventListener("pointermove", (e) => {
      const others = all.filter((o) => o.id === st.id).sort((p, q) => p.mae - q.mae);
      const rank = others.findIndex((o) => o.model === state.mapModel) + 1;
      const sign = a.bias > 0 ? "+" : "";
      tip.innerHTML = `<div class="t-head">${st.city}, ${state.mapLead} day${state.mapLead > 1 ? "s" : ""} ahead</div>
        <div class="t-row"><span>${MODELS[state.mapModel].label} average error</span><span>${fmt(a.mae, digits)} ${v.unit}</span></div>
        <div class="t-row"><span>Bias</span><span>${sign}${fmt(a.bias, digits)} ${v.unit}</span></div>
        <div class="t-row"><span>Rank here</span><span>${rank} of ${others.length}</span></div>
        <div class="t-row"><span>Pairs</span><span>${fmtInt(a.n)}</span></div>`;
      tip.hidden = false;
      const tx = e.clientX + 16 + tip.offsetWidth > window.innerWidth ? e.clientX - tip.offsetWidth - 16 : e.clientX + 16;
      tip.style.left = `${tx}px`;
      tip.style.top = `${e.clientY - 10}px`;
    });
    g.addEventListener("pointerleave", () => { tip.hidden = true; });
    svg.appendChild(g);
  }

  const stops = RAMP[isDark() ? "dark" : "light"];
  $("#map-scale").innerHTML = `Average ${v.label.toLowerCase()} error (${v.unit}), all models at this lead
    <div class="bar" style="background:linear-gradient(90deg, ${stops.join(", ")})"></div>
    <div class="ends"><span>${fmt(lo, digits)} smaller</span><span>bigger ${fmt(hi, digits)}</span></div>`;
  $("#map-ranking").innerHTML = rows
    .sort((p, q) => p.a.mae - q.a.mae)
    .map(({ st, a }) => `<li data-id="${st.id}" class="${st.id === state.station ? "selected" : ""}"><i style="background:${rampColor(t(a.mae))}"></i>${st.city}<span class="v">${fmt(a.mae, digits)} ${v.unit}</span></li>`)
    .join("");
  for (const li of document.querySelectorAll("#map-ranking li")) {
    li.addEventListener("click", () => { state.station = li.dataset.id; $("#station").value = li.dataset.id; renderAll(); });
  }
  $("#map-title").textContent = `Where ${MODELS[state.mapModel].label} misses most: ${v.label.toLowerCase()}`;
  $("#map-sub").textContent =
    `Average size of the ${v.label.toLowerCase()} error at each airport, ${state.mapLead} day${state.mapLead > 1 ? "s" : ""} ahead. ` +
    `${isDark() ? "Brighter" : "Darker"} means a bigger miss. Pick a model to compare; the colour scale stays the same.`;
}

function renderAll() {
  renderMap();
  renderRecent();
  renderGrowth();
  renderSkill();
  renderLeaderboard();
  renderRain();
}

// ---------------------------------------------------------------- boot

async function main() {
  const get = (f) => fetch(`data/${f}`).then((r) => r.json());
  const files = ["meta.json", "skill.json", "recent.json", "rain_skill.json", "rain_reliability.json", "skill_scores.json", "lead_time_decay.json"];
  const [meta, skill, recent, rainSkill, rainReliability, skillScores, decay] = await Promise.all(files.map(get));
  DATA = {
    meta, skill: table(skill), recent: table(recent),
    rainSkill: table(rainSkill), rainReliability: table(rainReliability),
    skillScores: table(skillScores), decay: table(decay),
  };

  const stationSel = $("#station");
  stationSel.innerHTML =
    `<option value="${ALL}">All airports</option>` +
    meta.stations.map((s) => `<option value="${s.id}">${s.city}</option>`).join("");
  stationSel.value = state.station;
  stationSel.addEventListener("change", () => { state.station = stationSel.value; renderAll(); });

  const varSel = $("#variable");
  varSel.innerHTML = Object.entries(VARIABLES).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("");
  varSel.value = state.variable;
  varSel.addEventListener("change", () => { state.variable = varSel.value; renderAll(); });

  for (const btn of document.querySelectorAll("#source button")) {
    btn.addEventListener("click", () => {
      state.source = btn.dataset.source;
      document.querySelectorAll("#source button").forEach((b) => b.setAttribute("aria-checked", String(b === btn)));
      renderGrowth();
    });
  }

  const modelGroup = $("#map-model");
  modelGroup.innerHTML = Object.entries(MODELS)
    .map(([k, m]) => `<button role="radio" aria-checked="${k === state.mapModel}" data-model="${k}" title="${m.long}">${m.label}</button>`)
    .join("");
  for (const btn of modelGroup.querySelectorAll("button")) {
    btn.addEventListener("click", () => {
      state.mapModel = btn.dataset.model;
      modelGroup.querySelectorAll("button").forEach((b) => b.setAttribute("aria-checked", String(b === btn)));
      renderMap();
    });
  }
  const leadSel = $("#map-lead");
  leadSel.innerHTML = [1, 2, 3, 4, 5, 6, 7].map((d) => `<option value="${d}">${d}</option>`).join("");
  leadSel.value = String(state.mapLead);
  leadSel.addEventListener("change", () => { state.mapLead = Number(leadSel.value); renderMap(); });

  for (const btn of document.querySelectorAll("#baseline button")) {
    btn.addEventListener("click", () => {
      state.baseline = btn.dataset.baseline;
      document.querySelectorAll("#baseline button").forEach((b) => b.setAttribute("aria-checked", String(b === btn)));
      renderSkill();
    });
  }

  renderTiles();
  renderAll();
  $("#footer").textContent = `Data up to ${nzTime.format(utc(meta.last_valid_at))} NZ time · page built ${nzTime.format(new Date(meta.generated_at))}.`;

  let resizeTimer;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(renderAll, 150); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { renderTiles(); renderAll(); });
}

main().catch((err) => {
  console.error(err);
  $("#tiles").innerHTML = `<div class="tile"><div class="label">Could not load the data. Try reloading the page.</div></div>`;
});
