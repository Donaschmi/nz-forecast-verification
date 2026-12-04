// Static front end for the NZ forecast verification marts.
// Reads the JSON written by `python -m nzweather export-site site/data`.

const MODELS = {
  ecmwf_ifs025: { label: "ECMWF", long: "ECMWF IFS (Europe)", slot: 1 },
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
const state = { station: "NZWN", variable: "temp_c", source: "previous_runs" };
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
    [fmtInt(DATA.meta.n_pairs), "forecasts checked against observations"],
    [`${days} days`, `since ${nzDay.format(utc(DATA.meta.first_valid_at))}`],
    [String(DATA.meta.stations.length), "airports, Auckland to Dunedin"],
    best ? [`±${fmt(best.mae)} °C`, `typical one-day temperature error of the best model (${MODELS[best.model].label})`] : null,
  ].filter(Boolean);
  $("#tiles").innerHTML = tiles.map(([v, l]) => `<div class="tile"><div class="value">${v}</div><div class="label">${l}</div></div>`).join("");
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
  $("#growth-note").textContent = live
    ? `Hourly forecasts are captured live, so this view fills in over time (${fmtInt(n)} pairs so far).`
    : `Based on ${fmtInt(n)} forecast/observation pairs.`;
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
  $("#rain-sub").textContent =
    `It was raining or drizzling in ${pct(rate)} of the hourly airport reports. ` +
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
    Best in each column in bold. "Rain forecast 2.0×" means the model forecast rain twice as often as it happened.</caption>`;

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
  const diagonal = { key: "perfect", name: "Perfectly calibrated", color: css("--axis"), dashed: true, noTooltip: true, points: [[0, 0], [100, 100]] };
  legend($("#rel-legend"), [...series, diagonal]);
  lineChart($("#rel-chart"), {
    series: [diagonal, ...series], yUnit: "%", digits: 0,
    xDomain: [0, 100], yDomain: [0, 100], xTicks: [0, 20, 40, 60, 80, 100],
    xFormat: (x) => `${x}%`, yTickFormat: (t) => `${t}%`,
    tooltipHead: (x) => `Forecast said ${x}% chance of rain; it rained:`,
  });
  const totalHours = [...rel.values()].reduce((s, a) => s + a.n, 0);
  const missing = Object.keys(MODELS).filter((m) => !relModels.includes(m)).map((m) => MODELS[m].label);
  $("#rel-note").textContent =
    "Rain probabilities are only in the live hourly forecasts, so this chart fills in as the site keeps running" +
    ` (${fmtInt(totalHours)} forecast hours so far).` +
    (missing.length && relModels.length ? ` ${missing.join(" and ")} publish no rain probability.` : "");
}

function renderAll() {
  renderRecent();
  renderGrowth();
  renderLeaderboard();
  renderRain();
}

// ---------------------------------------------------------------- boot

async function main() {
  const get = (f) => fetch(`data/${f}`).then((r) => r.json());
  const [meta, skill, recent, rainSkill, rainReliability] = await Promise.all(
    ["meta.json", "skill.json", "recent.json", "rain_skill.json", "rain_reliability.json"].map(get),
  );
  DATA = {
    meta, skill: table(skill), recent: table(recent),
    rainSkill: table(rainSkill), rainReliability: table(rainReliability),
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
