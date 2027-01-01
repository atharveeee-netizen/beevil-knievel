"use strict";
// Dashboard of the Beevil Knievel gateway. No framework and no build step.
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
const degrees = (v) => (v == null ? "no sensor" : v.toFixed(1) + " °C");
const percent = (v) => (v == null ? "no sensor" : Math.round(v) + " %");

let clockOffset = 0;  // gateway time minus browser time, in seconds
const now = () => Date.now() / 1000 + clockOffset;

const clock = (d) => d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
function when(epoch) {
  const d = new Date(epoch * 1000), today = new Date(now() * 1000).toDateString() === d.toDateString();
  return (today ? "" : d.toLocaleDateString([], { day: "numeric", month: "short" }) + " ") + clock(d);
}
function ago(epoch) {
  if (!epoch) return "never";
  const s = Math.max(0, now() - epoch);
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  return when(epoch);
}

async function api(path, options) {
  const r = await fetch("/api/v1/" + path, options);
  if (r.status === 401 && path !== "login") { start(); throw new Error("Logged out"); }
  const body = await r.json();
  if (!r.ok) throw new Error(body.detail || "The gateway answered " + r.status);
  return body;
}

// ------------------------------------------------------------------ list
const WORDS = { OK: "No alert", SILENT: "No signal", NO_TEMPERATURE: "No temperature sensor" };
const ORDER = ["CRITICAL", "WARNING", "SILENT", "NO_TEMPERATURE", "OK"];

function stateCell(h) {
  const td = el("td");
  for (const a of h.alerts) td.append(el("div", a.text, a.severity.toLowerCase()));
  if (h.silent) td.append(el("div", WORDS.SILENT, "warning"));
  if (!td.childNodes.length) td.append(el("div", WORDS[h.status]));
  if (h.demo && $("demo").hidden) td.append(el("div", "Demonstration node", "muted"));
  return td;
}

function showList(hives) {
  hives.sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || a.hive_id - b.hive_id);
  $("empty").hidden = hives.length > 0;
  $("hives").hidden = !hives.length;
  $("hives").tBodies[0].replaceChildren(...hives.map((h) => {
    const tr = el("tr", null, h.silent ? "old" : ""), name = el("td"), link = el("a", h.name);
    link.href = "#" + h.hive_id;
    name.append(link);
    tr.append(name, stateCell(h), el("td", degrees(h.nest_temp), "num"), el("td", percent(h.humidity), "num"), el("td", ago(h.last_seen_epoch)));
    return tr;
  }));
}

// ------------------------------------------------------------------ one hive
function showHive(data, link, temperature) {
  const h = data.hive;
  $("name").textContent = h.name;
  $("node-demo").hidden = !(h.demo && $("demo").hidden);
  const open = h.alerts.map((a) => el("li", a.text + ", since " + when(a.since), a.severity.toLowerCase()));
  if (h.silent) open.push(el("li", "No signal since " + (h.last_seen_epoch ? when(h.last_seen_epoch) : "it was added"), "warning"));
  $("alerts").replaceChildren(...(open.length ? open : [el("li", WORDS[h.status])]));

  const facts = [["Nest temperature", degrees(h.nest_temp) + (h.nest_sensor ? " (" + h.nest_sensor + ")" : "")],
                 ["Humidity", percent(h.humidity)], ["Last reading", ago(h.last_seen_epoch)]];
  if (h.rssi_dbm != null) facts.push(["Radio signal", h.rssi_dbm + " dBm"]);
  if (link && link.frames_missed_est + link.frames_accepted > 1) facts.push(["Readings received", Math.round(link.delivery_ratio_est * 100) + " %"]);
  $("now").replaceChildren(...facts.flatMap(([k, v]) => [el("dt", k), el("dd", v)]));

  drawChart(temperature);
  $("readings").tBodies[0].replaceChildren(...data.recent_telemetry.slice(0, 10).map((r) => {
    const probes = [1, 2, 3, 4, 5].map((i) => r["frame_t" + i]).filter((t) => t != null).map((t) => t.toFixed(1));
    const tr = el("tr");
    const t = new Date(r.epoch_sec * 1000);
    tr.append(el("td", t.toLocaleTimeString()), el("td", degrees(r.nest_temp), "num"), el("td", percent(r.humidity), "num"), el("td", probes.length ? probes.join(", ") + " °C" : "no sensor"));
    return tr;
  }));
  const past = data.recent_alerts.filter((a) => a.resolved);
  $("history").replaceChildren(...(past.length ? past.map((a) => el("li", a.message + ", " + when(a.epoch_sec) + (a.resolved_epoch ? " to " + when(a.resolved_epoch) : ""))) : [el("li", "None")]));
}

// ------------------------------------------------------------------ chart
const SVG = "http://www.w3.org/2000/svg";
const svg = (tag, attrs, text) => { const e = document.createElementNS(SVG, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; };

function drawChart(t) {
  const box = $("chart");
  $("readout").textContent = "";
  if (!t.points.length) { box.replaceChildren(el("p", "No temperature in this period.")); return; }
  const W = Math.max(320, box.clientWidth || 800), H = 240, L = 44, R = 12, T = 10, B = 26;
  const values = t.points.map((p) => p[1]);
  let lo = Math.floor(Math.min(...values) - 0.5), hi = Math.ceil(Math.max(...values) + 0.5);
  const step = [1, 2, 5, 10, 20].find((s) => (hi - lo) / s <= 5) || 50;
  lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
  const x = (s) => L + (s - t.start) / (t.end - t.start) * (W - L - R), y = (v) => T + (hi - v) / (hi - lo) * (H - T - B);

  const last = t.points[t.points.length - 1];
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0,
    "aria-label": `Nest temperature, ${Math.min(...values).toFixed(1)} to ${Math.max(...values).toFixed(1)} °C, now ${last[1].toFixed(1)} °C. Use the arrow keys to read values.` });
  for (let v = lo; v <= hi; v += step) root.append(svg("line", { class: "grid", x1: L, x2: W - R, y1: y(v), y2: y(v) }), svg("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" }, v + "°"));
  const ticks = W < 520 ? 2 : 4;
  for (let i = 0; i <= ticks; i++) {
    const s = t.start + (t.end - t.start) * i / ticks;
    root.append(svg("text", { x: x(s), y: H - 6, "text-anchor": i === 0 ? "start" : i === ticks ? "end" : "middle" }, t.end - t.start > 2 * 86400 ? new Date(s * 1000).toLocaleDateString([], { day: "numeric", month: "short" }) : clock(new Date(s * 1000))));
  }
  // Break the line where readings are missing, so a gap is not drawn as if it had been measured.
  const gaps = t.points.slice(1).map((p, i) => p[0] - t.points[i][0]).sort((a, b) => a - b);
  const limit = 4 * (gaps[Math.floor(gaps.length / 2)] || 1);
  const path = t.points.map((p, i) => (i && p[0] - t.points[i - 1][0] <= limit ? "L" : "M") + x(p[0]).toFixed(1) + " " + y(p[1]).toFixed(1)).join("");
  root.append(svg("path", { class: "data", d: path }));
  const cross = svg("line", { class: "cross", y1: T, y2: H - B, visibility: "hidden" });
  const dot = svg("circle", { class: "dot", r: 5, cx: x(last[0]), cy: y(last[1]) });
  root.append(cross, dot);

  let at = t.points.length - 1;
  const show = (i) => {
    at = Math.max(0, Math.min(t.points.length - 1, i));
    const p = t.points[at];
    for (const k of ["x1", "x2"]) cross.setAttribute(k, x(p[0]));
    cross.setAttribute("visibility", "visible");
    dot.setAttribute("cx", x(p[0])); dot.setAttribute("cy", y(p[1]));
    $("readout").textContent = p[1].toFixed(1) + " °C at " + when(p[0]);
  };
  const clear = () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("cx", x(last[0])); dot.setAttribute("cy", y(last[1])); $("readout").textContent = ""; at = t.points.length - 1; };
  root.addEventListener("pointermove", (e) => {
    const r = root.getBoundingClientRect(), s = t.start + ((e.clientX - r.left) / r.width * W - L) / (W - L - R) * (t.end - t.start);
    let best = 0;
    t.points.forEach((p, i) => { if (Math.abs(p[0] - s) < Math.abs(t.points[best][0] - s)) best = i; });
    show(best);
  });
  root.addEventListener("pointerleave", clear);
  root.addEventListener("blur", clear);
  root.addEventListener("keydown", (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); show(at + d); } });
  const focused = box.contains(document.activeElement);
  box.replaceChildren(root);
  if (focused) root.focus();
}

// ------------------------------------------------------------------ flow
let socket = null, timer = null, busy = false, again = false;
const reading = () => $("chart").matches(":hover") || $("chart").contains(document.activeElement);

const show = (view) => { for (const v of ["list", "hive"]) $(v).hidden = v !== view; };

async function refresh() {
  if (busy) { again = true; return; }
  busy = true;
  try {
    const id = Number(location.hash.slice(1));
    if (id) {
      const [data, link, temperature] = await Promise.all([api("hives/" + id), api("hives/" + id + "/link").catch(() => null), api("hives/" + id + "/temperature?hours=" + $("hours").value)]);
      show("hive");  // first, because the chart takes its width from the page
      showHive(data, link, temperature);
    } else {
      showList((await api("hives")).hives);
      show("list");
    }
    connection();
  } catch (e) {
    if (e.message !== "Logged out") $("connection").textContent = e.message === "Failed to fetch" ? "Gateway not reachable" : e.message;
  }
  busy = false;
  if (again) { again = false; refresh(); }
}

function connection() { $("connection").textContent = socket && socket.readyState === WebSocket.OPEN ? "Live" : "Updates every 30 seconds"; }

let soon = null;
function connect() {
  if (socket) { socket.onclose = null; socket.close(); }
  socket = new WebSocket(location.origin.replace(/^http/, "ws") + "/api/v1/ws/live");
  socket.onopen = connection;
  socket.onmessage = () => { if (!soon) soon = setTimeout(() => { soon = null; if (!reading()) refresh(); }, 500); };
  socket.onclose = () => { connection(); setTimeout(() => { if (!$("login").hidden) return; connect(); }, 5000); };
}

async function start() {
  let s;
  try { s = await (await fetch("/api/v1/status")).json(); }
  catch { $("connection").textContent = "Gateway not reachable"; setTimeout(start, 5000); return; }
  clockOffset = s.time - Date.now() / 1000;
  $("demo").hidden = s.mode !== "DEMO";
  $("logout").hidden = !s.logged_in;
  $("login").hidden = s.may_view;
  clearInterval(timer);
  if (!s.may_view) {
    $("list").hidden = $("hive").hidden = true;
    $("connection").textContent = "";
    if (socket) { socket.onclose = null; socket.close(); socket = null; }
    if (!s.password_set) $("login-error").textContent = "No password has been set on the gateway (BEEVIL_VIEW_PASSWORD).";
    $("password").focus();
    return;
  }
  connect();
  timer = setInterval(() => { if (!reading()) refresh(); }, 30000);
  refresh();
}

$("login").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-error").textContent = "";
  try {
    await api("login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: $("password").value }) });
    $("password").value = "";
    start();
  } catch (err) { $("login-error").textContent = err.message; }
});
$("logout").addEventListener("click", async () => { await api("logout", { method: "POST" }); start(); });
$("hours").addEventListener("change", refresh);
addEventListener("hashchange", () => { refresh(); scrollTo(0, 0); });
start();
