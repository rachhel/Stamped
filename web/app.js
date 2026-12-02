// Stamped: The Runway Passport, front end. No framework: four screens, one state object, fetch() calls to the Python server.

const THEME_COLORS = {
  "romance": "#b3456f", "craft": "#8a6420", "tailoring": "#2c4a7c",
  "real-life dressing": "#3f7652", "heritage": "#7d3a2a", "experimentation": "#5e47a0",
};
const CLUSTER_COLORS = ["#2c4a7c", "#b3456f", "#3f7652", "#8a6420", "#5e47a0"];

const state = { meta: null, year: null, city: null, seasonKey: null, season: null, theme: null, looks: null, wrapped: null,
  saved: new Map(), screen: 1, stamps: loadStamps() };
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Live mode talks to server.py. Static mode (GitHub Pages) reads files that scripts/export_static.py
// made by running the same agent ahead of time. The app switches to static mode if /api/meta isn't there.
let STATIC = false;
const slug = (v) => (v == null || v === "" ? "all" : String(v)).replace(/[^a-z0-9-]/gi, "_");

async function getJSON(url, opts) {
  const res = await fetch(url, opts);
  let data;
  try { data = await res.json(); } catch { throw new Error(`Couldn't read ${url}.`); }
  if (!res.ok) throw new Error(data.message || `Server error ${res.status}.`);
  return data;
}

async function api(path, body) {
  if (!STATIC) return getJSON(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const [route, query] = path.split("?");
  const q = new URLSearchParams(query || "");
  if (route === "/api/meta") return getJSON("data/meta.json");
  if (route === "/api/season") return getJSON(`data/season/${slug(q.get("key"))}__${slug(q.get("city"))}.json`);
  if (route === "/api/looks") return getJSON(`data/looks/${slug(body.season_key)}__${slug(body.city)}__${slug(body.theme)}.json`)
    .catch(() => ({ status: "error", message: "This combination wasn't saved in the online version. Try another season or theme.", trace: [] }));
  if (route === "/api/wrapped") return getJSON(`data/wrapped/${slug(body.season_key)}__${slug(body.theme)}.json`);
  if (route === "/api/vibe") return keywordVibe(body.text, body.city);
  throw new Error("Unknown request.");
}

// Same rules as agent.keyword_vibe, for the online version where there's no server to ask the model.
// The online version only knows how many shows each city had per season (not per theme), so with a city it
// keeps to seasons where that city had at least 15 shows; the looks screen still says so if a theme is thin there.
function keywordVibe(text, city) {
  text = (text || "").trim().slice(0, 300);
  if (!text) return { status: "error", message: "Describe a look first, like “sharp tailoring” or “90s minimal”." };
  const low = text.toLowerCase();
  let theme = "romance", best = 0;
  for (const t of state.meta.themes) {
    const words = t.words.concat((state.meta.vibe_words || {})[t.key] || []);
    const sc = words.filter((w) => low.includes(w.replace(/-$/, ""))).length;
    if (sc > best) { best = sc; theme = t.key; }
  }
  let pool = state.meta.years.flatMap((y) => y.seasons.filter((s) => s.offered)), note = null;
  if (city) {
    const here = pool.filter((s) => ((state.meta.cities.by_season[s.key] || {})[city] || 0) >= 15);
    if (here.length) pool = here;
    else { note = `${cityName(city)} doesn't have enough reviews to match a look, so this searched every city.`; city = null; }
  }
  const yr = text.match(/\b(19|20)\d{2}\b/), dec = low.match(/\b(?:'|20)?(\d)0s\b/);
  if (yr) pool = pool.filter((s) => s.key.endsWith(yr[0])).length ? pool.filter((s) => s.key.endsWith(yr[0])) : pool;
  else if (dec) {
    const d = +dec[1], start = d < 3 ? 2000 + d * 10 : 1900 + d * 10;
    const f = pool.filter((s) => { const y = +s.key.split("-").pop(); return y >= start && y < start + 10; });
    if (f.length) pool = f;
  }
  const share = state.meta.theme_share || {};
  pool.sort((a, b) => (share[b.key]?.[theme] || 0) - (share[a.key]?.[theme] || 0));
  const pick = pool[0], label = state.meta.themes.find((t) => t.key === theme).label;
  return { status: "ok", season_key: pick.key, theme, season_label: pick.label, theme_label: label, source: "keywords",
    city: city || null, city_name: city ? cityName(city) : null, note,
    reason: `the season in that range where reviews mention ${label.toLowerCase()} most`, trace: [] };
}

function setTheme(key) {
  const c = THEME_COLORS[key] || "#000000";
  document.documentElement.style.setProperty("--theme", c);
  document.documentElement.style.setProperty("--theme-wash", c + "1a");
}

// ---------- navigation ----------
function go(n) {
  const reachable = { 1: true, 2: !!state.seasonKey, 3: !!state.theme, 4: !!state.seasonKey && !!state.theme, 5: true };
  if (!reachable[n]) return;
  state.screen = n;
  for (let i = 1; i <= 5; i++) $(`#s${i}`).hidden = i !== n;
  document.querySelectorAll(".step").forEach((b) => {
    const k = +b.dataset.go;
    b.disabled = !reachable[k];
    if (k === n) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
  });
  $("#pass-btn").toggleAttribute("aria-current", n === 5);
  window.scrollTo({ top: 0 });
  $(`#s${n} h1`).setAttribute("tabindex", "-1");
  $(`#s${n} h1`).focus({ preventScroll: true });
  if (n === 1) renderGlobe();
  if (n === 2) renderThemes();
  if (n === 3 && !state.looks) loadLooks();
  if (n === 4) loadWrapped();
  if (n === 5) renderPassport();
}
document.querySelectorAll("[data-go]").forEach((el) => el.addEventListener("click", (e) => { e.preventDefault(); go(+el.dataset.go); }));

const seasonName = (s) => s === "pre-fall" ? "Pre-Fall" : s[0].toUpperCase() + s.slice(1);
const cityName = (k) => state.meta.cities.hubs.find((h) => h.key === k)?.name || "Every city";

// ---------- 1 · city map ----------
async function init() {
  try {
    state.meta = await getJSON("/api/meta");
  } catch {
    try { state.meta = await getJSON("data/meta.json"); STATIC = true; }
    catch (e) {
      $("#s1").innerHTML = `<div class="notice"><h2>The app can't reach its data</h2><p>Start the server with <code>python3 server.py</code>, then reload this page.</p></div>`;
      return;
    }
  }
  const years = state.meta.cities.years.filter((y) => Object.values(state.meta.cities.by_year[y] || {}).reduce((a, b) => a + b, 0) >= 40);
  state.years = years;
  const yEl = $("#year");
  yEl.min = years[0]; yEl.max = years[years.length - 1];
  state.year = years.includes(2016) ? 2016 : years[years.length - 1];
  yEl.value = state.year;
  yEl.addEventListener("input", () => setYear(+yEl.value));
  $("#play").addEventListener("click", togglePlay);
  const src = state.meta.cities.source;
  $("#map-note").textContent = src.show > src.house
    ? `City = where each show was held (from vogue-runway).`
    : `City = each house's home fashion week, estimated from its reviews${src.show ? `; ${src.show} shows use their real city` : ""}.`;
  updatePassCount();
  buildMap();
  setYear(state.year);
  go(1);
}

function cityCounts(year) { return state.meta.cities.by_year[year] || {}; }

function setYear(y) {
  if (!state.years.includes(y)) y = state.years.reduce((a, b) => Math.abs(b - y) < Math.abs(a - y) ? b : a);
  state.year = y;
  $("#year").value = y;
  $("#year-out").textContent = y;
  const counts = cityCounts(y), total = Object.values(counts).reduce((a, b) => a + b, 0);
  $("#board-year").textContent = y;
  $("#board-sub").textContent = `${total} reviewed shows across ${Object.keys(counts).length} cities`;
  const max = Math.max(...Object.values(counts), 1);
  $("#board-list").innerHTML = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([k, n]) => `
    <li><button class="dep" data-city="${k}" aria-pressed="${k === state.city}">
      <span class="dep-city">${esc(cityName(k))}</span>
      <span class="dep-bar" aria-hidden="true"><i style="width:${(n / max) * 100}%"></i></span>
      <span class="dep-n">${n}</span></button></li>`).join("");
  $("#board-list").querySelectorAll(".dep").forEach((b) => b.addEventListener("click", () => openCity(b.dataset.city)));
  drawPins();
  if (state.city && !$("#ticket").hidden) renderTicket();
}

let playTimer = null;
function togglePlay() {
  const btn = $("#play");
  if (playTimer) { clearInterval(playTimer); playTimer = null; btn.innerHTML = `<span aria-hidden="true">▶</span>`; btn.setAttribute("aria-label", "Play through the years"); return; }
  if (state.year >= state.years[state.years.length - 1]) setYear(state.years[0]);
  btn.innerHTML = `<span aria-hidden="true">❚❚</span>`; btn.setAttribute("aria-label", "Pause");
  playTimer = setInterval(() => {
    const i = state.years.indexOf(state.year);
    if (i >= state.years.length - 1) return togglePlay();
    setYear(state.years[i + 1]);
  }, 700);
}

// The globe: d3's orthographic projection, drawn in SVG. Drag to spin, scroll or pinch to zoom.
// Land comes from world-atlas (vendor/land-110m.json if you saved it, else a CDN); without it the globe still works.
let G = null;
const pinSize = (n) => n ? 3.5 + Math.sqrt(n) * 0.55 : 0;

function buildMap() {
  const el = $("#map");
  if (!window.d3) { el.classList.add("flat"); return; }
  const W = 1000, H = 560;
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${W} ${H}`).attr("class", "globe");
  const defs = svg.append("defs");
  const ocean = defs.append("radialGradient").attr("id", "g-ocean").attr("cx", "38%").attr("cy", "32%").attr("r", "75%");
  ocean.append("stop").attr("offset", "0%").attr("stop-color", "#2f4670");
  ocean.append("stop").attr("offset", "60%").attr("stop-color", "#1c2a47");
  ocean.append("stop").attr("offset", "100%").attr("stop-color", "#0f1729");
  const shade = defs.append("radialGradient").attr("id", "g-shade").attr("cx", "36%").attr("cy", "30%").attr("r", "80%");
  shade.append("stop").attr("offset", "0%").attr("stop-color", "#fff").attr("stop-opacity", .16);
  shade.append("stop").attr("offset", "55%").attr("stop-color", "#fff").attr("stop-opacity", 0);
  shade.append("stop").attr("offset", "100%").attr("stop-color", "#000").attr("stop-opacity", .35);
  const glow = defs.append("radialGradient").attr("id", "g-glow");
  glow.append("stop").attr("offset", "0%").attr("stop-color", "#e8b46a").attr("stop-opacity", .9);
  glow.append("stop").attr("offset", "100%").attr("stop-color", "#e8b46a").attr("stop-opacity", 0);

  const R0 = 265;
  const proj = d3.geoOrthographic().scale(R0).translate([W / 2, H / 2]).clipAngle(90).rotate([-5, -38]).precision(0.4);
  const path = d3.geoPath(proj);
  const shadow = svg.append("ellipse").attr("class", "g-shadow");
  const sphere = svg.append("path").datum({ type: "Sphere" }).attr("fill", "url(#g-ocean)");
  const grat = svg.append("path").datum(d3.geoGraticule10()).attr("class", "g-grat");
  const land = svg.append("path").attr("class", "g-land");
  const arcs = svg.append("g").attr("class", "g-arcs");
  const light = svg.append("path").datum({ type: "Sphere" }).attr("fill", "url(#g-shade)").attr("pointer-events", "none");
  const rim = svg.append("path").datum({ type: "Sphere" }).attr("class", "g-rim");
  const pins = svg.append("g").attr("class", "g-pins");
  G = { svg, proj, path, land, pins, arcs, shadow, sphere, grat, light, rim, W, H, R0, spinning: true };

  // Drag to spin (stops the slow auto-spin), wheel/pinch to zoom.
  let start = null;
  svg.call(d3.drag()
    .on("start", (e) => { G.spinning = false; start = { x: e.x, y: e.y, r: proj.rotate() }; })
    .on("drag", (e) => {
      const k = 0.25 * (G.R0 / proj.scale());
      proj.rotate([start.r[0] + (e.x - start.x) * k, Math.max(-80, Math.min(80, start.r[1] - (e.y - start.y) * k)), 0]);
      renderGlobe();
    }));
  svg.call(d3.zoom().scaleExtent([0.8, 3]).filter((e) => e.type === "wheel" || e.type.startsWith("touch"))
    .on("zoom", (e) => { G.spinning = false; proj.scale(G.R0 * e.transform.k); renderGlobe(); }));
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches)
    d3.timer(() => { if (G.spinning) { const r = proj.rotate(); proj.rotate([r[0] + 0.12, r[1], 0]); renderGlobe(); } });
  else G.spinning = false;

  loadLand().then((geo) => { if (geo) { G.land.datum(geo); renderGlobe(); } });
  renderGlobe();
}

async function loadLand() {
  for (const url of ["vendor/land-110m.json", "https://cdn.jsdelivr.net/npm/world-atlas@2/land-110m.json"]) {
    try { const res = await fetch(url); if (res.ok) return topoToGeo(await res.json(), "land"); } catch { /* try the next one */ }
  }
  return null;
}

// Minimal TopoJSON -> GeoJSON for world-atlas (quantized arcs, polygons and multipolygons).
function topoToGeo(topo, name) {
  const t = topo.transform, arcs = topo.arcs.map((arc) => {
    let x = 0, y = 0;
    return arc.map(([dx, dy]) => { x += dx; y += dy; return t ? [x * t.scale[0] + t.translate[0], y * t.scale[1] + t.translate[1]] : [dx, dy]; });
  });
  const ring = (ids) => {
    const pts = [];
    ids.forEach((i) => { const a = i < 0 ? arcs[~i].slice().reverse() : arcs[i]; a.forEach((p, k) => { if (k > 0 || !pts.length) pts.push(p); }); });
    return pts;
  };
  const obj = topo.objects[name], geoms = obj.type === "GeometryCollection" ? obj.geometries : [obj];
  const polys = [];
  geoms.forEach((g) => {
    if (g.type === "Polygon") polys.push(g.arcs.map(ring));
    if (g.type === "MultiPolygon") g.arcs.forEach((p) => polys.push(p.map(ring)));
  });
  return { type: "MultiPolygon", coordinates: polys };
}

function renderGlobe() {
  if (!G) return;
  const { proj, path, W, H } = G, R = proj.scale();
  G.shadow.attr("cx", W / 2).attr("cy", H / 2 + R * 0.98).attr("rx", R * 0.8).attr("ry", R * 0.08);
  [G.sphere, G.grat, G.light, G.rim].forEach((p) => p.attr("d", path));
  if (G.land.datum()) G.land.attr("d", path);
  // Flight path through the cities in your passport, in the order you stamped them.
  const route = [];
  state.stamps.forEach((x) => { const h = x.city && state.meta.cities.hubs.find((c) => c.key === x.city); if (h && (!route.length || route[route.length - 1] !== h)) route.push(h); });
  const legs = route.slice(1).map((h, i) => ({ type: "LineString", coordinates: [[route[i].lon, route[i].lat], [h.lon, h.lat]] }));
  G.arcs.selectAll("path").data(legs).join("path").attr("d", path);
  const center = proj.invert([W / 2, H / 2]);
  G.pins.selectAll("g.gpin").each(function (d) {
    const vis = d3.geoDistance([d.lon, d.lat], center) < Math.PI / 2 - 0.05;
    const [x, y] = proj([d.lon, d.lat]);
    d3.select(this).attr("transform", `translate(${x},${y})`).attr("visibility", vis ? "visible" : "hidden");
  });
  positionPop();
}

function drawPins() {
  if (!G) return;
  const counts = cityCounts(state.year);
  const data = state.meta.cities.hubs.filter((h) => counts[h.key]).map((h) => ({ ...h, n: counts[h.key] }));
  const g = G.pins.selectAll("g.gpin").data(data, (d) => d.key).join((enter) => {
    const e = enter.append("g").attr("class", "gpin").attr("tabindex", 0).attr("role", "button");
    e.append("circle").attr("class", "halo").attr("fill", "url(#g-glow)");
    e.append("circle").attr("class", "dot");
    e.append("text").attr("class", "lbl").attr("text-anchor", "middle");
    e.on("click", (ev, d) => openCity(d.key))
     .on("keydown", (ev, d) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); openCity(d.key); } });
    return e;
  });
  g.classed("sel", (d) => d.key === state.city).attr("aria-label", (d) => `${d.name}, ${d.n} shows in ${state.year}`);
  g.select(".halo").transition().duration(500).attr("r", (d) => pinSize(d.n) * 2.6);
  g.select(".dot").transition().duration(500).attr("r", (d) => pinSize(d.n));
  // Paris, London and Milan sit close together, so their labels go to different sides.
  const side = { paris: "left", milan: "right", london: "up" };
  g.select(".lbl")
    .attr("text-anchor", (d) => side[d.key] === "left" ? "end" : side[d.key] === "right" ? "start" : "middle")
    .attr("x", (d) => side[d.key] === "left" ? -pinSize(d.n) - 6 : side[d.key] === "right" ? pinSize(d.n) + 6 : 0)
    .attr("y", (d) => side[d.key] === "left" || side[d.key] === "right" ? 5 : -pinSize(d.n) - 8)
    .text((d) => (d.n >= 60 || d.key === state.city) ? d.name : "");
  renderGlobe();
}

function spinTo(lon, lat, dx = 0) {
  if (!G) return;
  G.spinning = false;
  // dx > 0 turns the city that many degrees left of centre (to leave room for the popup on its right).
  const from = G.proj.rotate(), to = [-lon - dx, Math.max(-60, Math.min(60, -lat + 8)), 0];
  const interp = d3.interpolate(from, to);
  d3.transition().duration(matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1100).ease(d3.easeCubicInOut)
    .tween("spin", () => (t) => { G.proj.rotate(interp(t)); renderGlobe(); });
}

// Example prompts for the text box: a different one each time a city opens. {city} becomes the city's name.
// Kept short so they fit the box even for the longest city names.
const VIBE_EXAMPLES = [
  "Casual streetwear in {city}",
  "Soft, flowy dresses that feel romantic",
  "A travel day to {city}",
  "Sharp tailoring for the office",
  "A night out in {city}",
  "Bold shapes that turn heads",
  "An easy weekend in {city}",
  "Handmade, embroidered details",
  "Cozy layers for a {city} winter",
  "Classic pieces that never date",
];
let vibeExample = Math.floor(Math.random() * VIBE_EXAMPLES.length);
function nextVibeExample(city) {
  vibeExample = (vibeExample + 1) % VIBE_EXAMPLES.length;
  $("#vibe").placeholder = VIBE_EXAMPLES[vibeExample].replace("{city}", cityName(city));
}

// Picking a city opens the boarding pass as a popup next to its pin (no scrolling).
let popOpener = null;
function openCity(key) {
  const pop = $("#ticket");
  if (pop.hidden) popOpener = document.activeElement;
  state.city = key;
  $("#vibe-out").textContent = "";
  nextVibeExample(key);
  const h = state.meta.cities.hubs.find((x) => x.key === key);
  const narrow = matchMedia("(max-width: 860px)").matches;
  if (h) spinTo(h.lon, h.lat, narrow ? 0 : 30);
  setYear(state.year);
  renderTicket();
  pop.hidden = false;
  positionPop();
  // The text box is the only thing to do here, so start there (not on phones, where it would pop the keyboard up).
  if (narrow) pop.focus({ preventScroll: true }); else $("#vibe").focus({ preventScroll: true });
}

function closePop() {
  const pop = $("#ticket");
  if (pop.hidden) return;
  pop.hidden = true;
  if (popOpener && document.contains(popOpener)) popOpener.focus({ preventScroll: true });
  popOpener = null;
}
$("#pop-close").addEventListener("click", closePop);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && state.screen === 1) closePop(); });

// Place the popup beside the selected pin, with its pointer on the pin. Called on every globe redraw,
// so it follows the pin while the globe spins. On narrow screens CSS turns it into a bottom sheet instead.
function positionPop() {
  const pop = $("#ticket");
  if (pop.hidden || !state.city) return;
  pop.classList.remove("above", "below", "left", "right");
  if (matchMedia("(max-width: 860px)").matches || !G) { pop.style.left = pop.style.top = ""; pop.style.visibility = ""; return; }
  const h = state.meta.cities.hubs.find((x) => x.key === state.city);
  const center = G.proj.invert([G.W / 2, G.H / 2]);
  if (!h || d3.geoDistance([h.lon, h.lat], center) > Math.PI / 2 - 0.05) { pop.style.visibility = "hidden"; return; }
  pop.style.visibility = "";
  const svg = G.svg.node(), pt = svg.createSVGPoint();
  if (!pop.offsetParent || !svg.getScreenCTM()) return;   // map screen not on view
  [pt.x, pt.y] = G.proj([h.lon, h.lat]);
  const scr = pt.matrixTransform(svg.getScreenCTM()), box = pop.offsetParent.getBoundingClientRect();
  const px = scr.x - box.left - pop.offsetParent.clientLeft, py = scr.y - box.top - pop.offsetParent.clientTop;
  const mapW = $("#map").clientWidth, mapH = $("#map").clientHeight, pw = pop.offsetWidth, ph = pop.offsetHeight;
  const gap = pinSize(cityCounts(state.year)[state.city] || 0) * (svg.getScreenCTM().a) + 16, m = 10;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  let side, left, top;
  if (py - gap - ph >= m) { side = "above"; top = py - gap - ph; left = clamp(px - pw / 2, m, mapW - pw - m); }
  else if (px + gap + pw <= mapW - m) { side = "right"; left = px + gap; top = clamp(py - ph / 2, m, Math.max(m, mapH - ph - m)); }
  else if (px - gap - pw >= m) { side = "left"; left = px - gap - pw; top = clamp(py - ph / 2, m, Math.max(m, mapH - ph - m)); }
  else { side = "below"; top = py + gap; left = clamp(px - pw / 2, m, mapW - pw - m); }
  pop.classList.add(side);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
  // Where the pointer sits along the popup's edge, so it always points at the pin.
  pop.style.setProperty("--ax", `${clamp(px - left, 20, pw - 20)}px`);
  pop.style.setProperty("--ay", `${clamp(py - top, 20, ph - 20)}px`);
}
window.addEventListener("resize", positionPop);

function renderTicket() {
  const city = state.city, h = state.meta.cities.hubs.find((x) => x.key === city);
  $("#ticket-city").textContent = cityName(city);
  $("#pop-city").textContent = cityName(city);
  $("#ticket-sub").textContent = h ? `${h.n_shows.toLocaleString()} reviewed shows in the archive` : "";
}

function pickSeason(key) {
  if (state.seasonKey !== key) { state.looks = null; state.wrapped = null; }
  state.seasonKey = key;
  state.year = +key.split("-").pop();
}

// Describe a look -> the agent picks a season and theme this city can show -> straight to the looks.
$("#vibe-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = $("#vibe").value.trim(), out = $("#vibe-out"), btn = $("#vibe-go");
  if (!text) { out.textContent = "Describe a look first, like “sharp tailoring” or “90s minimal”."; $("#vibe").focus(); return; }
  out.textContent = `Finding a season in ${cityName(state.city)}…`;
  btn.disabled = true;
  try {
    const r = await api("/api/vibe", { text, city: state.city });
    if (r.status !== "ok") { out.textContent = r.message; return; }
    state.vibe = { text, ...r };
    pickSeason(r.season_key);
    state.city = r.city || null;
    state.season = null; state.looks = null; state.wrapped = null; state.theme = null;
    out.textContent = "";
    closePop();
    chooseTheme(r.theme);
  } catch (err) { out.textContent = err.message; }
  finally { btn.disabled = false; }
});

// ---------- 2 · theme ----------
async function renderThemes() {
  $("#s2-h").textContent = "…";
  try {
    if (!state.season || state.season.key !== state.seasonKey || (state.season.city || null) !== (state.city || null))
      state.season = await api(`/api/season?key=${state.seasonKey}${state.city ? `&city=${state.city}` : ""}`);
  } catch (e) { $("#themes").innerHTML = `<div class="notice"><p>${esc(e.message)}</p><button class="btn" onclick="go(2)">Try again</button></div>`; return; }
  const s = state.season;
  $("#s2-h").textContent = `${s.city_name || "Every city"}, ${s.label}`;
  const max = Math.max(...s.themes.map((t) => t.share), 1);
  $("#themes").innerHTML = s.themes.map((t) => `
    <button class="theme" data-key="${esc(t.key)}" style="--c:${THEME_COLORS[t.key]}" ${t.enough === false ? 'data-thin="1"' : ""}>
      <span class="tno" aria-hidden="true">${s.themes.indexOf(t) + 1}</span>
      <span class="tname">${esc(t.label)}</span>
      <span class="track" aria-hidden="true"><span class="fill" style="width:${(t.share / max) * 100}%"></span></span>
      <span class="num"><b>${t.share}%</b><br>${t.count} review${t.count === 1 ? "" : "s"}${t.enough === false ? " · thin" : ""}</span>
    </button>`).join("");
  $("#themes").querySelectorAll(".theme").forEach((b) => b.addEventListener("click", () => chooseTheme(b.dataset.key)));
}

function chooseTheme(key) {
  if (state.theme !== key) { state.looks = null; state.wrapped = null; }
  state.theme = key;
  setTheme(key);
  go(3);
}

// ---------- 3 · looks ----------
const AGENT_STEPS = ["Checking in: counting who talked about it", "Packing the best lines from the reviews",
  "Seating one look per house", "Writing the captions", "Security check: every caption against its review"];

const LUGGAGE = `<svg class="luggage" viewBox="0 0 320 120" aria-hidden="true">
  <path class="route" d="M10 100 C 90 10, 230 10, 310 100" fill="none"/>
  <g class="plane"><path d="M0 0 l14 4 l6 -6 l3 1 l-3 7 l10 3 l-1 3 l-10 -2 l-3 7 l-3 1 l1 -8 l-14 -4z"/></g>
  <g transform="translate(130 58)"><g class="case">
    <rect x="6" y="-8" width="20" height="8" rx="3" fill="none" stroke-width="3"/>
    <rect x="0" y="0" width="60" height="44" rx="6"/>
    <rect x="12" y="10" width="14" height="10" rx="2" class="tag"/>
    <line x1="0" y1="30" x2="60" y2="30"/>
    <circle cx="10" cy="48" r="4"/><circle cx="50" cy="48" r="4"/>
  </g></g></svg>`;

async function loadLooks() {
  const label = state.meta.themes.find((t) => t.key === state.theme)?.label;
  const sk = state.seasonKey, sLabel = seasonName(sk.split("-").slice(0, -1).join("-")) + " " + sk.split("-").pop();
  $("#s3-h").textContent = `${label} in ${state.city ? cityName(state.city) + ", " : ""}${sLabel}`;
  const body = $("#looks-body");
  body.innerHTML = `<div class="loading">${LUGGAGE}<p>Packing your looks for ${esc(state.city ? cityName(state.city) : "every city")}…</p><ol>${AGENT_STEPS.map((s) => `<li>${s}</li>`).join("")}</ol></div>`;
  const items = body.querySelectorAll("li");
  let i = 0;
  const tick = setInterval(() => { if (i < items.length) items[i++].classList.add("on"); }, 450);
  try {
    state.looks = await api("/api/looks", { season_key: state.seasonKey, theme: state.theme, city: state.city });
  } catch (e) {
    clearInterval(tick);
    body.innerHTML = `<div class="notice"><h2>The spread didn't load</h2><p>${esc(e.message)}</p><div class="actions"><button class="btn" id="retry">Try again</button></div></div>`;
    $("#retry").addEventListener("click", loadLooks);
    return;
  }
  clearInterval(tick);
  renderLooks();
  if (state.looks.status === "ok") addStamp(state.looks);
}

// When the looks came from "What are you in the mood for?", say what was picked and why.
function vibeWhyHTML() {
  const v = state.vibe;
  if (!v || v.season_key !== state.seasonKey || v.theme !== state.theme || (v.city || null) !== (state.city || null)) return "";
  // The model's reason is a full sentence; the keyword fallback's is a phrase ("the season in that range where…").
  const reason = (v.reason || "").trim().replace(/\.$/, "");
  const why = !reason ? "" : v.source === "llm" ? ` ${reason}.` : ` Picked as ${reason}.`;
  return `<p class="vibe-why">For “${esc(v.text)}”: <b>${esc(v.theme_label)}</b> in ${esc(v.city_name || "every city")}, ${esc(v.season_label)}.${esc(why)}${v.note ? ` ${esc(v.note)}` : ""}
    <button type="button" class="link" data-go="2">Try another theme</button></p>`;
}

document.addEventListener("click", (e) => { if (e.target.closest(".vibe-why [data-go]")) go(2); });

function renderLooks() {
  const r = state.looks, body = $("#looks-body");
  if (r.status === "thin") {
    body.innerHTML = `${vibeWhyHTML()}<div class="notice"><h2>Not enough to show here</h2><p>${esc(r.message)}</p>
      ${r.city && r.all_cities_count ? `<div class="actions"><button class="btn primary" id="all-cities">Search every city instead · ${r.all_cities_count} reviews</button></div>` : ""}
      ${r.suggestions.length ? `<p>Closest seasons with more ${esc(r.theme.toLowerCase())} reviews:</p><div class="actions">${r.suggestions.map((s) =>
        `<button class="btn" data-key="${s.key}">${esc(s.label)} · ${s.count} reviews</button>`).join("")}</div>` : ""}
      <div class="actions"><button class="link" data-go2>Pick another theme</button></div></div>${traceHTML(r.trace)}`;
    body.querySelectorAll("[data-key]").forEach((b) => b.addEventListener("click", () => {
      const t = state.theme; pickSeason(b.dataset.key); state.city = null; state.season = null; state.theme = null; chooseTheme(t);
    }));
    $("#all-cities")?.addEventListener("click", () => { state.city = null; state.looks = null; loadLooks(); });
    body.querySelector("[data-go2]").addEventListener("click", () => go(2));
    return;
  }
  if (r.status !== "ok") { body.innerHTML = `<div class="notice"><p>${esc(r.message)}</p></div>`; return; }
  const llmOn = r.looks.some((l) => l.source === "llm");
  body.innerHTML = `${vibeWhyHTML()}
    ${r.summary ? `<p class="summary">${esc(r.summary)}</p>` : ""}
    <p class="facts">${r.count} of this season's reviews${r.city_name ? ` in ${esc(r.city_name)}` : ""} mention it (${r.share}%). Here's how ${r.looks.length} different houses did it.
      ${llmOn ? "" : "Captions are off, so each look shows the review sentence that uses the theme's words."}</p>
    <div class="looks">${r.looks.map(lookHTML).join("")}</div>
    <div class="actions"><button class="btn primary" id="to-4">Play my season Wrapped</button><button class="btn" data-back>Try another theme</button><button class="btn" data-pp>Open my passport</button></div>
    ${traceHTML(r.trace)}`;
  body.querySelectorAll(".save").forEach((b) => b.addEventListener("click", () => toggleSave(+b.dataset.rec, b)));
  $("#to-4").addEventListener("click", () => go(4));
  body.querySelector("[data-back]").addEventListener("click", () => go(2));
  body.querySelector("[data-pp]").addEventListener("click", () => go(5));
}

function photoHTML(l) {
  const p = l.photos && l.photos[0];
  return `<div class="photo">${p ? `<img src="${esc(p.url)}" alt="Runway look from ${esc(l.house)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}
    <span class="house-mark">${esc(l.house)}</span></div>`;
}

function lookHTML(l) {
  const saved = state.saved.has(l.record);
  return `<article class="look">
    ${photoHTML(l)}
    <h3>${esc(l.house)}</h3><p class="group">${esc(l.group)}</p>
    ${l.caption ? `<p class="cap">${esc(l.caption)}</p>` : ""}
    <blockquote>“${esc(l.quote)}”</blockquote>
    <p class="src">${l.source === "llm" ? "Caption checked: the quote is from this review." : "From the review."}</p>
    <div class="row"><a href="${esc(l.url)}" target="_blank" rel="noopener">Read the review</a>
      <button class="btn save" data-rec="${l.record}" aria-pressed="${saved}">${saved ? "Saved" : "Save look"}</button></div>
  </article>`;
}

function toggleSave(rec, btn) {
  const l = state.looks.looks.find((x) => x.record === rec);
  if (state.saved.has(rec)) state.saved.delete(rec); else state.saved.set(rec, { ...l, theme: state.looks.theme, season: state.looks.season });
  const on = state.saved.has(rec);
  btn.setAttribute("aria-pressed", on);
  btn.textContent = on ? "Saved" : "Save look";
}

function traceHTML(steps) {
  return `<details class="trace"><summary>How this was made</summary><ol>${steps.map((s) =>
    `<li class="${s.ok ? "" : "bad"}"><b>${esc(s.name)}.</b> ${esc(s.detail)}${s.decision ? `<span class="dec">Decision: ${esc(s.decision)}</span>` : ""}</li>`).join("")}</ol></details>`;
}

// ---------- 4 · wrapped ----------
async function loadWrapped() {
  const body = $("#wrapped-body");
  $("#s4-kicker").textContent = `${state.season?.label || ""} Wrapped`;
  $("#s4-h").textContent = "";
  if (state.wrapped && state.wrapped.season_key === state.seasonKey) return renderWrapped();
  body.innerHTML = `<div class="loading"><p>Wrapping up your season…</p></div>`;
  try {
    state.wrapped = await api("/api/wrapped", { season_key: state.seasonKey, theme: state.theme });
  } catch (e) {
    body.innerHTML = `<div class="notice"><h2>The Wrapped didn't load</h2><p>${esc(e.message)}</p><div class="actions"><button class="btn" id="retry4">Try again</button></div></div>`;
    $("#retry4").addEventListener("click", loadWrapped);
    return;
  }
  renderWrapped();
}

function renderWrapped() {
  const w = state.wrapped;
  $("#s4-kicker").textContent = "";
  $("#s4-h").textContent = `${w.season} Wrapped`;
  $("#wrapped-body").innerHTML = `<div id="story-wrap"></div>
    <section class="details"><h2 class="details-h">The details</h2><p class="lede">Everything from the story in one place, plus the season map and how it was made.</p><div id="wrapped-details"></div></section>`;
  renderStory(w);
  renderDetails();
}

function renderDetails() {
  const w = state.wrapped, body = $("#wrapped-details");
  const max = Math.max(...w.top.map((t) => t.share));
  const yours = w.your_theme;
  const ch = w.changes;
  body.innerHTML = `
    <p class="summary">${esc(w.headline)}</p>
    <p class="hint">${w.headline_source === "llm" ? "Headline written by the model; its numbers are checked against the stats." : "Headline from a template."}</p>
    <div class="wrap-grid">
      <div class="panel span-4"><h2>Reviewed shows</h2><p class="big">${w.shows}</p><p>from ${w.houses} houses</p></div>
      <div class="panel span-4"><h2>Top theme</h2><p class="big">${esc(w.top[0].theme)}</p><p>in ${w.top[0].share}% of reviews</p></div>
      <div class="panel span-4"><h2>Your theme</h2>${yours ? `<p class="big">${esc(yours.theme)}</p><p>${yours.share}% of reviews, number ${yours.rank} of 6 this season</p>` : "<p>None picked yet.</p>"}</div>
      <div class="panel span-6"><h2>Every theme this season</h2><ul class="bars">${w.top.map((t) => `
        <li class="${t.key === state.theme ? "yours" : ""}"><span>${esc(t.theme)}</span><span class="track"><span class="fill" style="width:${(t.share / max) * 100}%"></span></span><span>${t.share}%</span></li>`).join("")}</ul></div>
      <div class="panel span-6"><h2>Compared with a year earlier</h2>${ch ? `
        ${ch.rising ? `<p>Rising: <b>${esc(ch.rising.theme)}</b>, up ${ch.rising.points} points since ${esc(ch.vs)}.</p>` : `<p>No theme rose since ${esc(ch.vs)}.</p>`}
        ${ch.falling ? `<p>Falling: <b>${esc(ch.falling.theme)}</b>, down ${Math.abs(ch.falling.points)} points.</p>` : `<p>No theme fell.</p>`}` : "<p>Not enough reviews the year before to compare.</p>"}</div>
      ${w.ml ? `
      <div class="panel span-4"><h2>Season type</h2><p class="big" style="font-size:30px">${esc(w.ml.cluster)}</p><p>One of ${Object.keys(w.ml.clusters).length} groups found by K-Means in how reviews mixed the six themes.</p></div>
      <div class="panel span-8"><h2>Closest season</h2><p class="big">${esc(w.ml.twin.label)}</p>
        <p>The season whose reviews mixed the themes most like ${esc(w.season)}. Also close: ${w.ml.nearest.slice(1).map((n) => esc(n.label)).join(", ")}.</p>
        <div class="actions"><button class="btn" id="open-twin">Open ${esc(w.ml.twin.label)}</button></div></div>
      <div class="panel span-12 map"><h2>Where ${esc(w.season)} sits among ${w.ml.map.length} seasons</h2>${mapSVG(w)}
        <p class="note">Each dot is a season, coloured by its K-Means group. Seasons closer together were written about more alike. The map squeezes six themes into two dimensions, so read it as a rough picture.</p></div>` : `
      <div class="panel span-12"><h2>Closest season</h2><p>This season has too few reviews to compare with others.</p></div>`}
      ${state.saved.size ? `<div class="panel span-12"><h2>Your saved looks</h2><div class="saved-list">${[...state.saved.values()].map((l) =>
        `<div>${photoHTML(l)}<p class="group">${esc(l.house)} · ${esc(l.theme)}, ${esc(l.season)}</p></div>`).join("")}</div></div>` : ""}
    </div>
    <div class="actions"><button class="btn" data-g="3">Back to the looks</button><button class="btn" data-g="5">Open my passport</button><button class="btn" data-g="1">Fly somewhere new</button></div>
    ${traceHTML(w.trace)}`;
  if (w.ml) $("#open-twin").addEventListener("click", async () => {
    pickSeason(w.ml.twin.key); state.city = null; state.season = null; state.theme = null; go(2);
  });
  body.querySelectorAll("[data-g]").forEach((b) => b.addEventListener("click", () => go(+b.dataset.g)));
}

// ---------- the story: Spotify-Wrapped-style slides ----------
const labelToKey = (label) => state.meta.themes.find((t) => t.label === label)?.key;

function buildSlides(w) {
  const top = w.top[0], yours = w.your_theme, ch = w.changes, ml = w.ml;
  const yourColor = THEME_COLORS[state.theme] || "#000";
  const S = [];
  S.push({ bg: "#000", fg: "#fff", html: `
    <p class="s-kicker">Stamped: The Runway Passport</p>
    <p class="s-mega s-serif" style="color:${yourColor === "#000" ? "#fff" : yourColor}">${esc(w.season)}</p>
    <p class="s-line">was a whole moment.<br>Let's see what the runway was talking about.</p>
    <p class="s-tap"><span class="on-touch">Tap or press → to start</span><span class="on-desk">Click the arrow or press → to start</span></p>` });
  S.push({ bg: THEME_COLORS[top.key], fg: "#fff", html: `
    <p class="s-line">Vogue reviewed</p>
    <p class="s-mega" data-count="${w.shows}">${w.shows}</p>
    <p class="s-line big">shows from ${w.houses} houses</p>` });
  S.push({ bg: "#f4e9df", fg: "#000", html: `
    <p class="s-line">The word everyone kept using was…</p>
    <p class="s-huge s-serif reveal" style="color:${THEME_COLORS[top.key]}">${esc(top.theme)}</p>
    <p class="s-line">It came up in <b>${top.share}%</b> of the season's reviews.</p>` });
  S.push({ bg: "#111", fg: "#fff", html: `
    <p class="s-line">The season's top themes</p>
    <ol class="s-rank">${w.top.map((t, i) => `
      <li class="${t.key === state.theme ? "you" : ""}" style="--c:${THEME_COLORS[t.key]}; --d:${i * 120}ms">
        <span class="n">${i + 1}</span><span class="t">${esc(t.theme)}</span><span class="p">${t.share}%</span></li>`).join("")}</ol>` });
  if (yours) {
    const verdict = yours.rank === 1 ? "And so did everyone else: it was the season's #1." :
      yours.rank <= 3 ? `It made the top three, at #${yours.rank}.` : `It came in at #${yours.rank}, a little off the main runway.`;
    S.push({ bg: yourColor, fg: "#fff", html: `
      <p class="s-line">You came for</p>
      <p class="s-huge s-serif">${esc(yours.theme)}</p>
      <p class="s-line big">${verdict}</p>
      <p class="s-line">${yours.count} reviews mentioned it, ${yours.share}% of the season.</p>
      ${lookStrip()}` });
  }
  if (ch && ch.rising) {
    const k = labelToKey(ch.rising.theme);
    S.push({ bg: "#fff", fg: "#000", html: `
      <p class="s-line">Glow-up of the season</p>
      <p class="s-huge s-serif" style="color:${THEME_COLORS[k]}">${esc(ch.rising.theme)}</p>
      <p class="s-mega up" style="color:${THEME_COLORS[k]}">+${ch.rising.points}</p>
      <p class="s-line">points since ${esc(ch.vs)}${ch.falling ? `, while ${esc(ch.falling.theme)} cooled off (${ch.falling.points})` : ""}.</p>` });
  }
  if (ml) {
    const c = CLUSTER_COLORS[Object.values(ml.clusters).indexOf(ml.cluster) % CLUSTER_COLORS.length];
    S.push({ bg: c, fg: "#fff", html: `
      <p class="s-line">Your season's personality</p>
      <p class="s-huge s-serif">${esc(ml.cluster.replace(/ seasons$/, ""))}</p>
      <p class="s-line">One of ${Object.keys(ml.clusters).length} personalities a K-Means model found across ${ml.map.length} seasons of reviews.</p>` });
    S.push({ bg: "#000", fg: "#fff", html: `
      <p class="s-line">Your season's twin is…</p>
      <p class="s-huge s-serif reveal" style="color:${yourColor === "#000" ? "#fff" : yourColor}">${esc(ml.twin.label)}</p>
      <p class="s-line">Its reviews mixed the themes most like ${esc(w.season)}. Also close: ${ml.nearest.slice(1).map((n) => esc(n.label)).join(" and ")}.</p>` });
  }
  if (state.stamps.length) {
    const cities = new Set(state.stamps.map((x) => x.city || "all")), themes = new Set(state.stamps.map((x) => x.theme));
    S.push({ bg: "#1f2d4a", fg: "#f3ead2", html: `
      <p class="s-line">Your passport so far</p>
      <p class="s-mega" data-count="${state.stamps.length}">${state.stamps.length}</p>
      <p class="s-line big">stamp${state.stamps.length > 1 ? "s" : ""} from ${cities.size} cit${cities.size > 1 ? "ies" : "y"}, ${themes.size} of 6 themes collected</p>
      <div class="s-stamps">${state.stamps.slice(-4).map((x, i) => stampSVG(x, i)).join("")}</div>` });
  }
  if (state.saved.size) {
    S.push({ bg: "#f4e9df", fg: "#000", html: `
      <p class="s-line">Your picks</p>
      <div class="s-picks">${[...state.saved.values()].slice(0, 4).map((l) => `<div>${photoHTML(l)}<p>${esc(l.house)}</p></div>`).join("")}</div>
      <p class="s-line">${state.saved.size} look${state.saved.size > 1 ? "s" : ""} saved for your board.</p>` });
  }
  S.push({ bg: yourColor === "#000" ? "#2c4a7c" : yourColor, fg: "#fff", summary: true, html: `
    <div class="s-card">
      <p class="s-card-title">${esc(w.season)} Wrapped</p>
      <p class="s-card-head s-serif">${esc(w.headline)}</p>
      <dl>
        <div><dt>Shows</dt><dd>${w.shows}</dd></div>
        <div><dt>Top theme</dt><dd>${esc(top.theme)}</dd></div>
        ${yours ? `<div><dt>Your theme</dt><dd>${esc(yours.theme)} #${yours.rank}</dd></div>` : ""}
        ${ch && ch.rising ? `<div><dt>Glow-up</dt><dd>${esc(ch.rising.theme)} +${ch.rising.points}</dd></div>` : ""}
        ${state.stamps.length ? `<div><dt>Stamps</dt><dd>${state.stamps.length}</dd></div>` : ""}
        ${ml ? `<div><dt>Personality</dt><dd>${esc(ml.cluster.replace(/ seasons$/, ""))}</dd></div><div><dt>Twin</dt><dd>${esc(ml.twin.label)}</dd></div>` : ""}
      </dl>
      <p class="s-card-foot">Stamped: The Runway Passport · data from Vogue Runway reviews</p>
    </div>
    <div class="s-actions">
      <button class="s-btn" data-act="copy">Copy my Wrapped</button>
      <button class="s-btn ghost" data-act="replay">Watch again</button>
      ${ml ? `<button class="s-btn ghost" data-act="twin">Open ${esc(ml.twin.label)}</button>` : ""}
      <button class="s-btn ghost" data-act="passport">My passport</button>
      <button class="s-btn ghost" data-act="new">Fly somewhere new</button>
    </div>` });
  return S;
}

// A strip of the theme's runway photos for the story, when photos are matched.
function lookStrip() {
  const withPhotos = (state.looks?.looks || []).filter((l) => l.photos && l.photos.length).slice(0, 3);
  if (!withPhotos.length) return "";
  return `<div class="s-strip">${withPhotos.map((l) => `<figure><img src="${esc(l.photos[0].url)}" alt="Runway look from ${esc(l.house)}"
    referrerpolicy="no-referrer" onerror="this.closest('figure').remove()"><figcaption>${esc(l.house)}</figcaption></figure>`).join("")}</div>`;
}

let storyIndex = 0, storySlides = [];
function renderStory(w) {
  storySlides = buildSlides(w);
  storyIndex = 0;
  $("#story-wrap").innerHTML = `
    <div class="story" id="story" tabindex="0" aria-roledescription="story" aria-label="${esc(w.season)} Wrapped, ${storySlides.length} slides. Use the arrow keys to move.">
      <div class="s-bars">${storySlides.map(() => `<span><i></i></span>`).join("")}</div>
      <div class="s-slide" id="s-slide" aria-live="polite"></div>
      <button class="s-nav prev" aria-label="Previous slide"></button>
      <button class="s-nav next" aria-label="Next slide"></button>
      <p class="s-count" id="s-count" aria-hidden="true"></p>
    </div>`;
  const story = $("#story");
  story.querySelector(".prev").addEventListener("click", () => showSlide(storyIndex - 1));
  story.querySelector(".next").addEventListener("click", () => showSlide(storyIndex + 1));
  story.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight" || e.key === " ") { e.preventDefault(); showSlide(storyIndex + 1); }
    if (e.key === "ArrowLeft") { e.preventDefault(); showSlide(storyIndex - 1); }
  });
  showSlide(0);
  story.focus({ preventScroll: true });
}

function showSlide(i) {
  if (i < 0 || i >= storySlides.length) return;
  storyIndex = i;
  const sl = storySlides[i], story = $("#story"), box = $("#s-slide");
  story.style.setProperty("--bg", sl.bg);
  story.style.setProperty("--fg", sl.fg);
  story.classList.toggle("is-summary", !!sl.summary);
  box.dataset.shape = sl.summary ? "none" : String(i % 4);
  box.innerHTML = `<div class="s-inner">${sl.html}</div>`;
  story.querySelectorAll(".s-bars span").forEach((b, j) => b.className = j < i ? "done" : j === i ? "now" : "");
  story.querySelector(".prev").hidden = i === 0;
  story.querySelector(".next").hidden = i === storySlides.length - 1;
  $("#s-count").textContent = `${i + 1} / ${storySlides.length}`;
  box.querySelectorAll("[data-count]").forEach(countUp);
  box.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); storyAction(b.dataset.act, b); }));
}

function countUp(el) {
  const end = +el.dataset.count;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const t0 = performance.now(), dur = 1000;
  const step = (t) => { const p = Math.min(1, (t - t0) / dur); el.textContent = Math.round(end * (1 - Math.pow(1 - p, 3))); if (p < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}

async function storyAction(act, btn) {
  const w = state.wrapped;
  if (act === "replay") showSlide(0);
  if (act === "new") go(1);
  if (act === "twin") { pickSeason(w.ml.twin.key); state.city = null; state.season = null; state.theme = null; go(2); }
  if (act === "passport") go(5);
  if (act === "copy") {
    const lines = [`My ${w.season} Wrapped`, w.headline, `${w.shows} shows · top theme ${w.top[0].theme}`,
      w.your_theme ? `My theme: ${w.your_theme.theme} (#${w.your_theme.rank})` : "", w.ml ? `Twin season: ${w.ml.twin.label}` : ""].filter(Boolean);
    try { await navigator.clipboard.writeText(lines.join("\n")); btn.textContent = "Copied"; }
    catch { btn.textContent = "Copy didn't work in this browser"; }
  }
}

function mapSVG(w) {
  const pts = w.ml.map, W = 1000, H = 420, pad = 40;
  const xs = pts.map((p) => p.xy[0]), ys = pts.map((p) => p.xy[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const X = (v) => pad + ((v - x0) / (x1 - x0)) * (W - 2 * pad), Y = (v) => H - pad - ((v - y0) / (y1 - y0)) * (H - 2 * pad);
  const you = pts.find((p) => p.key === w.season_key), twin = pts.find((p) => p.key === w.ml.twin.key);
  const dots = pts.map((p) => `<circle cx="${X(p.xy[0]).toFixed(1)}" cy="${Y(p.xy[1]).toFixed(1)}" r="${p === you || p === twin ? 9 : 6}"
      fill="${CLUSTER_COLORS[p.cluster % CLUSTER_COLORS.length]}" fill-opacity="${p === you || p === twin ? 1 : .45}"><title>${esc(p.label)}</title></circle>`).join("");
  const label = (p, txt, dy) => p ? `<text x="${X(p.xy[0])}" y="${Y(p.xy[1]) + dy}" text-anchor="middle" font-size="22" font-weight="500" font-family="'Helvetica Neue', Helvetica, 'Nimbus Sans', Arial, sans-serif" paint-order="stroke" stroke="#fff" stroke-width="5">${esc(txt)}</text>` : "";
  const legend = Object.entries(w.ml.clusters).map(([k, name], i) =>
    `<g transform="translate(${pad},${H + 22 + i * 26})"><circle r="6" cx="6" cy="-6" fill="${CLUSTER_COLORS[k % CLUSTER_COLORS.length]}"/><text x="18" y="0" font-size="17" font-family="'Helvetica Neue', Helvetica, 'Nimbus Sans', Arial, sans-serif" fill="#5e5e5e">${esc(name)}</text></g>`).join("");
  return `<svg viewBox="0 0 ${W} ${H + 24 + Object.keys(w.ml.clusters).length * 26}" role="img" aria-label="Map of seasons by theme mix; ${esc(w.season)} and its closest season are labelled">
    ${twin && you ? `<line x1="${X(you.xy[0])}" y1="${Y(you.xy[1])}" x2="${X(twin.xy[0])}" y2="${Y(twin.xy[1])}" stroke="#000" stroke-dasharray="4 4"/>` : ""}
    ${dots}${label(you, w.season, -18)}${label(twin, w.ml.twin.label + " (closest)", 34)}${legend}</svg>`;
}

// ---------- passport ----------
// Stamps live in this browser (localStorage), so your passport is still there next visit.
function loadStamps() { try { return JSON.parse(localStorage.getItem("sw-stamps") || "[]"); } catch { return []; } }
function saveStamps() { try { localStorage.setItem("sw-stamps", JSON.stringify(state.stamps)); } catch { /* private mode: keep in memory */ } }
function updatePassCount() { $("#pass-count").textContent = state.stamps.length; }

function addStamp(r) {
  const id = `${r.season_key}|${r.city || "all"}|${r.theme_key}`;
  const old = state.stamps.findIndex((x) => x.id === id);
  if (old >= 0) state.stamps.splice(old, 1);
  state.stamps.push({ id, season_key: r.season_key, season: r.season, city: r.city || null, city_name: r.city_name || "Every city",
    theme: r.theme_key, theme_label: r.theme, houses: r.looks.map((l) => l.house), date: new Date().toISOString().slice(0, 10) });
  saveStamps(); updatePassCount();
  stampIt(state.stamps[state.stamps.length - 1], old < 0);
}

// A big rubber stamper drops in at the top right, slams down, leaves the stamp in ink,
// then the stamp flies into the Passport button.
function stamperSVG(ink) {
  return `<svg viewBox="0 0 140 200" aria-hidden="true">
    <ellipse cx="70" cy="22" rx="26" ry="20" fill="#5c3a22"/><ellipse cx="62" cy="15" rx="9" ry="5" fill="#fff" opacity=".18"/>
    <rect x="58" y="36" width="24" height="16" rx="4" fill="#7a4d2e"/>
    <path d="M48 50 Q70 44 92 50 L102 120 Q70 128 38 120 Z" fill="#9a6440"/>
    <path d="M56 54 Q60 52 64 52 L60 118 Q54 118 50 117 Z" fill="#fff" opacity=".14"/>
    <rect x="22" y="116" width="96" height="14" rx="3" fill="#c9a960"/>
    <rect x="10" y="128" width="120" height="44" rx="6" fill="#1f2d4a"/>
    <text x="70" y="156" text-anchor="middle" font-size="11" font-weight="600" letter-spacing="3" fill="#c9a960">STAMPED</text>
    <rect x="14" y="172" width="112" height="12" rx="2" fill="${ink}"/></svg>`;
}

let stampRun = 0;
async function stampIt(x, isNew) {
  const run = ++stampRun, fx = $("#stamper-fx");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const anim = (el, frames, opts) => el.animate(frames, { fill: "forwards", ...opts }).finished.catch(() => {});
  fx.getAnimations({ subtree: true }).forEach((a) => a.cancel());
  $("#stamp-live").textContent = `${isNew ? "Stamped" : "Stamp updated"}: ${x.city_name}, ${x.season}, ${x.theme_label}`;
  fx.innerHTML = `<div class="fx-imprint">${stampSVG(x, 0)}</div>
    <div class="fx-stamper">${stamperSVG(THEME_COLORS[x.theme] || "#1f2d4a")}</div>
    <p class="fx-cap"><b>${isNew ? "Stamped" : "Stamp updated"}</b>${esc(x.city_name)} · ${esc(x.season)} · ${esc(x.theme_label)}</p>`;
  fx.style.top = `${Math.max(0, $(".bar").getBoundingClientRect().bottom) + 14}px`;   // just under the step bar, wherever it is
  fx.hidden = false;
  const tool = fx.querySelector(".fx-stamper"), imp = fx.querySelector(".fx-imprint"), cap = fx.querySelector(".fx-cap");
  if (reduce) { imp.style.opacity = 1; tool.style.display = "none"; }
  else {
    // drop in, hover, slam
    await anim(tool, [{ transform: "translate(60px,-300px) rotate(16deg)", opacity: 0 },
      { transform: "translate(0,-70px) rotate(-3deg)", opacity: 1, offset: .7 }, { transform: "translate(0,-80px) rotate(0deg)", opacity: 1 }],
      { duration: 480, easing: "cubic-bezier(.2,.8,.3,1)" });
    if (run !== stampRun) return;
    await anim(tool, [{ transform: "translate(0,-80px)" }, { transform: "translate(0,4px) scale(1.02,.93)" }], { duration: 120, easing: "cubic-bezier(.7,0,1,1)" });
    if (run !== stampRun) return;
    // impact: ink appears, everything jolts
    anim(imp, [{ opacity: 0, transform: "scale(1.2)", filter: "blur(2px)" }, { opacity: 1, transform: "scale(1)", filter: "blur(0)" }], { duration: 160, easing: "ease-out" });
    fx.animate([{ transform: "none" }, { transform: "translate(-4px,3px)" }, { transform: "translate(3px,-2px)" }, { transform: "none" }], { duration: 200 });
    await wait(220);
    if (run !== stampRun) return;
    await anim(tool, [{ transform: "translate(0,4px) scale(1.02,.93)", opacity: 1 }, { transform: "translate(40px,-320px) rotate(14deg)", opacity: 0 }],
      { duration: 520, easing: "cubic-bezier(.4,0,.6,1)" });
  }
  if (run !== stampRun) return;
  anim(cap, [{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 250 });
  await wait(1500);
  if (run !== stampRun) return;
  // fly into the Passport button
  const pb = $("#pass-btn").getBoundingClientRect(), ib = imp.getBoundingClientRect();
  const dx = pb.left + pb.width / 2 - (ib.left + ib.width / 2), dy = pb.top + pb.height / 2 - (ib.top + ib.height / 2);
  anim(cap, [{ opacity: 1 }, { opacity: 0 }], { duration: 250 });
  await anim(imp, [{ transform: "scale(1)", opacity: 1 }, { transform: `translate(${dx}px,${dy}px) scale(.12)`, opacity: .3 }],
    { duration: reduce ? 1 : 650, easing: "cubic-bezier(.55,0,.75,.2)" });
  if (run !== stampRun) return;
  $("#pass-btn").classList.remove("bump"); void $("#pass-btn").offsetWidth; $("#pass-btn").classList.add("bump");
  fx.hidden = true; fx.innerHTML = "";
}

let toastTimer = null;
function toast(html) {
  const t = $("#toast");
  t.innerHTML = html; t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 3200);
}

function hash(s) { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) | 0; return Math.abs(h); }

// One stamp: shape and tilt come from the stamp's id, so the same trip always gets the same stamp.
function stampSVG(x, i) {
  const c = THEME_COLORS[x.theme] || "#1f2d4a", h = hash(x.id), shape = h % 3, rot = (h % 17) - 8;
  const city = esc((x.city_name || "").toUpperCase()), season = esc(x.season || ""), theme = esc(x.theme_label || "");
  const frame = shape === 0
    ? `<circle cx="60" cy="60" r="54" fill="none" stroke="${c}" stroke-width="3"/><circle cx="60" cy="60" r="46" fill="none" stroke="${c}" stroke-width="1.2" stroke-dasharray="2 3"/>`
    : shape === 1
    ? `<rect x="8" y="18" width="104" height="84" rx="10" fill="none" stroke="${c}" stroke-width="3"/><rect x="14" y="24" width="92" height="72" rx="6" fill="none" stroke="${c}" stroke-width="1"/>`
    : `<path d="M60 6 L112 60 L60 114 L8 60 Z" fill="none" stroke="${c}" stroke-width="3"/><path d="M60 16 L102 60 L60 104 L18 60 Z" fill="none" stroke="${c}" stroke-width="1"/>`;
  const size = (shape === 2 ? 0.75 : 1) * (city.length > 9 ? 10 : city.length > 6 ? 12 : 13);
  return `<svg class="stamp" viewBox="0 0 120 120" style="--r:${rot}deg; --i:${i}" role="img" aria-label="Stamp: ${city}, ${season}, ${theme}">
    ${frame}
    <text x="60" y="${shape === 1 ? 50 : 52}" text-anchor="middle" font-size="${size}" font-weight="600" letter-spacing="1.5" fill="${c}">${city}</text>
    <text x="60" y="${shape === 1 ? 66 : 68}" text-anchor="middle" font-size="11" fill="${c}">${season}</text>
    <text x="60" y="${shape === 1 ? 82 : 82}" text-anchor="middle" font-size="9" font-style="italic" fill="${c}">${theme}</text>
  </svg>`;
}

// ---------- passport book ----------
// The book is a stack of leaves on the right half. Each leaf has a front (a right-hand page) and a back
// (the left-hand page of the next spread); turning a page rotates its leaf 180° around the spine.
//   leaf 0: front = cover, back = page 0 (holder's page)
//   leaf k: front = page 2k-1, back = page 2k
//   the last page sits under all the leaves, on the right.
// pp.f = how many leaves are turned: 0 = closed on the cover, 1 = pages 1–2 open, and so on.
const pp = { f: 0, leaves: 0, narrow: null };
const ppNarrow = () => matchMedia("(max-width: 700px)").matches;

function ppPages() {
  const st = state.stamps.slice().reverse(), per = ppNarrow() ? 2 : 4;
  const pages = [{ kind: "id" }];
  if (!st.length) pages.push({ kind: "empty" });
  for (let i = 0; i < st.length; i += per) pages.push({ kind: "stamps", items: st.slice(i, i + per), start: i });
  if (pages.length % 2) pages.push({ kind: "blank" });
  return pages;
}

function ppPageHTML(p, n) {
  const no = `<span class="pg-no">${n}</span>`;
  if (p.kind === "id") {
    const st = state.stamps, cities = new Set(st.map((x) => x.city_name)), themes = new Set(st.map((x) => x.theme));
    const stats = st.length
      ? `<b>${st.length}</b> stamp${st.length > 1 ? "s" : ""} · <b>${cities.size}</b> cit${cities.size > 1 ? "ies" : "y"} · <b>${themes.size}</b> of 6 themes`
      : "No stamps yet";
    return `<div class="pg pg-id">
      <p class="pg-k">Stamped · Holder's page</p>
      <h2 class="pg-title">Passport</h2>
      <p class="pg-stats">${stats}</p>
      <p class="pg-hint">Every collection you open gets a stamp. Tap one to go back to it.</p>
      <h3 class="pp-h">Themes collected</h3>
      <ul class="pp-themes">${state.meta.themes.map((t) => `<li class="${themes.has(t.key) ? "got" : ""}" style="--c:${THEME_COLORS[t.key]}">${esc(t.label)}</li>`).join("")}</ul>
      <div class="pg-actions"><button type="button" class="btn" data-act="fly">Fly somewhere new</button>
        ${st.length ? `<button type="button" class="link" data-act="clear">Clear my passport</button>` : ""}</div>${no}</div>`;
  }
  if (p.kind === "empty") return `<div class="pg pg-empty"><p class="pg-k">Visas</p>
      <p>Your passport is empty. Pick a city on the map, open a collection, and your first stamp lands here.</p>
      <button type="button" class="btn primary" data-act="fly">Open the map</button>${no}</div>`;
  if (p.kind === "stamps") return `<div class="pg"><p class="pg-k">Visas</p>
      <div class="pg-grid">${p.items.map((x, i) => `
        <button type="button" class="pp-stamp" data-id="${esc(x.id)}" aria-label="Open ${esc(x.theme_label)} in ${esc(x.city_name)}, ${esc(x.season)}">
          ${stampSVG(x, p.start + i)}<span class="pp-date">${esc(x.date)}</span></button>`).join("")}</div>${no}</div>`;
  return `<div class="pg pg-blank"><span class="pg-mark" aria-hidden="true">Visas</span>${no}</div>`;
}

function ppCoverHTML() {
  return `<button type="button" class="pp-cover-btn" data-act="open" aria-label="Open passport">
    <span class="cv-k">The Runway Passport</span>
    <svg class="cv-crest" viewBox="0 0 100 100" aria-hidden="true">
      <circle cx="50" cy="50" r="40"/><ellipse cx="50" cy="50" rx="16" ry="40"/><ellipse cx="50" cy="50" rx="30" ry="40"/>
      <line x1="10" y1="50" x2="90" y2="50"/><path d="M16 30 H84 M16 70 H84"/></svg>
    <span class="cv-title">Stamped</span>
    <span class="cv-count">${state.stamps.length} stamp${state.stamps.length === 1 ? "" : "s"}</span>
    <span class="cv-open">Tap to open</span></button>`;
}

function renderPassport(keepOpen = false) {
  const pages = ppPages(), N = pages.length, L = N / 2;
  pp.leaves = L; pp.narrow = ppNarrow();
  const leaves = [];
  for (let i = 0; i < L; i++) leaves.push(`<div class="leaf" data-i="${i}">
      <div class="face front${i === 0 ? " cover" : ""}">${i === 0 ? ppCoverHTML() : ppPageHTML(pages[2 * i - 1], 2 * i)}</div>
      <div class="face back">${ppPageHTML(pages[2 * i], 2 * i + 1)}</div></div>`);
  $("#pp-book").innerHTML = `<div class="face base">${ppPageHTML(pages[N - 1], N)}</div>${leaves.join("")}`;
  ppTurn(keepOpen ? Math.min(Math.max(pp.f, 1), L) : 0, true);
}

function ppTurn(f, instant = false) {
  const book = $("#pp-book"), L = pp.leaves;
  f = Math.max(0, Math.min(L, f));
  pp.f = f;
  if (instant) book.classList.add("instant");
  const leaves = [...book.querySelectorAll(".leaf")];
  leaves.forEach((el, i) => {
    el.classList.toggle("turned", i < f);
    el.style.zIndex = i < f ? i + 1 : 100 - i;   // turned leaves stack up on the left, the rest on the right
  });
  book.classList.toggle("closed", f === 0);
  // Only the two pages you can see are clickable or reachable with Tab.
  const left = f >= 1 ? leaves[f - 1].querySelector(".back") : null;
  const right = f < L ? leaves[f].querySelector(".front") : book.querySelector(".base");
  book.querySelectorAll(".face").forEach((el) => {
    const shown = el === left || el === right;
    el.inert = !shown;
    el.classList.toggle("is-left", el === left);
    el.classList.toggle("is-right", el === right && f > 0);
  });
  if (instant) { void book.offsetWidth; book.classList.remove("instant"); }
  $("#pp-prev").disabled = f === 0;
  $("#pp-next").disabled = f === L;
  $("#pp-next").innerHTML = f === 0 ? `Open <span aria-hidden="true">›</span>` : `Next <span aria-hidden="true">›</span>`;
  $("#pp-where").textContent = f === 0 ? "Cover" : `Pages ${2 * f - 1}–${2 * f} of ${2 * L}`;
}

$("#pp-prev").addEventListener("click", () => ppTurn(pp.f - 1));
$("#pp-next").addEventListener("click", () => ppTurn(pp.f + 1));
$("#pp-book").addEventListener("click", (e) => {
  if (pp.swiped) return;
  const act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "open") return ppTurn(1);
  if (act === "fly") return go(1);
  if (act === "clear") { state.stamps = []; saveStamps(); updatePassCount(); return renderPassport(true); }
  const stamp = e.target.closest(".pp-stamp");
  if (stamp) {
    const x = state.stamps.find((s) => s.id === stamp.dataset.id);
    state.seasonKey = x.season_key; state.year = +x.season_key.split("-").pop(); state.city = x.city;
    state.season = null; state.looks = null; state.wrapped = null; state.theme = null;
    return chooseTheme(x.theme);
  }
  // Clicking the open pages themselves flips: right page forward, left page back.
  if (e.target.closest("button, a, input, li")) return;
  const face = e.target.closest(".face");
  if (face?.classList.contains("is-right")) ppTurn(pp.f + 1);
  else if (face?.classList.contains("is-left")) ppTurn(pp.f - 1);
});
// Swipe left/right on the book to turn pages.
let ppSwipe = null;
$("#pp-book").addEventListener("pointerdown", (e) => { ppSwipe = { x: e.clientX, y: e.clientY }; });
$("#pp-book").addEventListener("pointerup", (e) => {
  if (!ppSwipe) return;
  const dx = e.clientX - ppSwipe.x, dy = e.clientY - ppSwipe.y;
  ppSwipe = null;
  if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) {
    ppTurn(pp.f + (dx < 0 ? 1 : -1));
    pp.swiped = true;            // the browser still sends a click after a swipe: ignore that one
    setTimeout(() => { pp.swiped = false; }, 0);
  }
});
document.addEventListener("keydown", (e) => {
  if (state.screen !== 5 || e.target.closest("input, textarea")) return;
  if (e.key === "ArrowRight") { e.preventDefault(); ppTurn(pp.f + 1); }
  if (e.key === "ArrowLeft") { e.preventDefault(); ppTurn(pp.f - 1); }
});
// Phones show 2 stamps a page instead of 4, so rebuild the pages if the screen crosses that width.
window.addEventListener("resize", () => { if (state.screen === 5 && pp.narrow !== ppNarrow()) renderPassport(pp.f > 0); });

init();
