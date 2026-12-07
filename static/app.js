/* SWMM Live GUI — EPA SWMM 5.2 화면 구성을 따라가는 웹 클라이언트 */
"use strict";

// ============================================================ 공통
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const api = {
  async get(p) { const r = await fetch("/api/" + p, { cache: "no-store" }); const j = await r.json(); if (!r.ok) throw new Error(j.error || r.status); return j; },
  async post(p, body) {
    const r = await fetch("/api/" + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const j = await r.json(); if (!r.ok) throw new Error(j.error || r.status); return j;
  },
};
const store = {
  get(k, d) { try { const v = localStorage.getItem("swmmlive:" + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("swmmlive:" + k, JSON.stringify(v)); } catch (e) {} },
};
function toast(msg, err = false, ms = 2200) {
  const t = $("#toast"); t.textContent = msg; t.className = err ? "err" : ""; t.style.display = "block";
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.style.display = "none"), ms);
}
const fmt = (v, d = 3) => (v == null || isNaN(v) ? "N/A" : Math.abs(v) >= 1000 ? (+v).toFixed(0) : (+v).toPrecision(Math.max(1, d)).replace(/\.?0+$/, "") || "0");
const nice = v => { if (!v) return 0; const p = Math.pow(10, Math.floor(Math.log10(Math.abs(v))) - 1); return Math.round(v / p) * p; };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ============================================================ 상태
const S = {
  version: -1, model: null, state: null, meta: null, varCache: {},
  sel: store.get("sel", null), mode: "select", draft: null,
  theme: store.get("theme", { sub: "none", node: "none", link: "none" }),
  view: store.get("view", { subLabels: true, nodeLabels: true, linkLabels: true, legends: true, arrows: false }),
  breaks: store.get("breaks", {}), tIdx: store.get("tIdx", 0), treeKey: store.get("treeKey", "obj:junction"),
  treeOpen: store.get("treeOpen", { Hydrology: true, Hydraulics: true }),
};
const COLORS = ["#0000ff", "#00ffff", "#00ff00", "#ffff00", "#ff0000"];  // SWMM 기본 범례 색
const NOCOLOR = "#808080";

// ============================================================ 단위·테마 정의
function units() {
  const si = S.model && S.model.si, fu = S.model ? S.model.flowUnits : "";
  return { len: si ? "m" : "ft", area: si ? "ha" : "ac", flow: fu, vel: si ? "m/s" : "ft/s", vol: si ? "m³" : "ft³", rain: si ? "mm/hr" : "in/hr", depth: si ? "mm" : "in" };
}
function unitOf(kind, v) {
  const u = units();
  return ({ area: u.area, width: u.len, slope: "%", imperv: "%", invert: u.len, maxDepth: u.len, initDepth: u.len, roughness: "", length: u.len,
    "r:rainfall": u.rain, "r:snow_depth": u.depth.replace("mm", "mm").replace("in", "in"), "r:evaporation": u.rain.replace("/hr", "/day"), "r:infiltration": u.rain,
    "r:runoff": u.flow, "r:groundwater_outflow": u.flow, "r:groundwater_elevation": u.len, "r:soil_moisture": "",
    "r:depth": u.len, "r:head": u.len, "r:volume": u.vol, "r:lateral_inflow": u.flow, "r:total_inflow": u.flow, "r:flooding": u.flow,
    "r:flow": u.flow, "r:velocity": u.vel, "r:capacity": "" })[v] || "";
}
const THEMES = {
  sub: [["none", "None"], ["area", "Area"], ["width", "Width"], ["slope", "% Slope"], ["imperv", "% Imperv"],
    ["r:rainfall", "Rainfall"], ["r:snow_depth", "Snow Depth"], ["r:evaporation", "Evaporation"], ["r:infiltration", "Infiltration"],
    ["r:runoff", "Runoff"], ["r:groundwater_outflow", "GW Flow"], ["r:groundwater_elevation", "GW Elev."], ["r:soil_moisture", "Soil Moisture"]],
  node: [["none", "None"], ["invert", "Invert"], ["maxDepth", "Max. Depth"], ["initDepth", "Initial Depth"],
    ["r:depth", "Depth"], ["r:head", "Head"], ["r:volume", "Volume"], ["r:lateral_inflow", "Lateral Inflow"], ["r:total_inflow", "Total Inflow"], ["r:flooding", "Flooding"]],
  link: [["none", "None"], ["maxDepth", "Max. Depth"], ["roughness", "Roughness"], ["slope", "Slope"],
    ["r:flow", "Flow"], ["r:depth", "Depth"], ["r:velocity", "Velocity"], ["r:volume", "Volume"], ["r:capacity", "Capacity"]],
};
const KINDNAME = { sub: "subcatchment", node: "node", link: "link" };
const themeLabel = (k, v) => (THEMES[k].find(t => t[0] === v) || ["", v])[1];
const hasResults = () => !!(S.meta && S.meta.elapsed && S.meta.elapsed.length);

async function ensureVar(kind, theme) {
  // 결과 변수는 한 번만 받아 캐시 (갱신 중 캐시가 비워져도 지역 참조로 안전)
  if (!theme.startsWith("r:") || !hasResults()) return;
  const key = kind + "|" + theme;
  let c = S.varCache[key];
  if (!c) c = S.varCache[key] = { p: api.get(`results/var?kind=${KINDNAME[kind]}&var=${theme.slice(2)}`).catch(() => ({})) };
  if (!c.data) c.data = await c.p;
}
function themeValues(kind) {
  // 현재 시점의 요소별 값 {id: value}
  const th = S.theme[kind], out = {};
  const items = kind === "sub" ? S.model.subs : kind === "node" ? S.model.nodes : S.model.links;
  if (th === "none") return out;
  if (th.startsWith("r:")) {
    const data = S.varCache[kind + "|" + th] && S.varCache[kind + "|" + th].data;
    if (!data) return out;
    for (const it of items) { const a = data[it.id]; out[it.id] = a ? a[Math.min(S.tIdx, a.length - 1)] : null; }
    return out;
  }
  for (const it of items) out[it.id] = it[th];
  return out;
}
function autoBreaks(kind) {
  const th = S.theme[kind];
  if (th === "r:capacity") return [0.25, 0.5, 0.75, 1.0];
  let vals = [];
  if (th.startsWith("r:")) {
    const data = S.varCache[kind + "|" + th] && S.varCache[kind + "|" + th].data;
    if (data) for (const a of Object.values(data)) { let m = 0; for (const v of a) if (v != null && Math.abs(v) > m) m = Math.abs(v); vals.push(m); }
    const mx = Math.max(0, ...vals);
    if (!mx) return [0.25, 0.5, 0.75, 1];
    return [0.2, 0.4, 0.6, 0.8].map(f => nice(mx * f));
  }
  vals = Object.values(themeValues(kind)).filter(v => v != null).sort((a, b) => a - b);
  if (!vals.length) return [1, 2, 3, 4];
  const q = f => vals[Math.min(vals.length - 1, Math.floor(f * vals.length))];
  let b = [0.2, 0.4, 0.6, 0.8].map(f => nice(q(f)));
  for (let i = 1; i < 4; i++) if (b[i] <= b[i - 1]) b[i] = nice(b[i - 1] + Math.abs(b[i - 1] || 1) * 0.25);
  return b;
}
function breaksFor(kind) { return S.breaks[kind + "|" + S.theme[kind]] || autoBreaks(kind); }
function colorFor(kind, v, br) {
  if (S.theme[kind] === "none" || v == null) return null;
  const a = Math.abs(v); let i = 0;
  for (const b of br) if (a >= b) i++;
  return COLORS[i];
}

// ============================================================ 지도
const mapDiv = $("#map");
let MAP_READY = false;

function linkMid(l) {
  const n = l.x.length; if (n < 2) return null;
  let total = 0; const seg = [];
  for (let i = 0; i < n - 1; i++) { const d = Math.hypot(l.x[i + 1] - l.x[i], l.y[i + 1] - l.y[i]); seg.push(d); total += d; }
  let acc = 0;
  for (let i = 0; i < n - 1; i++) {
    if (acc + seg[i] >= total / 2) { const f = seg[i] ? (total / 2 - acc) / seg[i] : 0; return { x: l.x[i] + f * (l.x[i + 1] - l.x[i]), y: l.y[i] + f * (l.y[i + 1] - l.y[i]), dx: l.x[i + 1] - l.x[i], dy: l.y[i + 1] - l.y[i] }; }
    acc += seg[i];
  }
  return { x: l.x[0], y: l.y[0], dx: 1, dy: 0 };
}

function drawMap() {
  const M = S.model; if (!M) return;
  const T = [];
  const nodeById = Object.fromEntries(M.nodes.map(n => [n.id, n]));

  // --- 유역
  const sv = themeValues("sub"), sbr = breaksFor("sub");
  const sgroups = {};
  for (const s of M.subs) {
    if (!s.x.length) continue;
    const c = colorFor("sub", sv[s.id], sbr) || "none";
    (sgroups[c] = sgroups[c] || { x: [], y: [] });
    sgroups[c].x.push(...s.x, s.x[0], null); sgroups[c].y.push(...s.y, s.y[0], null);
  }
  for (const [c, g] of Object.entries(sgroups)) {
    T.push({ x: g.x, y: g.y, mode: "lines", fill: "toself", fillcolor: c === "none" ? "rgba(255,255,255,0)" : c + "88",
      line: { color: c === "none" ? "#404040" : "#404040", width: 1 }, hoverinfo: "skip", showlegend: false });
  }
  // 유역 → 유출구 점선, 중심점
  const ox = [], oy = [];
  for (const s of M.subs) { const n = nodeById[s.outlet]; if (s.cx != null && n && n.x != null) { ox.push(s.cx, n.x, null); oy.push(s.cy, n.y, null); } }
  T.push({ x: ox, y: oy, mode: "lines", line: { color: "#404040", width: 1, dash: "dash" }, hoverinfo: "skip", showlegend: false });
  const subsC = M.subs.filter(s => s.cx != null);
  T.push({ x: subsC.map(s => s.cx), y: subsC.map(s => s.cy), mode: S.view.subLabels ? "markers+text" : "markers",
    text: subsC.map(s => s.id), textposition: "top center", textfont: { size: 11, color: "#000" },
    marker: { symbol: "square", size: 5, color: "#000" },
    hovertext: subsC.map(s => `Subcatchment ${s.id}` + (S.theme.sub !== "none" ? `<br>${themeLabel("sub", S.theme.sub)}: ${fmt(sv[s.id])} ${unitOf("sub", S.theme.sub)}` : "")),
    hoverinfo: "text", showlegend: false });

  // --- 링크
  const lv = themeValues("link"), lbr = breaksFor("link");
  const lgroups = {};
  for (const l of M.links) {
    if (l.x.length < 2) continue;
    const c = colorFor("link", lv[l.id], lbr) || NOCOLOR;
    (lgroups[c] = lgroups[c] || { x: [], y: [] });
    lgroups[c].x.push(...l.x, null); lgroups[c].y.push(...l.y, null);
  }
  for (const [c, g] of Object.entries(lgroups))
    T.push({ x: g.x, y: g.y, mode: "lines", line: { color: c, width: 3 }, hoverinfo: "skip", showlegend: false });
  // 비관로 링크 기호 (펌프, 오리피스, 위어, 출구)
  const mids = M.links.map(l => ({ l, m: linkMid(l) })).filter(o => o.m);
  const special = mids.filter(o => o.l.type !== "conduit");
  if (special.length) T.push({ x: special.map(o => o.m.x), y: special.map(o => o.m.y), mode: "markers",
    marker: { symbol: special.map(o => ({ pump: "circle-x", orifice: "square-dot", weir: "square", outlet: "triangle-right" })[o.l.type]), size: 11, color: "#fff", line: { color: "#000", width: 1.2 } },
    hoverinfo: "skip", showlegend: false });
  // 링크 호버/라벨/화살표
  T.push({ x: mids.map(o => o.m.x), y: mids.map(o => o.m.y), mode: S.view.linkLabels ? "markers+text" : "markers",
    text: mids.map(o => o.l.id), textposition: "top center", textfont: { size: 10, color: "#333" },
    marker: S.view.arrows
      ? { symbol: "triangle-up", size: 9, color: mids.map(o => colorFor("link", lv[o.l.id], lbr) || NOCOLOR), line: { color: "#000", width: 0.5 },
          angle: mids.map(o => { let a = 90 - Math.atan2(o.m.dy, o.m.dx) * 180 / Math.PI; if (S.theme.link === "r:flow" && (lv[o.l.id] || 0) < 0) a += 180; return a; }) }
      : { size: 10, color: "rgba(0,0,0,0)" },
    hovertext: mids.map(o => `${cap(o.l.type)} ${o.l.id}` + (S.theme.link !== "none" ? `<br>${themeLabel("link", S.theme.link)}: ${fmt(lv[o.l.id])} ${unitOf("link", S.theme.link)}` : "")),
    hoverinfo: "text", showlegend: false });

  // --- 절점
  const nv = themeValues("node"), nbr = breaksFor("node");
  const ns = M.nodes.filter(n => n.x != null);
  T.push({ x: ns.map(n => n.x), y: ns.map(n => n.y), mode: S.view.nodeLabels ? "markers+text" : "markers",
    text: ns.map(n => n.id), textposition: "bottom right", textfont: { size: 10, color: "#000" },
    marker: { symbol: ns.map(n => ({ outfall: "triangle-down", storage: "square", divider: "diamond" })[n.type] || "circle"),
      size: ns.map(n => (n.type === "junction" ? 8 : 11)), color: ns.map(n => colorFor("node", nv[n.id], nbr) || (n.type === "junction" ? NOCOLOR : "#fff")),
      line: { color: "#000", width: 1 } },
    hovertext: ns.map(n => `${cap(n.type)} ${n.id}` + (S.theme.node !== "none" ? `<br>${themeLabel("node", S.theme.node)}: ${fmt(nv[n.id])} ${unitOf("node", S.theme.node)}` : "")),
    hoverinfo: "text", showlegend: false });

  // --- 우량계, 지도 라벨
  const gs = M.gages.filter(g => g.x != null);
  if (gs.length) T.push({ x: gs.map(g => g.x), y: gs.map(g => g.y), mode: "markers+text", text: gs.map(g => g.id), textposition: "middle right",
    marker: { symbol: "triangle-up", size: 13, color: "#3a7bd5", line: { color: "#000", width: 1 } }, hovertext: gs.map(g => `Rain Gage ${g.id}<br>Series: ${g.series || ""}`), hoverinfo: "text", showlegend: false });
  if (M.labels.length) T.push({ x: M.labels.map(l => l.x), y: M.labels.map(l => l.y), mode: "text", text: M.labels.map(l => l.text), textfont: { size: 12 }, hoverinfo: "skip", showlegend: false });

  // --- 선택 강조, 작성 중 객체
  T.push(selectionTrace());
  T.push(draftTrace());

  const fl = MAP_READY && mapDiv._fullLayout;
  const layout = { margin: { l: 4, r: 4, t: 4, b: 4 }, dragmode: "pan", hovermode: "closest", showlegend: false,
    xaxis: fl ? { visible: false, range: fl.xaxis.range.slice(), autorange: false } : { visible: false },
    yaxis: fl ? { visible: false, scaleanchor: "x", scaleratio: 1, range: fl.yaxis.range.slice(), autorange: false } : { visible: false, scaleanchor: "x", scaleratio: 1 },
    plot_bgcolor: "#fff", paper_bgcolor: "#fff", uirevision: "map", hoverlabel: { bgcolor: "#ffffe1", bordercolor: "#000", font: { color: "#000", size: 11 } } };
  Plotly.react(mapDiv, T, layout, { responsive: true, scrollZoom: true, displaylogo: false, doubleClick: false, displayModeBar: false });
  if (!MAP_READY) freezeView();
  MAP_READY = true;
  drawLegends();
}
function zoomFull() {
  // 작성 중 객체·선택 강조를 제외한 실제 객체 범위로 맞춘다
  const M = S.model; const xs = [], ys = [];
  for (const n of M.nodes) if (n.x != null) { xs.push(n.x); ys.push(n.y); }
  for (const s of M.subs) { xs.push(...s.x); ys.push(...s.y); }
  for (const g of M.gages) if (g.x != null) { xs.push(g.x); ys.push(g.y); }
  for (const l of M.links) { xs.push(...l.x); ys.push(...l.y); }
  if (!xs.length) return;
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const px = (x1 - x0) * 0.05 || 1, py = (y1 - y0) * 0.05 || 1;
  Plotly.relayout(mapDiv, { "xaxis.range": [x0 - px, x1 + px], "yaxis.range": [y0 - py, y1 + py], "xaxis.autorange": false, "yaxis.autorange": false });
}
function freezeView() {
  const fl = mapDiv._fullLayout; if (!fl) return;
  Plotly.relayout(mapDiv, { "xaxis.range": fl.xaxis.range.slice(), "yaxis.range": fl.yaxis.range.slice(), "xaxis.autorange": false, "yaxis.autorange": false });
}
const cap = s => s ? s.charAt(0).toUpperCase() + s.slice(1) : s;

function selectionTrace() {
  const e = { x: [], y: [], mode: "lines", hoverinfo: "skip", showlegend: false };
  const sel = S.sel, M = S.model; if (!sel || !M) return e;
  if (isNodeType(sel.type)) { const n = M.nodes.find(v => v.id === sel.id); if (n) return { ...e, x: [n.x], y: [n.y], mode: "markers", marker: { size: 20, color: "rgba(255,0,0,0)", line: { color: "#ff0000", width: 2.5 } } }; }
  if (isLinkType(sel.type)) { const l = M.links.find(v => v.id === sel.id); if (l) return { ...e, x: l.x, y: l.y, line: { color: "rgba(255,0,0,0.45)", width: 10 } }; }
  if (sel.type === "subcatchment") { const s = M.subs.find(v => v.id === sel.id); if (s && s.x.length) return { ...e, x: [...s.x, s.x[0]], y: [...s.y, s.y[0]], line: { color: "#ff0000", width: 2.5 } }; }
  if (sel.type === "raingage") { const g = M.gages.find(v => v.id === sel.id); if (g) return { ...e, x: [g.x], y: [g.y], mode: "markers", marker: { size: 22, color: "rgba(0,0,0,0)", line: { color: "#ff0000", width: 2.5 } } }; }
  return e;
}
function draftTrace() {
  const e = { x: [], y: [], mode: "lines+markers", hoverinfo: "skip", showlegend: false, line: { color: "#d00", dash: "dot", width: 1.5 }, marker: { size: 5, color: "#d00" } };
  const d = S.draft; if (!d) return e;
  const pts = [...d.points]; if (d.cursor) pts.push(d.cursor);
  if (d.kind === "sub" && pts.length > 2) pts.push(pts[0]);
  return { ...e, x: pts.map(p => p[0]), y: pts.map(p => p[1]) };
}
function refreshOverlay() {
  if (!MAP_READY) return;
  const n = mapDiv.data.length;
  const sel = selectionTrace(), dr = draftTrace();
  Plotly.restyle(mapDiv, { x: [sel.x, dr.x], y: [sel.y, dr.y], mode: [sel.mode, dr.mode], line: [sel.line || {}, dr.line], marker: [sel.marker || {}, dr.marker] }, [n - 2, n - 1]);
}

// ---------- 범례
function drawLegends() {
  const box = $("#legends"); box.innerHTML = "";
  if (!S.view.legends) return;
  for (const kind of ["sub", "node", "link"]) {
    const th = S.theme[kind]; if (th === "none") continue;
    const br = breaksFor(kind), u = unitOf(kind, th);
    const title = { sub: "Subcatchment", node: "Node", link: "Link" }[kind] + " " + themeLabel(kind, th);
    let h = `<div class="lt">${esc(title)}</div>`;
    for (let i = 0; i < 5; i++) h += `<div class="lr"><span class="lc" style="background:${COLORS[i]}"></span><span class="lv">${i < 4 ? fmt(br[i]) : ""}</span></div>`;
    if (u) h += `<div class="lu">${esc(u)}</div>`;
    const d = document.createElement("div"); d.className = "legend"; d.innerHTML = h; d.title = "Click to edit legend intervals";
    d.onclick = () => editLegend(kind);
    box.appendChild(d);
  }
}
function editLegend(kind) {
  const br = breaksFor(kind);
  const w = createWin({ id: "legend-" + kind, title: "Legend Editor - " + themeLabel(kind, S.theme[kind]), w: 280, h: 250 });
  w.body.innerHTML = `<div style="padding:10px">${COLORS.slice(0, 4).map((c, i) => `<div style="display:flex;align-items:center;gap:8px;margin:5px 0"><span class="lc" style="display:inline-block;width:22px;height:12px;border:1px solid #555;background:${c}"></span><input data-i="${i}" value="${br[i]}" style="width:110px"></div>`).join("")}
    <div class="toolrow" style="background:none;border:0;padding:8px 0 0"><button data-a="ok">OK</button><button data-a="auto">Auto</button><button data-a="cancel">Cancel</button></div></div>`;
  w.body.onclick = e => {
    const a = e.target.dataset.a; if (!a) return;
    if (a === "ok") { S.breaks[kind + "|" + S.theme[kind]] = $$("input", w.body).map(i => parseFloat(i.value) || 0).sort((x, y) => x - y); }
    if (a === "auto") delete S.breaks[kind + "|" + S.theme[kind]];
    store.set("breaks", S.breaks); w.close(); drawMap();
  };
}

// ---------- 지도 마우스 처리 (직접 히트 테스트)
function plotRect() { const dl = mapDiv.querySelector(".nsewdrag"); return dl ? dl.getBoundingClientRect() : mapDiv.getBoundingClientRect(); }
function toData(e) {
  const fl = mapDiv._fullLayout; if (!fl) return null; const r = plotRect();
  return [fl.xaxis.p2c(e.clientX - r.left), fl.yaxis.p2c(e.clientY - r.top)];
}
function toPix(x, y) { const fl = mapDiv._fullLayout; return [fl.xaxis.c2p(x), fl.yaxis.c2p(y)]; }
function hitTest(e, only) {
  const M = S.model; if (!M || !mapDiv._fullLayout) return null;
  const r = plotRect(), px = e.clientX - r.left, py = e.clientY - r.top;
  let best = null;
  const consider = (d, obj) => { if (!best || d < best.d) best = { d, ...obj }; };
  if (!only || only === "node") for (const n of M.nodes) { if (n.x == null) continue; const [a, b] = toPix(n.x, n.y); const d = Math.hypot(a - px, b - py); if (d < 9) consider(d - 3, { type: n.type, id: n.id }); }
  if (only) return best;
  for (const g of M.gages) { if (g.x == null) continue; const [a, b] = toPix(g.x, g.y); const d = Math.hypot(a - px, b - py); if (d < 10) consider(d - 2, { type: "raingage", id: g.id }); }
  for (const l of M.links) {
    for (let i = 0; i < l.x.length - 1; i++) {
      const [x1, y1] = toPix(l.x[i], l.y[i]), [x2, y2] = toPix(l.x[i + 1], l.y[i + 1]);
      const d = segDist(px, py, x1, y1, x2, y2); if (d < 6) consider(d, { type: l.type, id: l.id });
    }
  }
  if (best) return best;
  const [dx, dy] = toData(e);
  for (const s of M.subs) if (s.x.length && pointInPoly(dx, dy, s.x, s.y)) return { type: "subcatchment", id: s.id, d: 50 };
  return null;
}
function segDist(px, py, x1, y1, x2, y2) {
  const vx = x2 - x1, vy = y2 - y1, L = vx * vx + vy * vy; let t = L ? ((px - x1) * vx + (py - y1) * vy) / L : 0; t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (x1 + t * vx), py - (y1 + t * vy));
}
function pointInPoly(x, y, xs, ys) {
  let inside = false;
  for (let i = 0, j = xs.length - 1; i < xs.length; j = i++)
    if ((ys[i] > y) !== (ys[j] > y) && x < (xs[j] - xs[i]) * (y - ys[i]) / (ys[j] - ys[i]) + xs[i]) inside = !inside;
  return inside;
}
const isNodeType = t => ["junction", "outfall", "divider", "storage"].includes(t);
const isLinkType = t => ["conduit", "pump", "orifice", "weir", "outlet"].includes(t);

let downPos = null;
mapDiv.addEventListener("mousedown", e => { if (e.button === 0) downPos = [e.clientX, e.clientY]; }, true);
// Plotly는 드래그 중 화면 전체 덮개를 깔기 때문에 mouseup은 window에서 받는다
window.addEventListener("mouseup", e => {
  if (e.button !== 0 || !downPos) return;
  const moved = Math.hypot(e.clientX - downPos[0], e.clientY - downPos[1]); downPos = null;
  if (moved >= 4) return;
  const now = Date.now(), last = lastClick; lastClick = { t: now, x: e.clientX, y: e.clientY };
  if (last && now - last.t < 400 && Math.hypot(e.clientX - last.x, e.clientY - last.y) < 5) { lastClick = null; return onMapDbl(e); }
  onMapClick(e);
}, true);
let lastClick = null;
function onMapDbl(e) {
  if (S.mode === "add-subcatchment" && S.draft) return finishDraft();
  if (S.mode === "select") { const h = hitTest(e); if (h) { select(h.type, h.id); openProps(); } }
}
mapDiv.addEventListener("contextmenu", e => { if (S.mode.startsWith("add-")) { e.preventDefault(); if (S.draft) finishDraft(); else setMode("select"); } });
window.addEventListener("mousemove", e => {
  if (!e.target.closest || (!e.target.closest("#map") && !e.target.classList.contains("dragcover"))) return;
  const p = toData(e); if (!p) return;
  $("#sbXY").textContent = `X,Y: ${p[0].toFixed(3)}, ${p[1].toFixed(3)}`;
  if (S.draft) { S.draft.cursor = p; refreshOverlayThrottled(); }
});
let _ovT = 0;
function refreshOverlayThrottled() { const now = Date.now(); if (now - _ovT > 40) { _ovT = now; refreshOverlay(); } }

async function onMapClick(e) {
  const mode = S.mode;
  if (mode === "select") { const h = hitTest(e); if (h) select(h.type, h.id); else select(null); return; }
  const p = toData(e); if (!p) return;
  const type = mode.slice(4);
  try {
    if (["junction", "outfall", "storage", "raingage"].includes(type)) {
      const r = await api.post("add", { type, x: +p[0].toFixed(3), y: +p[1].toFixed(3) });
      toast(`${cap(type)} ${r.id} added`); S.sel = { type, id: r.id }; await refresh(true);
    } else if (type === "divider") {
      toast("Divider는 Diverted Link가 필요: Project ▸ Other Sections ▸ DIVIDERS에서 추가", true, 3500);
    } else if (isLinkType(type)) {
      const h = hitTest(e, "node");
      if (!S.draft) { if (!h) return toast("Click the inlet node first"); S.draft = { kind: "link", type, from: h.id, points: [nodeXY(h.id)] }; hint(`Inlet ${h.id}: click intermediate points, then the outlet node (Esc: cancel)`); }
      else if (h && h.id !== S.draft.from) {
        const d = S.draft; S.draft = null;
        const r = await api.post("add", { type, from: d.from, to: h.id, vertices: d.points.slice(1).map(q => q.map(v => +v.toFixed(3))) });
        toast(`${cap(type)} ${r.id} added`); S.sel = { type, id: r.id }; hint(modeHint(mode)); await refresh(true);
      } else { S.draft.points.push(p); }
      refreshOverlay();
    } else if (type === "subcatchment") {
      if (!S.draft) S.draft = { kind: "sub", points: [] };
      S.draft.points.push(p); hint("Click vertices; double-click, right-click or Enter to finish (Esc: cancel)"); refreshOverlay();
    }
  } catch (err) { toast(err.message, true, 4000); }
}
function nodeXY(id) { const n = S.model.nodes.find(v => v.id === id); return [n.x, n.y]; }
async function finishDraft() {
  const d = S.draft; if (!d) return;
  if (d.kind === "sub") {
    // 더블클릭으로 같은 점이 겹쳐 들어간 것 제거
    d.points = d.points.filter((p, i, a) => i === 0 || Math.hypot(p[0] - a[i - 1][0], p[1] - a[i - 1][1]) > 1e-9);
    if (d.points.length < 3) return toast("A subcatchment needs at least 3 vertices", true);
    S.draft = null;
    try { const r = await api.post("add", { type: "subcatchment", points: d.points.map(q => q.map(v => +v.toFixed(3))) }); toast(`Subcatchment ${r.id} added`); S.sel = { type: "subcatchment", id: r.id }; await refresh(true); }
    catch (err) { toast(err.message, true, 4000); }
  } else { S.draft = null; }
  hint(modeHint(S.mode)); refreshOverlay();
}
function modeHint(m) {
  if (m === "select") return "";
  const t = m.slice(4);
  if (isLinkType(t)) return `Add ${cap(t)}: click inlet node → (vertices) → outlet node`;
  if (t === "subcatchment") return "Add Subcatchment: click vertices, double-click to finish";
  return `Add ${cap(t === "raingage" ? "Rain Gage" : t)}: click on the map`;
}
function hint(s) { $("#modehint").textContent = s; }
function setMode(m) {
  S.mode = m; S.draft = null;
  $$(".tb.mode").forEach(b => b.classList.toggle("on", b.dataset.mode === m));
  mapDiv.classList.toggle("cross", m !== "select"); hint(modeHint(m)); refreshOverlay();
}

// ============================================================ 선택·속성 편집기
// 선택·지도 시점을 서버에 알려 Claude가 get_selection으로 바로 알 수 있게 한다
let _selT = null;
function shareSelection() {
  clearTimeout(_selT);
  _selT = setTimeout(() => api.post("selection", { type: S.sel && S.sel.type, id: S.sel && S.sel.id, tIdx: hasResults() ? S.tIdx : null, date: hasResults() ? S.meta.dates[S.tIdx] : null }).catch(() => {}), 250);
}
function select(type, id) {
  S.sel = type ? { type, id } : null; store.set("sel", S.sel); shareSelection();
  refreshOverlay(); syncListSelection();
  if ($("#propwin").style.display !== "none") loadProps();
}
function syncListSelection() {
  if (!S.sel) return;
  const key = "obj:" + S.sel.type;
  if (S.treeKey !== key) { S.treeKey = key; store.set("treeKey", key); renderTree(); }
  const lst = $("#itemlist"); for (const o of lst.options) o.selected = o.value === S.sel.id;
}
function openProps() { const w = $("#propwin"); w.style.display = "flex"; bringFront(w); loadProps(); }

const HINTS = {
  "Invert El.": "Elevation of the node's invert", "Max. Depth": "Maximum depth (from invert to ground surface or top)",
  "Initial Depth": "Initial water depth at the start of the simulation", "Surcharge Depth": "Additional depth above ground before flooding (pressurized)",
  "Ponded Area": "Area occupied by ponded water when flooded (requires ALLOW_PONDING)", "Length": "Conduit length",
  "Roughness": "Manning's roughness coefficient", "Inlet Offset": "Depth (or elevation) of the conduit invert above the inlet node invert",
  "Outlet Offset": "Depth (or elevation) of the conduit invert above the outlet node invert", "Shape": "Cross-section shape",
  "Max. Depth (Geom1)": "Full height of the cross section", "Barrels": "Number of identical parallel barrels",
  "Area": "Subcatchment area", "Width": "Characteristic width of the overland flow path", "% Slope": "Average surface slope",
  "% Imperv": "Percent of impervious area", "N-Imperv": "Manning's n for impervious area", "N-Perv": "Manning's n for pervious area",
  "Dstore-Imperv": "Depression storage for impervious area", "Dstore-Perv": "Depression storage for pervious area",
  "%Zero-Imperv": "Percent of impervious area with no depression storage", "Subarea Routing": "Internal routing between pervious and impervious areas",
  "Rain Gage": "Rain gage assigned to the subcatchment", "Outlet": "Node or subcatchment that receives runoff",
  "Rain Format": "Format of the rainfall data", "Time Interval": "Recording interval of the rainfall data (H:MM)",
  "Series Name": "Time series with the rainfall data", "Type": "Type of boundary condition / element", "Tide Gate": "YES if a flap gate prevents backflow",
};

async function loadProps() {
  const sel = S.sel, tb = $("#proptable tbody");
  if (!sel) { $("#propTitle").textContent = "Property Editor"; tb.innerHTML = ""; $("#prophint").textContent = ""; return; }
  let d;
  try { d = await api.get(`object?type=${sel.type}&id=${encodeURIComponent(sel.id)}`); } catch (e) { tb.innerHTML = `<tr><td colspan=2 class="err">${esc(e.message)}</td></tr>`; return; }
  $("#propTitle").textContent = `${d.typeLabel} ${d.id}`;
  let h = "";
  d.props.forEach((p, i) => { h += `<tr data-i="${i}" class="${p.editable ? "" : "ro"}"><td title="${esc(p.label)}">${esc(p.label)}</td><td title="${esc(p.value)}">${esc(p.value)}</td></tr>`; });
  if (d.results && d.results.length) {
    h += `<tr class="grp"><td colspan=2>Simulation Results</td></tr>`;
    for (const r of d.results) h += `<tr class="res ro"><td>${esc(r.label)}</td><td>${fmt(r.value, 4)}</td></tr>`;
  }
  tb.innerHTML = h; tb._props = d.props;
}
$("#proptable tbody").addEventListener("click", e => {
  const tr = e.target.closest("tr[data-i]"); if (!tr) return;
  $$("#proptable tr.sel").forEach(r => r.classList.remove("sel")); tr.classList.add("sel");
  const p = $("#proptable tbody")._props[+tr.dataset.i];
  $("#prophint").textContent = (HINTS[p.label] || p.label) + (p.section ? `  [${p.section}]` : "");
  if (!p.editable || e.target.cellIndex !== 1 || tr.querySelector("input,select")) return;
  const td = tr.cells[1];
  let inp;
  if (p.choices) { inp = document.createElement("select"); inp.innerHTML = p.choices.map(c => `<option ${c === p.value ? "selected" : ""}>${esc(c)}</option>`).join(""); }
  else { inp = document.createElement("input"); inp.value = p.value; }
  td.textContent = ""; td.appendChild(inp); inp.focus(); if (inp.select) inp.select();
  let done = false;
  const commit = async ok => {
    if (done) return; done = true;
    const v = inp.value;
    if (!ok || v === p.value) { td.textContent = p.value; return; }
    td.textContent = v;
    try { await api.post("object", { section: p.section, id: S.sel.id, attr: p.attr, value: v, create: !!p.create }); toast(`${p.label} = ${v}`); await refresh(true); }
    catch (err) { toast(err.message, true, 4000); td.textContent = p.value; }
  };
  inp.addEventListener("keydown", ev => { if (ev.key === "Enter") commit(true); if (ev.key === "Escape") commit(false); ev.stopPropagation(); });
  inp.addEventListener("blur", () => commit(true));
  if (p.choices) inp.addEventListener("change", () => commit(true));
});

// ============================================================ Project Browser
function renderTree() {
  const M = S.model; if (!M) return;
  const el = $("#tree"); let h = "";
  for (const g of M.tree) {
    const total = g.items.reduce((a, it) => a + (it.key.startsWith("obj:") ? it.names.length : 0), 0);
    if (g.items.length === 1 && g.items[0].label === g.group) {
      const it = g.items[0];
      h += `<div class="tnode leaf ${S.treeKey === it.key ? "sel" : ""} ${it.present ? "" : "empty"}" data-key="${it.key}"><span class="tl">${esc(g.group)}</span></div>`;
      continue;
    }
    const open = !!S.treeOpen[g.group];
    h += `<div class="tnode" data-group="${esc(g.group)}"><span class="tw">${open ? "▼" : "▶"}</span><span class="tl">${esc(g.group)}</span>${total ? ` <span class="cnt">(${total})</span>` : ""}</div>`;
    if (open) {
      h += `<div class="tchildren">`;
      for (const it of g.items) {
        const n = it.key.startsWith("obj:") ? ` <span class="cnt">(${it.names.length})</span>` : "";
        h += `<div class="tnode leaf ${S.treeKey === it.key ? "sel" : ""} ${it.present ? "" : "empty"}" data-key="${it.key}"><span class="tl">${esc(it.label)}</span>${n}</div>`;
      }
      h += `</div>`;
    }
  }
  el.innerHTML = h;
  fillItemList();
}
function treeItem(key) { for (const g of S.model.tree) for (const it of g.items) if (it.key === key) return it; return null; }
function fillItemList() {
  const it = treeItem(S.treeKey), lst = $("#itemlist");
  $("#listtitle").textContent = it ? it.label : "";
  lst.innerHTML = it ? it.names.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join("") : "";
  if (S.sel && it && it.key === "obj:" + S.sel.type) for (const o of lst.options) o.selected = o.value === S.sel.id;
}
$("#tree").addEventListener("click", e => {
  const n = e.target.closest(".tnode"); if (!n) return;
  if (n.dataset.group) { S.treeOpen[n.dataset.group] = !S.treeOpen[n.dataset.group]; store.set("treeOpen", S.treeOpen); return renderTree(); }
  S.treeKey = n.dataset.key; store.set("treeKey", S.treeKey); renderTree();
});
$("#tree").addEventListener("dblclick", e => { const n = e.target.closest(".tnode.leaf"); if (n) editTreeItem(n.dataset.key); });
function editTreeItem(key, name) {
  if (key.startsWith("obj:")) { if (S.sel) openProps(); return; }
  const sec = key.slice(4);
  if (sec === "OPTIONS") return openOptions();
  openSection(sec, name);
}
$("#itemlist").addEventListener("change", e => { if (S.treeKey.startsWith("obj:")) select(S.treeKey.slice(4), e.target.value); });
$("#itemlist").addEventListener("dblclick", e => { if (S.treeKey.startsWith("obj:")) { select(S.treeKey.slice(4), e.target.value); openProps(); } else editTreeItem(S.treeKey, e.target.value); });
$("#btnAdd").onclick = () => { if (S.treeKey.startsWith("obj:")) { $$('.tab')[1].classList.remove("on"); setMode("add-" + S.treeKey.slice(4)); } else editTreeItem(S.treeKey); };
$("#btnEdit").onclick = () => { const v = $("#itemlist").value; if (S.treeKey.startsWith("obj:")) { if (v) select(S.treeKey.slice(4), v); openProps(); } else editTreeItem(S.treeKey, v); };
$("#btnDel").onclick = () => { if (S.treeKey.startsWith("obj:")) { const v = $("#itemlist").value; if (v) { select(S.treeKey.slice(4), v); deleteSelected(); } } else editTreeItem(S.treeKey); };

async function deleteSelected() {
  if (!S.sel) return toast("Nothing selected");
  const what = `${cap(S.sel.type)} ${S.sel.id}`;
  if (!confirm(`Delete ${what}?` + (isNodeType(S.sel.type) ? "\n(connected links are also deleted)" : ""))) return;
  try { await api.post("delete", S.sel); toast(`${what} deleted`); S.sel = null; store.set("sel", null); await refresh(true); }
  catch (e) { toast(e.message, true, 4000); }
}

// 탭
$$(".tab").forEach(t => t.onclick = () => { $$(".tab").forEach(x => x.classList.toggle("on", x === t)); $$(".tabpage").forEach(p => p.classList.toggle("on", p.id === "tab-" + t.dataset.tab)); });

// ============================================================ Map Browser (테마·시간)
function fillThemeSelects() {
  for (const k of ["sub", "node", "link"]) {
    const sel = $("#theme" + cap(k));
    sel.innerHTML = THEMES[k].map(([v, l]) => `<option value="${v}" ${v.startsWith("r:") && !hasResults() ? "disabled" : ""}>${l}</option>`).join("");
    if (S.theme[k].startsWith("r:") && !hasResults()) S.theme[k] = "none";
    sel.value = S.theme[k];
    sel.onchange = async () => { S.theme[k] = sel.value; store.set("theme", S.theme); await loadThemeData(); drawMap(); };
  }
}
async function loadThemeData() {
  await Promise.all(["sub", "node", "link"].map(k => ensureVar(k, S.theme[k])));
}
function fillTimeControls() {
  const m = S.meta, d = $("#tpDate"), t = $("#tpTime"), sl = $("#tpSlider");
  if (!hasResults()) { d.innerHTML = ""; t.innerHTML = ""; sl.max = 0; $("#tpElapsed").textContent = ""; return; }
  S.tIdx = Math.min(S.tIdx, m.dates.length - 1);
  const dates = [...new Set(m.dates.map(s => s.split(" ")[0]))];
  d.innerHTML = dates.map(x => `<option>${x}</option>`).join("");
  sl.max = m.dates.length - 1; syncTimeControls();
}
function syncTimeControls() {
  const m = S.meta; if (!hasResults()) return;
  const [dd, tt] = m.dates[S.tIdx].split(" ");
  const d = $("#tpDate"), t = $("#tpTime");
  if (d.value !== dd) d.value = dd;
  const opts = m.dates.map((s, i) => [s, i]).filter(([s]) => s.startsWith(dd));
  if (t._date !== dd) { t.innerHTML = opts.map(([s, i]) => `<option value="${i}">${s.split(" ")[1]}</option>`).join(""); t._date = dd; }
  t.value = String(S.tIdx); $("#tpSlider").value = S.tIdx;
  const h = m.elapsed[S.tIdx], dys = Math.floor(h / 24), rem = h - dys * 24, hh = Math.floor(rem), mm = Math.round((rem - hh) * 60);
  $("#tpElapsed").textContent = `${dys} days ${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:00`;
}
function setTime(i) {
  if (!hasResults()) return;
  S.tIdx = Math.max(0, Math.min(S.meta.dates.length - 1, i)); store.set("tIdx", S.tIdx);
  syncTimeControls(); drawMap(); WINS.forEach(w => w.onTime && w.onTime()); shareSelection();
}
$("#tpDate").onchange = e => { const i = S.meta.dates.findIndex(s => s.startsWith(e.target.value)); if (i >= 0) setTime(i); };
$("#tpTime").onchange = e => setTime(+e.target.value);
$("#tpSlider").oninput = e => setTime(+e.target.value);
$$("[data-step]").forEach(b => b.onclick = () => setTime(S.tIdx + +b.dataset.step));
let anim = null;
$("#anPlay").onclick = () => {
  if (anim) { clearInterval(anim); anim = null; $("#anPlay").textContent = "▶"; return; }
  if (!hasResults()) return toast("No results");
  $("#anPlay").textContent = "❚❚";
  const tick = () => { const step = Math.max(1, Math.round(S.meta.dates.length / 200)); setTime((S.tIdx + step) % S.meta.dates.length); };
  anim = setInterval(tick, 260 - 24 * +$("#anSpeed").value);
};
$("#anStop").onclick = () => { if (anim) $("#anPlay").click(); };
$("#anRew").onclick = () => setTime(0);

// ============================================================ MDI 창
const WINS = new Map(); let ZTOP = 10;
function bringFront(w) { w.style.zIndex = ++ZTOP; $$(".win").forEach(x => x.classList.toggle("active", x === w)); }
function createWin({ id, title, w = 560, h = 380, x, y, onClose }) {
  if (WINS.has(id)) { const o = WINS.get(id); bringFront(o.el); return o; }
  const ws = $("#workspace"), n = WINS.size;
  const el = document.createElement("div"); el.className = "win";
  el.style.width = w + "px"; el.style.height = h + "px";
  el.style.left = (x ?? 40 + (n % 6) * 26) + "px"; el.style.top = (y ?? 30 + (n % 6) * 26) + "px";
  el.innerHTML = `<div class="wtitle"><span>${esc(title)}</span><span class="wclose">✕</span></div><div class="wbody"></div><div class="wresize"></div>`;
  ws.appendChild(el); bringFront(el);
  const obj = { id, el, body: $(".wbody", el), setTitle: t => ($(".wtitle span", el).textContent = t), close() { el.remove(); WINS.delete(id); onClose && onClose(); } };
  $(".wclose", el).onclick = () => obj.close();
  el.addEventListener("mousedown", () => bringFront(el));
  dragify(el, $(".wtitle", el), $(".wresize", el));
  new ResizeObserver(() => $$(".js-plotly-plot", el).forEach(safeResize)).observe(el);
  WINS.set(id, obj); return obj;
}
function safeResize(p) { if (p && p._fullLayout && p.offsetParent) try { Plotly.Plots.resize(p); } catch (e) {} }
function dragify(el, handle, resizer) {
  handle.addEventListener("mousedown", e => {
    if (e.target.classList.contains("wclose")) return;
    const sx = e.clientX, sy = e.clientY, ox = el.offsetLeft, oy = el.offsetTop;
    const mv = ev => { el.style.left = ox + ev.clientX - sx + "px"; el.style.top = Math.max(0, oy + ev.clientY - sy) + "px"; };
    const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); };
    addEventListener("mousemove", mv); addEventListener("mouseup", up); e.preventDefault();
  });
  if (resizer) resizer.addEventListener("mousedown", e => {
    const sx = e.clientX, sy = e.clientY, ow = el.offsetWidth, oh = el.offsetHeight;
    const mv = ev => { el.style.width = Math.max(220, ow + ev.clientX - sx) + "px"; el.style.height = Math.max(120, oh + ev.clientY - sy) + "px"; };
    const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); };
    addEventListener("mousemove", mv); addEventListener("mouseup", up); e.preventDefault(); e.stopPropagation();
  });
}
// 속성 편집기(고정 창)도 끌기 가능
dragify($("#propwin"), $("#propwin .wtitle"), null);
$("#propwin [data-close]").onclick = () => ($("#propwin").style.display = "none");
$("#propwin").addEventListener("mousedown", () => bringFront($("#propwin")));

// ============================================================ 보고서: Status / Summary
async function openStatus() {
  const w = createWin({ id: "status", title: "Status Report", w: 640, h: 460 });
  w.body.innerHTML = `<pre class="report">Loading...</pre>`;
  w.refresh = async () => { const r = await api.get("report"); $("pre", w.body).textContent = r.text; };
  await w.refresh();
}
async function openSummary() {
  const w = createWin({ id: "summary", title: "Summary Results", w: 720, h: 400 });
  w.body.innerHTML = `<div class="toolrow"><label>Topic <select class="topic"></select></label><span class="hint2"></span></div><div class="tablewrap"></div>`;
  let tables = {}, sortCol = null, sortDir = 1;
  const draw = () => {
    const t = tables[$(".topic", w.body).value]; const wrap = $(".tablewrap", w.body);
    if (!t) { wrap.innerHTML = "<p style='padding:8px'>No summary available. Run the simulation first.</p>"; return; }
    let rows = t.rows.slice();
    if (sortCol != null) rows.sort((a, b) => (a[sortCol] > b[sortCol] ? 1 : a[sortCol] < b[sortCol] ? -1 : 0) * sortDir);
    wrap.innerHTML = `<table class="grid"><thead><tr>${t.columns.map((c, i) => `<th data-c="${i}">${esc(c)}${sortCol === i ? (sortDir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(v => `<td>${esc(v ?? "")}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  };
  $(".tablewrap", w.body).onclick = e => { const th = e.target.closest("th"); if (!th) return; const c = +th.dataset.c; sortDir = sortCol === c ? -sortDir : 1; sortCol = c; draw(); };
  $(".topic", w.body).onchange = () => { sortCol = null; draw(); };
  w.refresh = async () => {
    tables = await api.get("summary"); const s = $(".topic", w.body), cur = s.value;
    s.innerHTML = Object.keys(tables).map(k => `<option>${esc(k)}</option>`).join("");
    if (cur && tables[cur]) s.value = cur; draw();
  };
  await w.refresh();
}

// ============================================================ 그래프: 시계열 / 산점도 / 표
const KIND_OPTS = [["subcatchment", "Subcatchment"], ["node", "Node"], ["link", "Link"], ["system", "System"]];
function kindOfSel() { if (!S.sel) return "node"; return S.sel.type === "subcatchment" ? "subcatchment" : isNodeType(S.sel.type) ? "node" : isLinkType(S.sel.type) ? "link" : "node"; }
function idsOf(kind) {
  if (!S.model) return [];
  return kind === "subcatchment" ? S.model.subs.map(s => s.id) : kind === "node" ? S.model.nodes.map(n => n.id) : kind === "link" ? S.model.links.map(l => l.id) : [""];
}
function varsOf(kind) {
  if (kind === "system") return ((S.meta && S.meta.kinds.system && S.meta.kinds.system.vars) || []).map(v => [v, v.replace(/_/g, " ")]);
  return (S.model.resultVars[kind] || []).map(v => [v.var, v.label]);
}
function seriesRow(def) {
  const d = document.createElement("div"); d.className = "srow";
  d.innerHTML = `<select class="k">${KIND_OPTS.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select><select class="i"></select><select class="v"></select><button class="rm" title="Remove">✕</button>`;
  const k = $(".k", d), i = $(".i", d), v = $(".v", d);
  const fill = () => {
    i.innerHTML = idsOf(k.value).map(x => `<option>${esc(x)}</option>`).join(""); i.style.display = k.value === "system" ? "none" : "";
    v.innerHTML = varsOf(k.value).map(([a, b]) => `<option value="${a}">${esc(b)}</option>`).join("");
  };
  k.value = def.kind; fill(); if (def.id != null) i.value = def.id; if (def.var) v.value = def.var;
  k.onchange = () => { fill(); d.dispatchEvent(new Event("change", { bubbles: true })); };
  return d;
}
function rowDef(d) { return { kind: $(".k", d).value, id: $(".i", d).value || "", var: $(".v", d).value }; }
function cursorShape() {
  if (!hasResults()) return [];
  const x = S.meta.elapsed[S.tIdx];
  return [{ type: "line", x0: x, x1: x, yref: "paper", y0: 0, y1: 1, line: { color: "#d00", width: 1, dash: "dot" } }];
}
function varLabel(kind, v) { const f = varsOf(kind).find(x => x[0] === v); return f ? f[1] : v; }

let TS_N = 0;
function openTimeSeries() {
  const k = kindOfSel(), id = S.sel ? S.sel.id : idsOf(k)[0];
  const w = createWin({ id: "ts" + ++TS_N, title: "Time Series Plot", w: 620, h: 420 });
  w.body.innerHTML = `<div class="serieslist"></div><div class="toolrow"><button class="add">Add Series</button><button class="usesel">Use Selected Object</button><span class="hint2" style="color:#666">Elapsed time in hours</span></div><div class="plot"></div>`;
  const list = $(".serieslist", w.body), plot = $(".plot", w.body);
  const defVar = k === "node" ? "depth" : k === "link" ? "flow" : "runoff";
  list.appendChild(seriesRow({ kind: k, id, var: defVar }));
  const draw = async () => {
    if (!hasResults()) { plot.innerHTML = "<p style='padding:8px'>No results available.</p>"; return; }
    const defs = $$(".srow", list).map(rowDef);
    const data = await Promise.all(defs.map(d => api.get(`results/series?kind=${d.kind}&id=${encodeURIComponent(d.id)}&var=${d.var}`).catch(() => null)));
    const traces = [], axes = {};
    defs.forEach((d, n) => {
      const r = data[n]; if (!r) return;
      const u = unitOf(d.kind === "subcatchment" ? "sub" : d.kind, "r:" + d.var) || d.var;
      if (!(u in axes)) axes[u] = Object.keys(axes).length;
      traces.push({ x: r.x, y: r.y, name: `${cap(d.kind)} ${d.id} ${varLabel(d.kind, d.var)}`.replace("  ", " "), yaxis: axes[u] ? "y2" : "y", line: { width: 1.6 } });
    });
    const units_ = Object.keys(axes);
    const lay = { margin: { l: 60, r: units_.length > 1 ? 60 : 16, t: 28, b: 44 }, legend: { orientation: "h", y: 1.12 }, showlegend: true,
      xaxis: { title: { text: "Elapsed Time (hours)" }, showline: true, mirror: true, gridcolor: "#e6e6e6" },
      yaxis: { title: { text: units_[0] || "" }, showline: true, mirror: true, gridcolor: "#e6e6e6" },
      shapes: cursorShape(), plot_bgcolor: "#fff" };
    if (units_.length > 1) lay.yaxis2 = { title: { text: units_[1] }, overlaying: "y", side: "right" };
    Plotly.react(plot, traces, lay, { responsive: true, displaylogo: false });
  };
  $(".add", w.body).onclick = () => { const last = $$(".srow", list).pop(); list.appendChild(seriesRow(last ? rowDef(last) : { kind: k, id, var: defVar })); draw(); };
  $(".usesel", w.body).onclick = () => { const last = $$(".srow", list).pop(); if (!S.sel || !last) return; const nk = kindOfSel(); $(".k", last).value = nk; $(".k", last).onchange(); $(".i", last).value = S.sel.id; draw(); };
  list.addEventListener("change", draw);
  list.addEventListener("click", e => { if (e.target.classList.contains("rm") && $$(".srow", list).length > 1) { e.target.parentElement.remove(); draw(); } });
  w.refresh = draw; w.onTime = () => plot.data && Plotly.relayout(plot, { shapes: cursorShape() });
  draw();
}

function openScatter() {
  const k = kindOfSel(), id = S.sel ? S.sel.id : idsOf(k)[0];
  const w = createWin({ id: "scatter" + ++TS_N, title: "Scatter Plot", w: 520, h: 440 });
  w.body.innerHTML = `<div class="serieslist"><div><b>X-Variable</b></div></div><div class="serieslist"><div><b>Y-Variable</b></div></div><div class="plot"></div>`;
  const [lx, ly] = $$(".serieslist", w.body);
  lx.appendChild(seriesRow({ kind: "subcatchment", id: idsOf("subcatchment")[0], var: "rainfall" }));
  ly.appendChild(seriesRow({ kind: k, id, var: k === "node" ? "depth" : k === "link" ? "flow" : "runoff" }));
  $$(".rm", w.body).forEach(b => b.remove());
  const plot = $(".plot", w.body);
  const draw = async () => {
    if (!hasResults()) { plot.innerHTML = "<p style='padding:8px'>No results available.</p>"; return; }
    const [a, b] = [rowDef($(".srow", lx)), rowDef($(".srow", ly))];
    const [ra, rb] = await Promise.all([a, b].map(d => api.get(`results/series?kind=${d.kind}&id=${encodeURIComponent(d.id)}&var=${d.var}`).catch(() => null)));
    if (!ra || !rb) return;
    Plotly.react(plot, [{ x: ra.y, y: rb.y, mode: "markers", marker: { size: 5, color: "#0050c8" }, type: "scattergl" }],
      { margin: { l: 60, r: 16, t: 10, b: 48 }, xaxis: { title: { text: `${a.id} ${varLabel(a.kind, a.var)}` }, showline: true, mirror: true }, yaxis: { title: { text: `${b.id} ${varLabel(b.kind, b.var)}` }, showline: true, mirror: true }, plot_bgcolor: "#fff" },
      { responsive: true, displaylogo: false });
  };
  w.body.addEventListener("change", draw); w.refresh = draw; draw();
}

function openTable() {
  const k = kindOfSel(), id = S.sel ? S.sel.id : idsOf(k)[0];
  const w = createWin({ id: "table" + ++TS_N, title: "Table - by Object", w: 640, h: 420 });
  w.body.innerHTML = `<div class="toolrow"><select class="k">${KIND_OPTS.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select><select class="i"></select><span class="vars"></span><button class="copy">Copy CSV</button></div><div class="tablewrap"></div>`;
  const ks = $(".k", w.body), is = $(".i", w.body), vs = $(".vars", w.body);
  let csv = "";
  const fill = () => {
    is.innerHTML = idsOf(ks.value).map(x => `<option>${esc(x)}</option>`).join(""); is.style.display = ks.value === "system" ? "none" : "";
    vs.innerHTML = varsOf(ks.value).map(([a, b], n) => `<label><input type="checkbox" value="${a}" ${n < 3 ? "checked" : ""}>${esc(b)}</label>`).join(" ");
  };
  ks.value = k; fill(); is.value = id;
  const draw = async () => {
    if (!hasResults()) { $(".tablewrap", w.body).innerHTML = "<p style='padding:8px'>No results available.</p>"; return; }
    const vars = $$("input:checked", vs).map(c => c.value);
    const data = await Promise.all(vars.map(v => api.get(`results/series?kind=${ks.value}&id=${encodeURIComponent(is.value)}&var=${v}`).catch(() => null)));
    const head = ["Date", "Time", "Elapsed (hr)", ...vars.map(v => varLabel(ks.value, v))];
    const rows = S.meta.dates.map((dt, n) => [...dt.split(" "), S.meta.elapsed[n].toFixed(3), ...data.map(d => (d ? fmt(d.y[n], 5) : ""))]);
    csv = [head, ...rows].map(r => r.join(",")).join("\n");
    $(".tablewrap", w.body).innerHTML = `<table class="grid"><thead><tr>${head.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(v => `<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  };
  ks.onchange = () => { fill(); draw(); }; is.onchange = draw; vs.onchange = draw;
  $(".copy", w.body).onclick = async () => { try { await navigator.clipboard.writeText(csv); toast("Copied"); } catch (e) { toast("Clipboard not available", true); } };
  w.refresh = draw; draw();
}

// ============================================================ 종단면도 (Profile)
let PF_N = 0;
function openProfile() {
  const nodes = S.model.nodes.map(n => n.id);
  const start = S.sel && isNodeType(S.sel.type) ? S.sel.id : nodes[0];
  const out = (S.model.nodes.find(n => n.type === "outfall") || {}).id || nodes[nodes.length - 1];
  const w = createWin({ id: "profile" + ++PF_N, title: "Profile Plot", w: 720, h: 420 });
  const opts = nodes.map(n => `<option>${esc(n)}</option>`).join("");
  w.body.innerHTML = `<div class="toolrow"><label>Start Node <select class="a">${opts}</select></label><button class="ua">◀ Selected</button><label>End Node <select class="b">${opts}</select></label><button class="ub">◀ Selected</button><label><input type="checkbox" class="mx" checked> Max HGL</label></div><div class="plot"></div>`;
  const a = $(".a", w.body), b = $(".b", w.body), plot = $(".plot", w.body);
  a.value = start; b.value = out;
  let P = null;
  const draw = () => {
    if (!P) return;
    const T = [], st = P.nodes.map(n => n.station);
    // 지표선
    T.push({ x: st, y: P.nodes.map(n => n.ground), mode: "lines", name: "Ground", line: { color: "#7a4b1e", width: 1.5 } });
    // 관로 바닥·관정
    const bx = [], by = [], cx = [], cy = [];
    for (const l of P.links) { bx.push(l.x0, l.x1, null); by.push(l.z0, l.z1, null); cx.push(l.x0, l.x1, null); cy.push(l.z0 + l.h, l.z1 + l.h, null); }
    // 수면 (현재 시점)
    const t = S.tIdx, hd = P.heads, wx = [], wy = [];
    if (Object.keys(hd).length) {
      P.links.forEach((l, i) => {
        const na = P.nodes[i].id, nb = P.nodes[i + 1].id;
        const ha = hd[na] ? hd[na][Math.min(t, hd[na].length - 1)] : null, hb = hd[nb] ? hd[nb][Math.min(t, hd[nb].length - 1)] : null;
        if (ha == null || hb == null) return;
        const ta = Math.max(ha, l.z0), tb = Math.max(hb, l.z1);
        if (ta - l.z0 < 1e-4 && tb - l.z1 < 1e-4) return;
        wx.push(l.x0, l.x1, l.x1, l.x0, l.x0, null); wy.push(l.z0, l.z1, tb, ta, l.z0, null);
      });
    }
    T.push({ x: wx, y: wy, mode: "lines", fill: "toself", fillcolor: "rgba(40,110,255,0.55)", line: { color: "rgba(0,60,200,0.8)", width: 1 }, name: "Water", hoverinfo: "skip" });
    T.push({ x: bx, y: by, mode: "lines", line: { color: "#000", width: 1.5 }, name: "Invert", hoverinfo: "skip" });
    T.push({ x: cx, y: cy, mode: "lines", line: { color: "#000", width: 1.5 }, name: "Crown", hoverinfo: "skip" });
    // 맨홀
    const mx = [], my = [];
    for (const n of P.nodes) { mx.push(n.station, n.station, null); my.push(n.invert, n.ground, null); }
    T.push({ x: mx, y: my, mode: "lines", line: { color: "#000", width: 1 }, hoverinfo: "skip", name: "Node" });
    // HGL, 최대 HGL
    if (Object.keys(hd).length) {
      T.push({ x: st, y: P.nodes.map(n => hd[n.id] ? hd[n.id][Math.min(t, hd[n.id].length - 1)] : null), mode: "lines+markers", line: { color: "#0030c0", width: 1 }, marker: { size: 4 }, name: "HGL",
        text: P.nodes.map(n => n.id), hovertemplate: "%{text}<br>Head %{y:.3f}<extra></extra>" });
      if ($(".mx", w.body).checked) T.push({ x: st, y: P.nodes.map(n => hd[n.id] ? Math.max(...hd[n.id].filter(v => v != null)) : null), mode: "lines", line: { color: "#d00", dash: "dash", width: 1 }, name: "Max HGL" });
    }
    T.push({ x: st, y: P.nodes.map(n => n.ground), mode: "text", text: P.nodes.map(n => n.id), textposition: "top center", textfont: { size: 10 }, hoverinfo: "skip", showlegend: false });
    const u = units().len;
    const ttl = hasResults() ? `${S.meta.dates[S.tIdx]}` : "";
    Plotly.react(plot, T, { margin: { l: 60, r: 16, t: 26, b: 44 }, showlegend: false, title: { text: ttl, font: { size: 11 }, x: 0.99, xanchor: "right", y: 0.99 },
      xaxis: { title: { text: `Distance (${u})` }, showline: true, mirror: true, gridcolor: "#eee", zeroline: false },
      yaxis: { title: { text: `Elevation (${u})` }, showline: true, mirror: true, gridcolor: "#eee", zeroline: false }, plot_bgcolor: "#fff", uirevision: "pf" },
      { responsive: true, displaylogo: false });
  };
  const load = async () => {
    try { P = await api.get(`profile?from=${encodeURIComponent(a.value)}&to=${encodeURIComponent(b.value)}`); w.setTitle(`Profile Plot - ${a.value} to ${b.value}`); draw(); }
    catch (e) { P = null; plot.innerHTML = `<p class="err" style="padding:8px">${esc(e.message)}</p>`; }
  };
  a.onchange = load; b.onchange = load; $(".mx", w.body).onchange = draw;
  $(".ua", w.body).onclick = () => { if (S.sel && isNodeType(S.sel.type)) { a.value = S.sel.id; load(); } };
  $(".ub", w.body).onclick = () => { if (S.sel && isNodeType(S.sel.type)) { b.value = S.sel.id; load(); } };
  w.refresh = load; w.onTime = draw; load();
}

// ============================================================ 섹션 편집기 (모든 SWMM 기능)
function parseNamed(text, sec) {
  // TIMESERIES: name [date] time value  |  CURVES: name [type] x y
  const out = {};
  for (const raw of text.split("\n")) {
    const line = raw.split(";")[0].trim(); if (!line || line.startsWith("[")) continue;
    const tk = line.split(/\s+/); const name = tk[0]; (out[name] = out[name] || []);
    if (sec === "TIMESERIES") {
      if (tk[1] && tk[1].toUpperCase() === "FILE") continue;
      for (let i = 1; i + 1 < tk.length; i += 2) {
        let t = tk[i], v = tk[i + 1];
        if (/\d+\/\d+\/\d+/.test(t)) { i++; t = tk[i]; v = tk[i + 1]; if (v === undefined) break; }
        const h = t.includes(":") ? (+t.split(":")[0] + (+t.split(":")[1] || 0) / 60) : +t;
        out[name].push([h, +v]);
      }
    } else {
      let i = 1; if (tk[1] && isNaN(+tk[1])) i = 2;
      for (; i + 1 < tk.length; i += 2) out[name].push([+tk[i], +tk[i + 1]]);
    }
  }
  return out;
}
async function openSection(sec, focusName) {
  const w = createWin({ id: "sec-" + sec, title: `[${sec}] Editor`, w: 620, h: 460 });
  const preview = sec === "TIMESERIES" || sec === "CURVES";
  w.body.innerHTML = `<div class="toolrow"><button class="save">Save</button><button class="revert">Revert</button>${preview ? `<label>Preview <select class="nm"></select></label>` : ""}<span class="msg" style="color:#666"></span></div>
    <div class="secsplit"><textarea class="sec" spellcheck="false"></textarea>${preview ? `<div class="secprev"><div class="plot"></div></div>` : ""}</div>`;
  const ta = $("textarea", w.body), msg = $(".msg", w.body);
  let orig = "";
  const drawPrev = () => {
    if (!preview) return;
    const data = parseNamed(ta.value, sec), nm = $(".nm", w.body), cur = nm.value;
    nm.innerHTML = Object.keys(data).map(n => `<option>${esc(n)}</option>`).join("");
    if (cur && data[cur]) nm.value = cur; else if (focusName && data[focusName]) nm.value = focusName;
    const pts = data[nm.value] || [], plot = $(".plot", w.body);
    const isRain = sec === "TIMESERIES" && S.model.gages.some(g => g.series === nm.value);
    Plotly.react(plot, [isRain
      ? { type: "bar", x: pts.map(p => p[0]), y: pts.map(p => p[1]), marker: { color: "#3a7bd5" } }
      : { x: pts.map(p => p[0]), y: pts.map(p => p[1]), mode: "lines+markers", line: { color: "#0050c8" }, marker: { size: 4 } }],
      { margin: { l: 50, r: 10, t: 8, b: 36 }, bargap: 0, xaxis: { title: { text: sec === "TIMESERIES" ? "Time (hours)" : "X" }, showline: true, mirror: true }, yaxis: { showline: true, mirror: true, title: { text: isRain ? units().rain : "" } }, plot_bgcolor: "#fff" },
      { responsive: true, displaylogo: false, displayModeBar: false });
  };
  const load = async () => {
    const r = await api.get("section?name=" + sec); orig = r.text; ta.value = r.text; msg.textContent = r.exists ? "" : "(section not in project yet: Save to add)";
    drawPrev();
    if (focusName) { const i = ta.value.search(new RegExp("^\\s*" + focusName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b", "m")); if (i >= 0) { ta.focus(); ta.setSelectionRange(i, i); } }
  };
  let tmo; ta.addEventListener("input", () => { clearTimeout(tmo); tmo = setTimeout(drawPrev, 400); msg.textContent = "modified"; });
  if (preview) $(".nm", w.body).onchange = drawPrev;
  $(".save", w.body).onclick = async () => {
    try { await api.post("section", { name: sec, text: ta.value }); orig = ta.value; msg.textContent = "saved"; toast(`[${sec}] saved`); await refresh(true); }
    catch (e) { msg.textContent = ""; toast(e.message, true, 5000); }
  };
  $(".revert", w.body).onclick = () => { ta.value = orig; drawPrev(); msg.textContent = ""; };
  w.refresh = async () => { if (ta.value === orig) await load(); };
  await load();
}

// ---------- Simulation Options (SWMM Options 대화상자 대응)
const OPTION_KEYS = [
  ["General", [["FLOW_UNITS", ["CFS", "GPM", "MGD", "CMS", "LPS", "MLD"]], ["INFILTRATION", ["HORTON", "MODIFIED_HORTON", "GREEN_AMPT", "MODIFIED_GREEN_AMPT", "CURVE_NUMBER"]],
    ["FLOW_ROUTING", ["STEADY", "KINWAVE", "DYNWAVE"]], ["LINK_OFFSETS", ["DEPTH", "ELEVATION"]], ["FORCE_MAIN_EQUATION", ["H-W", "D-W"]],
    ["ALLOW_PONDING", ["YES", "NO"]], ["SKIP_STEADY_STATE", ["YES", "NO"]], ["MIN_SLOPE"], ["SYS_FLOW_TOL"], ["LAT_FLOW_TOL"],
    ["IGNORE_RAINFALL", ["YES", "NO"]], ["IGNORE_SNOWMELT", ["YES", "NO"]], ["IGNORE_GROUNDWATER", ["YES", "NO"]], ["IGNORE_RDII", ["YES", "NO"]], ["IGNORE_ROUTING", ["YES", "NO"]], ["IGNORE_QUALITY", ["YES", "NO"]]]],
  ["Dates", [["START_DATE"], ["START_TIME"], ["REPORT_START_DATE"], ["REPORT_START_TIME"], ["END_DATE"], ["END_TIME"], ["SWEEP_START"], ["SWEEP_END"], ["DRY_DAYS"]]],
  ["Time Steps", [["REPORT_STEP"], ["WET_STEP"], ["DRY_STEP"], ["ROUTING_STEP"], ["RULE_STEP"]]],
  ["Dynamic Wave", [["INERTIAL_DAMPING", ["NONE", "PARTIAL", "FULL"]], ["NORMAL_FLOW_LIMITED", ["SLOPE", "FROUDE", "BOTH"]], ["SURCHARGE_METHOD", ["EXTRAN", "SLOT"]],
    ["VARIABLE_STEP"], ["LENGTHENING_STEP"], ["MIN_SURFAREA"], ["MAX_TRIALS"], ["HEAD_TOLERANCE"], ["THREADS"]]],
];
async function openOptions() {
  const w = createWin({ id: "options", title: "Simulation Options", w: 420, h: 520 });
  const r = await api.get("section?name=OPTIONS");
  const cur = {}, extra = [];
  for (const raw of r.text.split("\n")) { const l = raw.split(";")[0].trim(); if (!l || l.startsWith("[")) continue; const [k, ...v] = l.split(/\s+/); cur[k.toUpperCase()] = v.join(" "); }
  const known = new Set(OPTION_KEYS.flatMap(g => g[1].map(o => o[0])));
  for (const k of Object.keys(cur)) if (!known.has(k)) extra.push(k);
  let h = `<div class="propbody"><table id="opttable" class="grid" style="width:100%">`;
  for (const [g, keys] of OPTION_KEYS) {
    h += `<tr><td colspan=2 style="background:#e8e8e8;font-weight:600">${g}</td></tr>`;
    for (const [k, ch] of keys) {
      const v = cur[k] ?? "";
      h += `<tr><td style="text-align:left">${k}</td><td style="text-align:left">${ch ? `<select data-k="${k}"><option value=""></option>${ch.map(c => `<option ${c === v.toUpperCase() ? "selected" : ""}>${c}</option>`).join("")}</select>` : `<input data-k="${k}" value="${esc(v)}" style="width:100%">`}</td></tr>`;
    }
  }
  for (const k of extra) h += `<tr><td style="text-align:left">${k}</td><td><input data-k="${k}" value="${esc(cur[k])}" style="width:100%"></td></tr>`;
  h += `</table></div><div class="toolrow"><button class="save">OK</button><button class="cancel">Cancel</button><span style="color:#666">Blank = SWMM default</span></div>`;
  w.body.innerHTML = h;
  $(".cancel", w.body).onclick = () => w.close();
  $(".save", w.body).onclick = async () => {
    const lines = ["[OPTIONS]", ";;Option             Value"];
    $$("[data-k]", w.body).forEach(el => { const v = el.value.trim(); if (v) lines.push(el.dataset.k.padEnd(21) + v); });
    try { await api.post("section", { name: "OPTIONS", text: lines.join("\n") }); toast("Options saved"); w.close(); await refresh(true); }
    catch (e) { toast(e.message, true, 5000); }
  };
}
function openDetails() {
  const w = createWin({ id: "details", title: "Project Details - All Sections", w: 360, h: 460 });
  let h = `<div class="tablewrap" style="padding:6px">`;
  for (const g of S.model.tree) for (const it of g.items) if (it.key.startsWith("sec:"))
    h += `<div style="padding:2px 0"><a href="#" data-s="${it.section}" style="${it.present ? "" : "color:#888"}">[${it.section}]</a> <span style="color:#666">${esc(it.label !== it.section ? it.label : "")}</span></div>`;
  for (const s of ["JUNCTIONS", "OUTFALLS", "DIVIDERS", "STORAGE", "CONDUITS", "PUMPS", "ORIFICES", "WEIRS", "OUTLETS", "XSECTIONS", "SUBCATCHMENTS", "SUBAREAS", "INFILTRATION", "RAINGAGES"])
    h += `<div style="padding:2px 0"><a href="#" data-s="${s}">[${s}]</a> <span style="color:#666">(raw text)</span></div>`;
  w.body.innerHTML = h + "</div>";
  w.body.onclick = e => { const a = e.target.closest("[data-s]"); if (a) { e.preventDefault(); openSection(a.dataset.s); } };
}

// ============================================================ 실행
async function runSim() {
  setRunStatus({ state: "running", message: "Running simulation..." });
  try {
    const r = await api.post("run");
    showRunStatus(r); await refresh(true);
  } catch (e) { toast(e.message, true, 5000); }
}
function showRunStatus(r) {
  const w = createWin({ id: "runstatus", title: "Run Status", w: 400, h: 250, x: 120, y: 80 });
  const ok = r.state === "ok";
  let h = `<div style="padding:12px;flex:1;overflow:auto"><div style="font-size:14px;margin-bottom:10px" class="${ok ? "" : "err"}">${ok ? "✔" : "✖"} ${esc(r.message)}</div>`;
  if (r.runoffError != null) h += `<div>Continuity Error — Surface Runoff: <b>${r.runoffError} %</b></div>`;
  if (r.routingError != null) h += `<div>Continuity Error — Flow Routing: <b>${r.routingError} %</b></div>`;
  if (r.qualityError != null) h += `<div>Continuity Error — Quality Routing: <b>${r.qualityError} %</b></div>`;
  for (const e of r.errors || []) h += `<div class="err">${esc(e)}</div>`;
  for (const e of r.warnings || []) h += `<div class="warn">${esc(e)}</div>`;
  h += `</div><div class="toolrow"><button class="ok">OK</button><button class="rep">Status Report</button></div>`;
  w.body.innerHTML = h; $(".ok", w.body).onclick = () => w.close(); $(".rep", w.body).onclick = () => { w.close(); openStatus(); };
}
function setRunStatus(sim) {
  const el = $("#sbRun");
  const map = { ok: ["ok", "Run Successful"], error: ["err", "Run Failed"], invalid: ["inv", "Results Invalid"], running: ["run", "Running..."], none: ["", "No Results"] };
  const [c, t] = map[sim.state] || ["", sim.state];
  el.className = c; $("b", el).textContent = t + (sim.time ? ` (${sim.time})` : "");
  el.title = [sim.message, sim.runoffError != null ? `Runoff continuity: ${sim.runoffError}%` : "", sim.routingError != null ? `Routing continuity: ${sim.routingError}%` : "", ...(sim.errors || [])].filter(Boolean).join("\n");
}

// ============================================================ 메뉴·명령
function command(cmd) {
  closeMenus();
  const [c, arg] = cmd.split(":");
  switch (c) {
    case "run": return runSim();
    case "status": return openStatus();
    case "summary": return openSummary();
    case "graph": return arg === "profile" ? openProfile() : arg === "ts" ? openTimeSeries() : openScatter();
    case "table": return openTable();
    case "mode": return setMode(cmd.slice(5));
    case "zoomFull": return zoomFull();
    case "delete": return deleteSelected();
    case "toggle": S.view[arg] = !S.view[arg]; store.set("view", S.view); syncMenuChecks(); return drawMap();
    case "sec": return openSection(arg);
    case "options": return openOptions();
    case "details": return openDetails();
    case "autorun": return api.post("autorun", { on: !(S.state && S.state.autorun) }).then(() => refresh(false));
    case "reload": return refresh(true);
    case "exportInp": { const a = document.createElement("a"); a.href = "/download.inp"; a.download = S.model.file; return a.click(); }
    case "find": { const id = prompt("Find object ID:"); if (!id) return; return findObject(id.trim()); }
    case "closeAll": return [...WINS.values()].forEach(w => w.close());
    case "help": return openHelp();
  }
}
function findObject(id) {
  const M = S.model;
  const n = M.nodes.find(v => v.id === id), l = M.links.find(v => v.id === id), s = M.subs.find(v => v.id === id), g = M.gages.find(v => v.id === id);
  const o = n ? [n.type, id] : l ? [l.type, id] : s ? ["subcatchment", id] : g ? ["raingage", id] : null;
  if (!o) return toast(`${id} not found`, true);
  select(...o); openProps();
}
function openHelp() {
  const w = createWin({ id: "help", title: "How to Use", w: 520, h: 420 });
  w.body.innerHTML = `<div style="padding:12px;overflow:auto;line-height:1.6">
  <b>지도</b>: 드래그 = 이동, 휠 = 확대/축소, 클릭 = 선택, 더블클릭 = 속성 편집기.<br>
  <b>객체 추가</b>: 툴바의 객체 버튼 → 지도 클릭. 링크는 시작 절점 → (꺾은점) → 끝 절점. 유역은 꼭짓점 클릭 후 더블클릭/우클릭/Enter. Esc = 취소.<br>
  <b>속성 편집</b>: Property Editor의 Value 칸을 클릭해 수정, Enter로 저장.<br>
  <b>기타 기능</b>: Project 탭 트리에서 Curves, Time Series, Controls, LID, Pollutants 등을 더블클릭하면 해당 섹션 원문 편집기가 열린다. Project ▸ Details에서 모든 섹션에 접근할 수 있다.<br>
  <b>Map 탭</b>: 테마(색칠 변수)와 시간 선택, 애니메이션.<br>
  <b>Report</b>: Status, Summary, Profile/Time Series/Scatter 그래프, 표.<br>
  <b>Claude 연동</b>: inp 파일이 바뀌면 자동으로 다시 읽고(자동 실행 켜짐 시) 모의 후 화면을 갱신한다.<br>
  <b>단축키</b>: F5 실행, Del 삭제, Esc 선택 모드.</div>`;
}
function closeMenus() { $$(".menu").forEach(m => m.classList.remove("open")); }
function syncMenuChecks() {
  for (const k of ["subLabels", "nodeLabels", "linkLabels", "legends", "arrows"]) { const a = $(`[data-cmd="toggle:${k}"]`); if (a) a.classList.toggle("checked", !!S.view[k]); }
  const ar = $('[data-cmd="autorun"]'); if (ar) ar.classList.toggle("checked", !!(S.state && S.state.autorun));
}
$$(".menu > span").forEach(sp => {
  sp.onclick = e => { const m = sp.parentElement, open = m.classList.contains("open"); closeMenus(); if (!open) m.classList.add("open"); e.stopPropagation(); };
  sp.onmouseenter = () => { if ($(".menu.open") && !sp.parentElement.classList.contains("open")) { closeMenus(); sp.parentElement.classList.add("open"); } };
});
document.addEventListener("click", e => { const a = e.target.closest("[data-cmd]"); if (a) { e.preventDefault(); command(a.dataset.cmd); } else if (!e.target.closest(".menu")) closeMenus(); });
document.addEventListener("keydown", e => {
  if (e.target.matches("input, textarea, select")) return;
  if (e.key === "F5") { e.preventDefault(); runSim(); }
  else if (e.key === "Delete") deleteSelected();
  else if (e.key === "Escape") { if (S.draft) { S.draft = null; refreshOverlay(); hint(modeHint(S.mode)); } else setMode("select"); }
  else if (e.key === "Enter" && S.draft) finishDraft();
});
// 브라우저 패널 크기 조절
$("#splitter").addEventListener("mousedown", e => {
  const b = $("#browser"), sx = e.clientX, ow = b.offsetWidth;
  const mv = ev => { b.style.width = Math.max(180, Math.min(520, ow + ev.clientX - sx)) + "px"; safeResize(mapDiv); };
  const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); };
  addEventListener("mousemove", mv); addEventListener("mouseup", up); e.preventDefault();
});

// ============================================================ 동기화 (외부 수정·자동 실행 반영)
let refreshing = false;
async function refresh(force) {
  if (refreshing) return; refreshing = true;
  try {
    const st = await api.get("state"); S.state = st;
    setRunStatus(st.sim); syncMenuChecks();
    $("#sbAuto").textContent = st.autorun ? "Auto-Run: On" : "Auto-Run: Off";
    if (st.loadError) toast("Input error: " + st.loadError, true, 5000);
    if (!force && st.version === S.version) return;
    S.model = await api.get("model");
    S.meta = st.sim.state === "running" ? S.meta : await api.get("results/meta").catch(() => null);
    S.varCache = {};
    $("#wintitle").textContent = `SWMM Live - ${S.model.file}` + (S.model.title ? ` — ${S.model.title}` : "");
    $("#sbUnits").textContent = `Flow Units: ${S.model.flowUnits}`;
    $("#sbOffsets").textContent = `Offsets: ${cap(S.model.offsets.toLowerCase())}`;
    if (S.sel && !selExists(S.sel)) { S.sel = null; store.set("sel", null); }
    renderTree(); fillThemeSelects(); fillTimeControls();
    await loadThemeData();
    if (typeof Plotly === "undefined") throw new Error("Plotly failed to load. Check server dependencies and reload the page.");
    drawMap();
    S.version = st.version;
    const pw = $("#propwin"); if (pw.style.display !== "none" && !pw.querySelector("input,select")) loadProps();
    for (const w of WINS.values()) if (w.refresh) try { await w.refresh(); } catch (e) {}
  } catch (e) { $("#sbRun b").textContent = "Refresh failed"; $("#sbRun").className = "err"; console.error("SWMM Live refresh failed:", e); toast(e.message || String(e), true, 5000); }
  finally { refreshing = false; }
}
function selExists(sel) {
  const M = S.model;
  if (isNodeType(sel.type)) return M.nodes.some(n => n.id === sel.id);
  if (isLinkType(sel.type)) return M.links.some(n => n.id === sel.id);
  if (sel.type === "subcatchment") return M.subs.some(n => n.id === sel.id);
  if (sel.type === "raingage") return M.gages.some(n => n.id === sel.id);
  return false;
}

refresh(true).then(() => { syncMenuChecks(); if (hasResults()) syncTimeControls(); shareSelection(); });
setInterval(() => refresh(false), 1000);
