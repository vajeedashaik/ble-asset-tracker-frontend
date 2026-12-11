/* Simulation Lab UI controller. Renders the floor plan (SVG), panels, charts and pipeline from the engine state.
   All values shown are computed from the running simulation; nothing is hard-coded. */
(function () {
  "use strict";
  const E = window.SimEngine;
  const C = window.Charts;
  const esc = C.esc;
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const NS = "http://www.w3.org/2000/svg";
  const INK = "#17181b", ORANGE = "#ee6a2a", MUTED = "#a8a59c";
  // Categorical slots in fixed order; a device keeps its colour for the whole session (colour follows the entity).
  const SERIES = ["#257de0", "#00b894", "#6a4ce2", "#ee7fac", "#008a17", "#f2a600"];
  const ROLE_SHORT = { asset: "Asset", anchor: "Anchor", gateway: "Gateway", "gateway-only": "Gateway only", inactive: "Off" };
  const TYPE_LABEL = { phone: "Smartphone", laptop: "Laptop", tag: "BLE tag" };
  const FW = E.FLOOR.width, FH = E.FLOOR.height;
  // Landscape layout, and a transposed (portrait) layout for phones so the floor fills the screen width.
  // The transpose swaps the x and y axes on screen; both axes still read from the top-left origin.
  const VB_LAND = { x: -1.4, y: -1.3, w: FW + 2.6, h: FH + 2.5 };
  const VB_PORT = { x: -1.15, y: -1.0, w: FH + 2.6, h: FW + 1.7 };
  let VB = VB_LAND;
  let rotated = false;
  const WINDOW_MS = 60000;

  // ------------------------------------------------------------------ state
  let scenarioId = 1;
  let scenario = E.scenarioConfig(1);
  const sim = new E.Simulation(scenario.cfg);
  sim.timeline = scenario.timeline;
  const ui = {
    tab: "live", move: "drag", route: scenario.route || "patrol", waypoints: [], target: null,
    layers: { coverage: true, truth: true, estimate: true, trails: true },
    speed: 1, present: false, allowAnchorMove: false, freshRun: false,
    training: false, trainPending: false, trainError: null, expanded: new Set(), spotAnchors: false,
    lastOutcome: {}, lastPulse: 0, lastHit: {}, scenarioStarted: false,
  };
  const colorIdx = new Map();
  function colorFor(id) {
    if (!colorIdx.has(id)) colorIdx.set(id, colorIdx.size);
    return SERIES[colorIdx.get(id) % SERIES.length];
  }
  sim.cfg.devices.forEach((d) => colorFor(d.id));

  // ------------------------------------------------------------------ Streamlit component protocol (no npm needed)
  const inStreamlit = window.parent !== window;
  function post(type, extra) {
    if (inStreamlit) window.parent.postMessage(Object.assign({ isStreamlitMessage: true, type }, extra || {}), "*");
  }
  let lastH = 0;
  function reportHeight() {
    if (ui && ui.present) return; // the frame is pinned to the viewport while presenting
    const h = Math.ceil($("#lab").getBoundingClientRect().height) + 6;
    if (Math.abs(h - lastH) > 1) { lastH = h; post("streamlit:setFrameHeight", { height: h }); }
  }

  // ------------------------------------------------------------------ helpers
  const fmt1 = (v) => (v == null || !isFinite(v) ? "—" : v.toFixed(1));
  const fmt2 = (v) => (v == null || !isFinite(v) ? "—" : v.toFixed(2));
  // Browsers coarsen performance.now() (often to 0.1 ms), so sub-resolution timings are shown as "< 0.1 ms".
  const fmtMs = (v) => (v == null ? "—" : v < 0.1 ? "< 0.1 ms" : v < 1 ? `${v.toFixed(2)} ms` : `${v.toFixed(1)} ms`);
  const pct = (v) => (v == null ? "—" : `${Math.round(v * 100)}%`);
  const xy = (p) => (p ? `${fmt1(p.x)}, ${fmt1(p.y)} m` : "—");
  function el(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  }
  function toast(msg, kind) {
    const t = document.createElement("div");
    t.className = "toast" + (kind ? ` toast--${kind}` : "");
    t.textContent = msg;
    const host = $("#toasts");
    host.appendChild(t);
    while (host.children.length > 3) host.removeChild(host.firstChild);
    setTimeout(() => t.remove(), kind === "alert" ? 6000 : 3200);
  }
  function deviceName(id) { const d = sim.device(id); return d ? d.name : id; }

  // ------------------------------------------------------------------ floor plan (static layers)
  const svg = $("#floor");
  const L = {};
  let unit = 0.05; // metres per CSS pixel, recomputed on resize

  function computeUnit() {
    const w = svg.clientWidth || 800;
    unit = VB.w / w;
  }
  function wantRotated() { return ($("#floorWrap").clientWidth || 800) < 560; }
  /** Floor point for a screen-aligned offset (sdx right, sdy down, metres) from floor point (fx, fy). */
  function place(fx, fy, sdx, sdy) { return rotated ? [fx + sdy, fy + sdx] : [fx + sdx, fy + sdy]; }
  /** Text element at a floor point that always reads horizontally. */
  function label(parent, fx, fy, text, attrs) {
    const t = el("text", Object.assign({ x: fx, y: fy }, attrs || {}), parent);
    if (rotated) t.setAttribute("transform", `translate(${fx} ${fy}) matrix(0 1 1 0 0 0) translate(${-fx} ${-fy})`);
    t.textContent = text;
    return t;
  }
  const upright = () => (rotated ? " matrix(0 1 1 0 0 0)" : "");

  function buildFloor() {
    rotated = wantRotated();
    VB = rotated ? VB_PORT : VB_LAND;
    svg.setAttribute("viewBox", `${VB.x} ${VB.y} ${VB.w} ${VB.h}`);
    svg.style.aspectRatio = `${VB.w} / ${VB.h}`;
    $("#floorWrap").classList.toggle("rotated", rotated);
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    computeUnit();
    const u = unit;
    const defs = el("defs", {}, svg);
    const clip = el("clipPath", { id: "floorClip" }, defs);
    el("rect", { x: 0, y: 0, width: E.FLOOR.width, height: E.FLOOR.height }, clip);
    L.root = el("g", { transform: rotated ? "matrix(0 1 1 0 0 0)" : "" }, svg);
    for (const k of ["grid", "rooms", "walls", "cov", "trails", "wp", "links", "pulses", "spot", "est", "devs", "scale"]) L[k] = el("g", { class: `f-${k}` }, L.root);
    L.cov.setAttribute("clip-path", "url(#floorClip)");
    L.pulses.setAttribute("clip-path", "url(#floorClip)");
    L.grid.setAttribute("class", "f-grid");
    const F = E.FLOOR;
    for (let x = 0; x <= F.width; x++) el("line", { x1: x, y1: 0, x2: x, y2: F.height, class: x % 2 ? "" : "major" }, L.grid);
    for (let y = 0; y <= F.height; y++) el("line", { x1: 0, y1: y, x2: F.width, y2: y, class: y % 2 ? "" : "major" }, L.grid);
    const fs = 10 * u;
    for (let x = 0; x <= F.width; x += 4) {
      if (rotated) label(L.grid, x + fs * 0.35, -0.3, x, { class: "f-axis", "font-size": fs, "text-anchor": "end" });
      else label(L.grid, x, -0.35, x, { class: "f-axis", "font-size": fs, "text-anchor": "middle" });
    }
    for (let y = 0; y <= F.height; y += 2) {
      if (rotated) label(L.grid, -0.3, y, y, { class: "f-axis", "font-size": fs, "text-anchor": "middle" });
      else label(L.grid, -0.35, y + fs * 0.35, y, { class: "f-axis", "font-size": fs, "text-anchor": "end" });
    }
    // rooms
    const restricted = new Set(sim.cfg.restrictedRooms || []);
    for (const r of F.rooms) {
      const isR = restricted.has(r.id);
      el("rect", { x: r.x, y: r.y, width: r.w, height: r.h, class: "f-room" + (isR ? " restricted" : ""), opacity: r.id === "corridor" ? 0.55 : 1 }, L.rooms);
      const big = r.id !== "corridor";
      // top-left corner of the room as seen on screen
      const [cx, cy] = [r.x, r.y];
      const across = rotated ? r.h : r.w, down = rotated ? r.w : r.h;
      const [nx, ny] = big ? place(cx, cy, 0.3, 0.3 + 12 * u) : place(cx, cy, rotated ? across / 2 - 1.4 : 0.35, down / 2 + 4 * u);
      label(L.rooms, nx, ny, r.name, { class: "f-room-name", "font-size": 12 * u });
      if (isR) { const [tx, ty] = place(cx, cy, 0.3, 0.4 + 26 * u); label(L.rooms, tx, ty, "RESTRICTED", { class: "f-room-tag", "font-size": 9.5 * u }); }
    }
    for (const w of F.walls) el("line", { x1: w[0], y1: w[1], x2: w[2], y2: w[3], class: "f-wall" }, L.walls);
    for (const d of F.doors) el("line", { x1: d[0], y1: d[1], x2: d[2], y2: d[3], class: "f-door" }, L.walls);
    // scale bar (5 m) + watermark
    const sy = F.height + (rotated ? 0.75 : 1.0);
    el("line", { x1: 0, y1: sy, x2: 5, y2: sy }, L.scale);
    for (const x of [0, 1, 2, 3, 4, 5]) el("line", { x1: x, y1: sy - (x % 5 ? 0.12 : 0.22), x2: x, y2: sy }, L.scale);
    if (rotated) label(L.scale, 5.25, sy, "5 m", { "font-size": 10 * u, "text-anchor": "middle", "dominant-baseline": "hanging" });
    else label(L.scale, 5.3, sy + 3 * u, "5 m", { "font-size": 10 * u });
    // dynamic singletons
    L.truthTrail = el("polyline", { class: "f-trail-truth", points: "" }, L.trails);
    L.estTrail = el("polyline", { class: "f-trail-est", points: "" }, L.trails);
    L.wpPath = el("polyline", { class: "f-wp-path", points: "" }, L.wp);
    L.target = el("circle", { class: "f-target", r: 0.35, visibility: "hidden" }, L.wp);
    L.unc = el("circle", { class: "f-unc", r: 0, visibility: "hidden" }, L.est);
    L.errLine = el("line", { class: "f-errline", visibility: "hidden" }, L.est);
    L.estG = el("g", { visibility: "hidden" }, L.est);
    const er = (ui.present ? 10 : 8) * u;
    el("circle", { class: "f-est-dot", r: er }, L.estG);
    el("line", { class: "f-est-cross", x1: -er * 0.5, y1: 0, x2: er * 0.5, y2: 0 }, L.estG);
    el("line", { class: "f-est-cross", x1: 0, y1: -er * 0.5, x2: 0, y2: er * 0.5 }, L.estG);
    L.estLbl = el("text", { class: "f-est-label", x: er + 3 * u, y: -er - 1 * u, "font-size": (ui.present ? 13 : 11) * u }, L.estG);
    L.estLbl.textContent = "estimate";
    buildDevices();
    renderWaypoints();
  }

  const markers = new Map();
  const covs = new Map();
  const links = new Map();

  function buildDevices() {
    const u = unit;
    const R = Math.min(0.95, (ui.present ? 19 : 14) * u);
    for (const g of [L.devs, L.cov, L.links]) while (g.firstChild) g.removeChild(g.firstChild);
    markers.clear(); covs.clear(); links.clear();
    // Asset drawn last so it sits on top.
    const order = sim.cfg.devices.slice().sort((a, b) => (a.role === "asset") - (b.role === "asset"));
    for (const d of order) {
      const g = el("g", { class: "dev", tabindex: 0, role: "button", "data-id": d.id, "aria-label": `${d.name}, ${E.ROLE_LABELS[d.role]}` }, L.devs);
      el("circle", { class: "halo", r: R * 1.6 }, g);
      el("circle", { class: "ring", r: R }, g);
      const icon = el("use", { class: "icon", href: `#ic-${d.type}`, x: -R * 0.62, y: -R * 0.62, width: R * 1.24, height: R * 1.24 }, g);
      icon.setAttribute("style", "color: currentColor");
      if (E.isGatewayRole(d)) {
        el("circle", { class: "gw", cx: R * 0.78, cy: -R * 0.78, r: R * 0.42 }, g);
        const t = el("text", { class: "gw-t", x: R * 0.78, y: -R * 0.76, "font-size": R * 0.42 }, g); t.textContent = "GW";
      }
      el("line", { class: "slash", x1: -R * 0.7, y1: R * 0.7, x2: R * 0.7, y2: -R * 0.7, visibility: "hidden" }, g);
      const lbl = el("text", { class: "lbl", y: R + (ui.present ? 15 : 12) * u, "font-size": (ui.present ? 14 : 11.5) * u }, g);
      lbl.textContent = d.name;
      const sub = el("text", { class: "sub", y: R + (ui.present ? 30 : 24) * u, "font-size": (ui.present ? 12 : 10) * u }, g);
      markers.set(d.id, { g, sub, lbl, slash: g.querySelector(".slash"), R });
      bindDevice(g, d.id);
      if (E.scansAsAnchor(d)) {
        covs.set(d.id, el("circle", { class: "f-cov", r: 0 }, L.cov));
        links.set(d.id, el("line", { class: "f-link" }, L.links));
      }
    }
    updateDynamic(true);
  }

  // ------------------------------------------------------------------ floor plan (dynamic, every frame)
  function coverageRadius() {
    const a = sim.asset();
    return Math.min(30, E.rssiToDistance(-80, a ? a.txPower : -59, sim.cfg.env.pathLossExponent));
  }

  function updateDynamic() {
    const u = unit;
    const asset = sim.asset();
    const obs = sim.gatewayObservations();
    const obsBy = Object.fromEntries(obs.map((o) => [o.id, o]));
    const cr = coverageRadius();
    const running = sim.state === "running";
    svg.classList.toggle("paused", sim.state === "paused");
    svg.classList.toggle("stopped", sim.state === "stopped");
    for (const d of sim.cfg.devices) {
      const m = markers.get(d.id);
      if (!m) continue;
      const off = !d.active || !d.connected || (E.scansAsAnchor(d) && !d.ble) || (d.role === "asset" && !d.ble);
      m.g.setAttribute("transform", `translate(${d.x} ${d.y})${upright()}`);
      m.g.setAttribute("class", `dev role-${d.role}${off ? " off" : ""}${locked(d) ? " locked" : ""}`);
      m.g.style.display = d.role === "asset" && !ui.layers.truth ? "none" : "";
      m.slash.setAttribute("visibility", d.active && d.connected ? "hidden" : "visible");
      let sub = "";
      if (d.role === "asset") sub = d.ble && d.active ? "advertising" : "not advertising";
      else if (d.role === "inactive") sub = "inactive";
      else if (!d.active) sub = "powered off";
      else if (!d.connected) sub = "disconnected";
      else if (E.scansAsAnchor(d) && !d.ble) sub = "BLE off";
      else if (E.scansAsAnchor(d)) sub = obsBy[d.id] ? `${Math.round(obsBy[d.id].rssi)} dBm` : (sim.t > 0 ? "no signal" : "anchor");
      else sub = "gateway";
      if (m.sub.textContent !== sub) m.sub.textContent = sub;
      if (m.lbl.textContent !== d.name) m.lbl.textContent = d.name;
      const cov = covs.get(d.id);
      if (cov) {
        const show = ui.layers.coverage && E.scansAsAnchor(d) && d.active;
        cov.setAttribute("visibility", show ? "visible" : "hidden");
        cov.setAttribute("cx", d.x); cov.setAttribute("cy", d.y); cov.setAttribute("r", cr);
        cov.setAttribute("class", "f-cov" + (E.anchorOnline(d) ? "" : " off"));
      }
      const ln = links.get(d.id);
      if (ln) {
        const o = obsBy[d.id];
        const outcome = ui.lastOutcome[d.id];
        let cls = null;
        if (asset && E.anchorOnline(d) && sim.t > 0 && asset.active && asset.ble) {
          if (o) cls = "ok";
          else if (outcome === "unforwarded") cls = "unfwd";
          else if (outcome === "lost") cls = "lost";
        }
        if (!cls || !asset) { ln.setAttribute("visibility", "hidden"); continue; }
        ln.setAttribute("visibility", "visible");
        ln.setAttribute("x1", asset.x); ln.setAttribute("y1", asset.y); ln.setAttribute("x2", d.x); ln.setAttribute("y2", d.y);
        ln.setAttribute("class", "f-link" + (cls === "ok" ? "" : ` ${cls === "lost" ? "lost" : "unfwd"}`));
        if (cls === "ok") {
          const s = Math.max(0, Math.min(1, (o.rssi + 100) / 50));
          ln.setAttribute("stroke-width", (0.035 + 0.1 * s).toFixed(3));
          ln.setAttribute("opacity", (0.3 + 0.65 * s).toFixed(2));
        } else { ln.setAttribute("stroke-width", 0.05); ln.removeAttribute("opacity"); }
      }
    }
    // estimate
    const est = sim.estimate;
    const showEst = ui.layers.estimate && est && est.ok && est.delivered;
    L.estG.setAttribute("visibility", showEst ? "visible" : "hidden");
    L.unc.setAttribute("visibility", showEst && est.uncertainty ? "visible" : "hidden");
    L.errLine.setAttribute("visibility", showEst && ui.layers.truth && asset ? "visible" : "hidden");
    if (showEst) {
      L.estG.setAttribute("transform", `translate(${est.x} ${est.y})${upright()}`);
      L.estLbl.setAttribute("visibility", asset && E.dist(asset.x, asset.y, est.x, est.y) < 2 ? "hidden" : "visible");
      if (est.uncertainty) { L.unc.setAttribute("cx", est.x); L.unc.setAttribute("cy", est.y); L.unc.setAttribute("r", Math.min(5, est.uncertainty)); }
      if (asset) { L.errLine.setAttribute("x1", asset.x); L.errLine.setAttribute("y1", asset.y); L.errLine.setAttribute("x2", est.x); L.errLine.setAttribute("y2", est.y); }
    }
    // tap target
    const tg = sim.motion.mode === "target" && ui.target;
    L.target.setAttribute("visibility", tg ? "visible" : "hidden");
    if (tg) { L.target.setAttribute("cx", ui.target[0]); L.target.setAttribute("cy", ui.target[1]); }
    // spotlight anchors (guided demo)
    while (L.spot.firstChild) L.spot.removeChild(L.spot.firstChild);
    if (ui.spotAnchors) for (const d of sim.cfg.devices.filter(E.scansAsAnchor)) el("circle", { class: "spot", cx: d.x, cy: d.y, r: Math.min(1.4, 26 * u) }, L.spot);
    void running;
  }

  const TRAIL_MS = 25000; // floor trails show the last 25 s; charts keep 60 s
  function updateTrails() {
    const t0 = sim.t - TRAIL_MS;
    const on = ui.layers.trails;
    const tr = on && ui.layers.truth ? sim.hist.truth.filter((p) => p[0] >= t0).map((p) => `${p[1].toFixed(2)},${p[2].toFixed(2)}`).join(" ") : "";
    const es = on && ui.layers.estimate ? sim.hist.est.filter((p) => p[0] >= t0).map((p) => `${p[1].toFixed(2)},${p[2].toFixed(2)}`).join(" ") : "";
    L.truthTrail.setAttribute("points", tr);
    L.estTrail.setAttribute("points", es);
  }

  function renderWaypoints() {
    const g = L.wp;
    $$(".f-wp, .f-wp-n", g).forEach((n) => n.remove());
    const u = unit;
    L.wpPath.setAttribute("points", ui.waypoints.map((p) => p.join(",")).join(" "));
    ui.waypoints.forEach((p, i) => {
      el("circle", { class: "f-wp", cx: p[0], cy: p[1], r: 8 * u }, g);
      label(g, p[0], p[1], i + 1, { class: "f-wp-n", "font-size": 9 * u });
    });
    $("#wpCount").textContent = `${ui.waypoints.length} point${ui.waypoints.length === 1 ? "" : "s"}`;
    $("#btnWpRun").disabled = ui.waypoints.length === 0;
  }

  function spawnPulse() {
    const a = sim.asset();
    if (!a || !a.active || !a.ble || L.pulses.childNodes.length > 4) return;
    const c = el("circle", { class: "pulse", cx: a.x, cy: a.y, r: Math.min(7, coverageRadius() * 0.7) }, L.pulses);
    setTimeout(() => c.remove(), 1800);
  }

  function flashAnchor(id) {
    const m = markers.get(id);
    if (!m) return;
    m.g.classList.remove("hit");
    void m.g.getBBox; // restart animation
    requestAnimationFrame(() => m.g.classList.add("hit"));
    setTimeout(() => m.g.classList.remove("hit"), 520);
  }

  // ------------------------------------------------------------------ pointer interaction
  function svgPoint(evt) {
    const pt = svg.createSVGPoint();
    pt.x = evt.clientX; pt.y = evt.clientY;
    const p = pt.matrixTransform(L.root.getScreenCTM().inverse());
    return [p.x, p.y];
  }
  function inFloor(p) { return p[0] >= 0 && p[0] <= E.FLOOR.width && p[1] >= 0 && p[1] <= E.FLOOR.height; }
  function locked(d) { return d.role !== "asset" && sim.state === "running" && !ui.allowAnchorMove; }

  let drag = null;
  let lockToastAt = 0;
  function bindDevice(g, id) {
    g.addEventListener("pointerdown", (e) => {
      e.stopPropagation();
      guideInterrupt();
      g.setPointerCapture(e.pointerId);
      drag = { id, sx: e.clientX, sy: e.clientY, moved: false };
    });
    g.addEventListener("pointermove", (e) => {
      if (!drag || drag.id !== id) return;
      if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return;
      const d = sim.device(id);
      if (locked(d)) {
        if (Date.now() - lockToastAt > 2500) { lockToastAt = Date.now(); toast("Anchors stay fixed while running. Pause, or enable anchor repositioning in Environment."); }
        return;
      }
      drag.moved = true;
      const p = svgPoint(e);
      sim.placeDevice(id, p[0], p[1]);
      if (d.role === "asset") { sim.stopMotion(); ui.target = null; }
      hidePop();
    });
    g.addEventListener("pointerup", (e) => {
      if (!drag || drag.id !== id) return;
      const moved = drag.moved;
      drag = null;
      e.stopPropagation();
      if (!moved) { openPop(id); return; }
      const d = sim.device(id);
      syncDeviceFields(id);
      if (d.role !== "asset") configChanged(false, `${d.name} moved to ${fmt1(d.x)}, ${fmt1(d.y)} m`);
    });
    g.addEventListener("keydown", (e) => {
      const d = sim.device(id);
      const step = e.shiftKey ? 1 : 0.2;
      const dirs = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
      if (dirs[e.key]) {
        e.preventDefault();
        if (locked(d)) { toast("Anchors stay fixed while running."); return; }
        sim.placeDevice(id, d.x + dirs[e.key][0], d.y + dirs[e.key][1]);
        if (d.role === "asset") sim.stopMotion();
        syncDeviceFields(id);
        if (d.role !== "asset") configChanged(false);
      } else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openPop(id); }
      else if (e.key === "Escape") hidePop();
    });
  }

  let bgDown = null;
  svg.addEventListener("pointerdown", (e) => { bgDown = { x: e.clientX, y: e.clientY }; guideInterrupt(); });
  svg.addEventListener("pointerup", (e) => {
    if (!bgDown) return;
    const tap = Math.hypot(e.clientX - bgDown.x, e.clientY - bgDown.y) < 6;
    bgDown = null;
    if (!tap) return;
    hidePop();
    const p = svgPoint(e);
    if (!inFloor(p)) return;
    if (ui.move === "tap") {
      if (!sim.asset()) return;
      ui.target = E.clampToFloor(E.FLOOR, p[0], p[1]);
      sim.moveTo(p[0], p[1]);
      if (sim.state !== "running") toast("Target set. The asset walks there while the simulation runs.");
    } else if (ui.move === "waypoints") {
      ui.waypoints.push(E.clampToFloor(E.FLOOR, p[0], p[1]).map((v) => +v.toFixed(2)));
      renderWaypoints();
    }
  });

  // ------------------------------------------------------------------ popover (quick role reassignment)
  const pop = $("#pop");
  let popId = null;
  function openPop(id) {
    const d = sim.device(id);
    if (!d) return;
    popId = id;
    const roles = [["asset", "Moving asset"], ["anchor", "Fixed anchor"], ["gateway", "Gateway + anchor"], ["inactive", "Inactive"]];
    pop.innerHTML = `<h4><span>${esc(d.name)}</span><span class="pill pill--info">${esc(TYPE_LABEL[d.type] || d.type)}</span></h4>
      <div class="roles">${roles.map(([r, l]) => `<button data-role="${r}" aria-pressed="${d.role === r}">${l}</button>`).join("")}</div>
      <div class="switches" style="margin-bottom:8px">
        <label class="sw"><input type="checkbox" data-pk="connected" ${d.connected ? "checked" : ""}>Connected</label>
        <label class="sw"><input type="checkbox" data-pk="ble" ${d.ble ? "checked" : ""}>Bluetooth</label>
      </div>
      <div class="row"><button class="btn btn--sm" data-act="edit">Edit details</button><button class="btn btn--sm btn--ghost" data-act="close">Close</button></div>`;
    pop.hidden = false;
    positionPop();
    pop.querySelector("button[aria-pressed='true']") ? pop.querySelector("button[aria-pressed='true']").focus() : null;
  }
  function positionPop() {
    if (pop.hidden || !popId) return;
    const d = sim.device(popId);
    if (!d) return hidePop();
    const pt = svg.createSVGPoint(); pt.x = d.x; pt.y = d.y;
    const s = pt.matrixTransform(L.root.getScreenCTM());
    const wr = $("#floorWrap").getBoundingClientRect();
    let x = s.x - wr.left + 18, y = s.y - wr.top - 20;
    if (x + pop.offsetWidth > wr.width - 6) x = s.x - wr.left - pop.offsetWidth - 18;
    x = Math.max(6, x);
    y = Math.max(6, Math.min(y, wr.height - pop.offsetHeight - 6));
    pop.style.left = x + "px"; pop.style.top = y + "px";
  }
  function hidePop() { pop.hidden = true; popId = null; }
  pop.addEventListener("pointerdown", (e) => e.stopPropagation());
  pop.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || !popId) return;
    if (b.dataset.role) { setRole(popId, b.dataset.role); openPop(popId); }
    else if (b.dataset.act === "edit") { const id = popId; hidePop(); ui.expanded.add(id); setTab("devices"); renderDevices(); const c = $(`.dcard[data-id="${id}"]`); if (c) c.scrollIntoView({ block: "nearest" }); }
    else if (b.dataset.act === "close") hidePop();
  });
  pop.addEventListener("change", (e) => {
    const k = e.target.dataset.pk;
    if (!k || !popId) return;
    const d = sim.device(popId);
    d[k] = e.target.checked;
    configChanged(true, `${d.name}: ${k === "ble" ? "Bluetooth" : "connection"} ${e.target.checked ? "on" : "off"}`);
  });

  // ------------------------------------------------------------------ configuration changes
  function setRole(id, role) {
    const d = sim.device(id);
    const changes = E.assignRole(sim.cfg, id, role);
    sim.setConfig(sim.cfg);
    if (role === "asset") { sim.stopMotion(); ui.target = null; }
    let msg = `${d.name} → ${E.ROLE_LABELS[role]}`;
    if (changes.length) msg += ` · ${changes.map((c) => `${deviceName(c.id)} → ${E.ROLE_LABELS[c.role]}`).join(", ")}`;
    configChanged(true, msg);
  }

  let retrainTimer = null;
  function needsModels() {
    const env = sim.cfg.env;
    return env.compareAll || env.algorithm === "knn" || env.algorithm === "rf";
  }
  function configChanged(structural, message) {
    if (structural) { buildDevices(); renderDevices(); }
    if (message) toast(message);
    renderIssues();
    renderPipeline();
    renderModel();
    if (sim.cfg.env.autoRetrain && needsModels() && !sim.modelCompatible()) {
      clearTimeout(retrainTimer);
      retrainTimer = setTimeout(() => train(), 450);
    }
  }

  // ------------------------------------------------------------------ model training (web worker, sync fallback)
  let worker = null, jobId = 0;
  try {
    worker = new Worker("worker.js");
    worker.onmessage = (e) => onTrained(e.data);
    worker.onerror = () => { worker = null; };
  } catch (err) { worker = null; }

  function train() {
    if (ui.training) { ui.trainPending = true; return; }
    ui.training = true; ui.trainError = null;
    renderModel(); renderPipeline();
    const version = (sim.models ? sim.models.version : 0) + 1;
    const cfg = E.cloneConfig(sim.cfg);
    jobId += 1;
    const id = jobId;
    if (worker) worker.postMessage({ id, cfg, version });
    else setTimeout(() => { try { onTrained({ id, models: E.trainModels(cfg, E.FLOOR, version) }); } catch (err) { onTrained({ id, error: String(err) }); } }, 30);
  }

  function onTrained(msg) {
    ui.training = false;
    if (msg.error) { ui.trainError = msg.error; toast(`Training failed: ${msg.error}`, "alert"); }
    else {
      sim.models = msg.models;
      sim.modelVersion = msg.models.version;
      for (const k of ["knn", "rf"]) sim.algStats[k] = { n: 0, sum: 0, errs: [] };
      const ok = sim.modelCompatible();
      toast(`Simulation model v${msg.models.version} trained on ${msg.models.samples.toLocaleString()} synthetic samples in ${Math.round(msg.models.surveyMs + msg.models.trainMs)} ms` + (ok ? "" : " (config changed meanwhile)"));
    }
    renderModel(); renderPipeline();
    if (ui.trainPending || (sim.cfg.env.autoRetrain && needsModels() && !sim.modelCompatible())) { ui.trainPending = false; train(); }
  }

  // ------------------------------------------------------------------ lifecycle
  function validate() { return E.validateConfig(sim.cfg); }

  function start() {
    const v = validate();
    renderIssues(v);
    if (!v.ok) {
      const box = $("#issues");
      box.classList.remove("shake"); void box.offsetWidth; box.classList.add("shake");
      toast("Fix the configuration errors before starting.", "alert");
      return false;
    }
    if (ui.freshRun) {
      const speed = sim.motion.speed;
      const models = sim.models;
      sim.reset();
      sim.models = models;
      sim.setSpeed(speed);
      sim.timeline = scenario.timeline;
      ui.freshRun = false; ui.lastOutcome = {};
    }
    if (needsModels() && !sim.modelCompatible() && !ui.training) train();
    sim.state = "running";
    if (!ui.scenarioStarted) {
      ui.scenarioStarted = true;
      if (scenario.route && sim.motion.mode === "idle") { setMove("route"); ui.route = scenario.route; $("#routeSel").value = ui.route; followRoute(); }
    } else if (ui.move === "route" && sim.motion.mode === "idle") followRoute();
    renderRun();
    return true;
  }
  function pause() { sim.state = "paused"; renderRun(); }
  function resume() { sim.state = "running"; renderRun(); }
  function stop() {
    sim.state = "stopped"; sim.stopMotion(); ui.target = null; ui.freshRun = true; ui.scenarioStarted = false;
    renderRun(); toast("Stopped. Start begins a fresh run with the current configuration.");
  }
  function reset() {
    loadScenario(scenarioId, { silent: true });
    toast(`Reset to scenario ${scenarioId}: ${E.SCENARIOS[scenarioId - 1].title}`);
  }

  function loadScenario(id, opts) {
    opts = opts || {};
    const wasRunning = sim.state === "running";
    scenarioId = id;
    scenario = E.scenarioConfig(id);
    const models = sim.models;
    sim.setConfig(scenario.cfg);
    sim.reset();
    sim.models = models;
    sim.setSpeed(+$("#assetSpeed").value);
    sim.timeline = scenario.timeline;
    ui.freshRun = false; ui.scenarioStarted = false; ui.waypoints = []; ui.target = null; ui.lastOutcome = {};
    sim.cfg.devices.forEach((d) => colorFor(d.id));
    ui.route = scenario.route || ui.route;
    $("#routeSel").value = ui.route;
    setMove(scenario.route ? "route" : "drag", true);
    buildFloor();
    renderScenarios(); renderDevices(); renderEnv(); renderIssues(); renderPipeline(); renderModel(); renderRun();
    if (id === 7) setTab("devices");
    if (sim.cfg.env.autoRetrain && needsModels() && !sim.modelCompatible()) train();
    if ((wasRunning || opts.autostart) && !opts.silent) start();
  }

  function followRoute() {
    const r = E.ROUTES[ui.route];
    if (r) sim.followRoute(r.points, true);
    ui.target = null;
  }

  function setMove(m, quiet) {
    ui.move = m;
    $$("#moveMode button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.m === m)));
    $("#routeGroup").hidden = m !== "route";
    $("#wpGroup").hidden = m !== "waypoints";
    const hints = { drag: "Drag devices · tap a device for quick roles", tap: "Tap the floor to send the asset there", route: "The asset follows the selected route · tap a device for quick roles", waypoints: "Tap the floor to add waypoints, then Walk" };
    $("#floorHint").textContent = hints[m];
    if (!quiet && m !== "route" && sim.motion.mode === "route") sim.stopMotion();
    if (!quiet && m === "route" && sim.state === "running") followRoute();
  }

  function setTab(t) {
    ui.tab = t;
    $$(".tab").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === t)));
    $$("[data-pane]").forEach((p) => { p.hidden = p.dataset.pane !== t; });
  }

  function setLayer(k, v) {
    ui.layers[k] = v;
    renderLayers(); renderEnvLayers();
    updateDynamic(); updateTrails();
  }

  // ------------------------------------------------------------------ header / scenarios / issues
  function renderRun() {
    const s = sim.state;
    const st = $("#state");
    st.dataset.s = s;
    $("#stateText").textContent = s === "running" ? "Running" : s === "paused" ? "Paused" : "Stopped";
    const b = $("#btnRun");
    const [icon, label] = s === "running" ? ["pause", "Pause"] : s === "paused" ? ["play", "Resume"] : ["play", "Start"];
    b.innerHTML = `<svg><use href="#ic-${icon}"/></svg><span>${label}</span>`;
    b.setAttribute("aria-label", `${label} simulation`);
    $("#btnStop").disabled = s === "stopped";
    $(".flow").classList.toggle("flowing", s === "running");
  }

  function renderScenarios() {
    const host = $("#scenarios");
    $$(".chip", host).forEach((c) => c.remove());
    for (const sc of E.SCENARIOS) {
      const b = document.createElement("button");
      b.className = "chip"; b.setAttribute("aria-pressed", String(sc.id === scenarioId));
      b.innerHTML = `<b>${sc.id}</b>${esc(sc.title)}`;
      b.title = `Load scenario ${sc.id}: ${sc.title}`;
      b.addEventListener("click", () => { guideInterrupt(); loadScenario(sc.id); });
      host.appendChild(b);
    }
    $("#scenNote").textContent = `Scenario ${scenarioId} · ${scenario.note}`;
  }

  function renderIssues(v) {
    v = v || validate();
    const host = $("#issues");
    host.innerHTML = v.errors.map((m) => `<div class="issue issue--err">${esc(m)}</div>`).join("") +
      v.warnings.map((m) => `<div class="issue issue--warn">${esc(m)}</div>`).join("");
  }

  // ------------------------------------------------------------------ live panel
  function renderStats() {
    const m = sim.metrics();
    const est = m.estimate;
    const alg = E.ALGORITHMS[sim.cfg.env.algorithm];
    const unc = est && est.ok && est.uncertainty != null ? `±${fmt1(est.uncertainty)} m` : "—";
    const tiles = [
      ["Active devices", `${m.activeDevices}/${m.totalDevices}`, "powered on, with a role"],
      ["Anchors reporting", `${m.anchorsReporting}/${m.anchorsConfigured}`, `${m.anchorsOnline} online`],
      ["Signal availability", pct(m.availability), "anchors with fresh RSSI"],
      ["Packet loss", pct(m.packetLossRecent), `last 200 scans · ${m.packetLost} dropped, ${m.outOfRange} weak`],
      ["Inference latency", fmtMs(m.latencyMs), "measured in this browser"],
      ["Uncertainty", unc, est && est.ok && est.uncertaintyKind ? est.uncertaintyKind : `not reported by ${alg ? alg.label.toLowerCase() : "this method"}`],
      ["Predicted room", est && est.ok && est.room ? est.room.name : "—", m.truth && m.truth.room ? `actual: ${m.truth.room.name}` : ""],
      ["Geofence alerts", String(m.activeAlerts), `${m.totalAlerts} raised this run`, m.activeAlerts > 0],
    ];
    $("#stats").innerHTML = tiles.map(([k, v, s, alert]) =>
      `<div class="stat${alert ? " stat--alert" : ""}"><div class="stat-k">${esc(k)}</div><div class="stat-v">${esc(v)}</div><div class="stat-s">${esc(s)}</div></div>`).join("");
    $("#simClock").textContent = `t = ${(sim.t / 1000).toFixed(1)} s`;
  }

  function anchorStatus(d, o) {
    if (d.role === "inactive") return "inactive";
    if (!d.active) return "powered off";
    if (!d.connected) return "disconnected";
    if (!d.ble) return "BLE off";
    if (o) return null;
    if (ui.lastOutcome[d.id] === "unforwarded") return "not forwarded";
    if (sim.t === 0) return "idle";
    return "no packet";
  }

  function renderRssi() {
    const obs = Object.fromEntries(sim.gatewayObservations().map((o) => [o.id, o]));
    const anchors = sim.cfg.devices.filter(E.scansAsAnchor);
    if (!anchors.length) { $("#rssiList").innerHTML = `<div class="empty">No anchors configured.</div>`; return; }
    $("#rssiList").innerHTML = anchors.map((d) => {
      const o = obs[d.id];
      const status = anchorStatus(d, o);
      const w = o ? Math.max(3, Math.min(100, (o.rssi + 100) / 60 * 100)) : 0;
      const c = colorFor(d.id);
      return `<div class="rssi-row"><div class="rssi-name"><i style="background:${c}"></i><span>${esc(d.name)}</span></div>
        <div class="rssi-bar"><b style="width:${w}%;background:${c}"></b></div>
        <div class="rssi-val${status && status !== "idle" && status !== "inactive" ? " bad" : status ? " idle" : ""}">${o ? `${o.rssi.toFixed(1)}` : esc(status)}</div></div>`;
    }).join("");
  }

  function renderAlerts() {
    const al = sim.alerts.slice().reverse();
    $("#alertCount").textContent = `${sim.alerts.filter((a) => a.active).length} active · ${al.length} total`;
    $("#alerts").innerHTML = al.length ? al.map((a) => `<div class="alert${a.active ? " on" : ""}"><b>${a.active ? "ACTIVE" : "cleared"} · t=${(a.t / 1000).toFixed(1)} s</b><br>${esc(a.message)}${a.actualRoom ? `<br><span class="muted">Actual room at alert: ${esc(a.actualRoom)}${a.truePositive ? "" : " (false alarm)"}</span>` : ""}</div>`).join("")
      : `<div class="empty">No alerts. Restricted: ${esc((sim.cfg.restrictedRooms || []).map((id) => (E.FLOOR.rooms.find((r) => r.id === id) || {}).name).join(", ") || "none")}.</div>`;
  }

  function renderReadout() {
    const a = sim.asset();
    const room = a ? E.roomAt(E.FLOOR, a.x, a.y) : null;
    $("#rTruth").textContent = a ? xy(a) : "no asset";
    $("#rTruthRoom").textContent = a ? `${room ? room.name : "—"} · ${a.name}` : "Assign a Moving asset";
    const est = sim.estimate;
    const alg = E.ALGORITHMS[sim.cfg.env.algorithm].label;
    if (est && est.ok && est.delivered) {
      $("#rEst").textContent = xy(est);
      $("#rEstRoom").textContent = `${est.room ? est.room.name : "—"} · ${est.anchorsUsed} anchor${est.anchorsUsed === 1 ? "" : "s"}${est.degraded ? " · degraded" : ""}`;
      $("#rErr").textContent = `${fmt2(est.error)} m`;
    } else {
      $("#rEst").textContent = "—";
      $("#rEstRoom").textContent = sim.t === 0 ? "Start the simulation" : est && est.ok && !est.delivered ? "Gateway Wi-Fi off: not delivered" : (est ? est.reason : "waiting for observations");
      $("#rErr").textContent = "—";
    }
    $("#rAlg").textContent = alg;
    $("#rErrBox").classList.toggle("pos--warn", sim.inZone);
  }

  // ------------------------------------------------------------------ charts
  function renderCharts() {
    const t1 = Math.max(WINDOW_MS, sim.t), t0 = t1 - WINDOW_MS;
    const anchors = sim.cfg.devices.filter(E.scansAsAnchor);
    const rssiSeries = anchors.map((d) => ({ name: d.name, color: colorFor(d.id), points: sim.hist.rssi[d.id] || [] }));
    C.timePanels($("#cRssi"), [{ series: rssiSeries, yRange: [-100, -40], yFmt: (v, tip) => (tip ? `${v.toFixed(1)} dBm` : String(v)) }], { xRange: [t0, t1] });
    $("#legRssi").innerHTML = rssiSeries.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("");

    const errPts = sim.hist.err;
    const inWin = errPts.filter((p) => p[0] >= t0 && p[1] != null).map((p) => p[1]);
    const mean = inWin.length ? inWin.reduce((s, v) => s + v, 0) / inWin.length : null;
    const errSeries = [{ name: "error", color: ORANGE, points: errPts }];
    if (mean != null) errSeries.push({ name: "window mean", color: INK, dash: [5, 4], width: 1.5, points: [[t0, mean], [t1, mean]] });
    C.timePanels($("#cErr"), [{ series: errSeries, zero: true, yFmt: (v, tip) => (tip ? `${v.toFixed(2)} m` : String(v)) }], { xRange: [t0, t1] });
    $("#legErr").innerHTML = `<span><i style="background:${ORANGE}"></i>${esc(E.ALGORITHMS[sim.cfg.env.algorithm].label)}</span>` +
      (mean != null ? `<span><i style="background:${INK}"></i>window mean ${mean.toFixed(2)} m</span>` : "");

    const xyh = sim.hist.xy;
    const P = (i) => xyh.map((p) => [p[0], p[i]]);
    C.timePanels($("#cXy"), [
      { prefix: "x ", yLabel: "x", series: [{ name: "actual", color: INK, points: P(1) }, { name: "estimated", color: ORANGE, points: P(3) }], yRange: [0, E.FLOOR.width], yFmt: (v, tip) => (tip ? `${v.toFixed(2)} m` : String(v)) },
      { prefix: "y ", yLabel: "y", series: [{ name: "actual", color: INK, points: P(2) }, { name: "estimated", color: ORANGE, points: P(4) }], yRange: [0, E.FLOOR.height], yFmt: (v, tip) => (tip ? `${v.toFixed(2)} m` : String(v)) },
    ], { xRange: [t0, t1] });
    $("#legXy").innerHTML = `<span><i style="background:${INK}"></i>actual</span><span><i style="background:${ORANGE}"></i>estimated</span>`;

    const sum = sim.algorithmSummary();
    const env = sim.cfg.env;
    const rows = Object.entries(E.ALGORITHMS).map(([k, a]) => {
      const s = sum[k];
      const r = sim.compare[k];
      let reason = !env.compareAll && k !== env.algorithm ? "enable compare mode" : r && !r.ok ? r.reason : "no data yet";
      if (reason && reason.length > 26) reason = reason.startsWith("model incompatible") ? "model incompatible" : reason.slice(0, 26) + "…";
      return {
        label: a.label.replace(" fingerprinting", "").replace("RSSI ", ""), tag: a.family === "ml" ? "sim-trained ML" : "traditional",
        value: s.mean, p90: s.p90, n: s.n, color: k === env.algorithm ? INK : (a.family === "ml" ? "#f3a27a" : "#9db8d9"),
        strong: k === env.algorithm, reason,
      };
    });
    C.bars($("#cAlg"), rows, { empty: "Run the simulation to score algorithms" });
    $("#legAlg").innerHTML = `<span><i style="background:${INK}"></i>selected</span><span><i style="background:#9db8d9"></i>traditional</span><span><i style="background:#f3a27a"></i>simulation-trained ML</span><span class="muted">tick = p90 · this run only</span>`;
  }

  // ------------------------------------------------------------------ architecture / pipeline
  function renderPipeline() {
    const a = E.architecture(sim.cfg);
    const obs = Object.fromEntries(sim.gatewayObservations().map((o) => [o.id, o]));
    const est = sim.estimate;
    const env = sim.cfg.env;
    const ml = E.ALGORITHMS[env.algorithm].family === "ml";
    const forwarding = a.anchors.filter((x) => x.forwards).length;
    const ic = (t) => `<svg><use href="#ic-${t}"/></svg>`;
    const asset = sim.asset();
    const assetNode = a.asset
      ? `<div class="node node--asset"><div class="node-k">Moving asset</div><div class="node-n">${ic(a.asset.type)}<span>${esc(a.asset.name)}</span></div>
         <div class="node-s">${a.asset.broadcasting ? `BLE advertising · ${asset.txPower} dBm @ 1 m` : "not advertising"}</div></div>`
      : `<div class="node"><div class="node-k">Moving asset</div><div class="node-n"><span>none assigned</span></div></div>`;
    const anchorsNode = `<div class="node"><div class="node-k">Anchors · BLE scanners</div><ul>${a.anchors.length ? a.anchors.map((x) => {
      const o = obs[x.id];
      const dot = !x.online ? "off" : !x.forwards ? "warn" : o ? "" : "warn";
      return `<li><i class="dot ${dot}"></i><span>${esc(x.name)}${x.gateway ? " (GW)" : ""}</span><em>${o ? `${Math.round(o.rssi)} dBm` : x.online ? (x.forwards ? "—" : "no uplink") : "offline"}</em></li>`;
    }).join("") : "<li><span>none</span></li>"}</ul></div>`;
    const gwNode = a.gateway
      ? `<div class="node node--gw"><div class="node-k">Gateway / edge</div><div class="node-n">${ic(a.gateway.type)}<span>${esc(a.gateway.name)}</span></div>
         <div class="node-s">${Object.keys(obs).length} fresh observation${Object.keys(obs).length === 1 ? "" : "s"}${a.gateway.alsoAnchor ? " · also scans" : ""}${a.gateway.uplink ? "" : " · Wi-Fi off"}</div></div>`
      : `<div class="node"><div class="node-k">Gateway / edge</div><div class="node-n"><span>none assigned</span></div></div>`;
    let modelLine = "no training needed";
    if (ml) modelLine = ui.training ? "training…" : sim.modelCompatible() ? `sim-trained model v${sim.models.version}` : "model incompatible: retrain";
    const engNode = `<div class="node node--ml"><div class="node-k">Localisation engine</div><div class="node-n">${ic("engine")}<span>${esc(E.ALGORITHMS[env.algorithm].label)}</span></div>
      <div class="node-s">${esc(modelLine)}${est && est.computeMs != null ? ` · ${fmtMs(est.computeMs)}` : ""}</div></div>`;
    const dashNode = `<div class="node"><div class="node-k">Monitoring dashboard</div><div class="node-n">${ic("screen")}<span>${est && est.ok && est.delivered ? esc(est.room ? est.room.name : "—") : "waiting"}</span></div>
      <div class="node-s">${est && est.ok && est.delivered ? `error ${fmt2(est.error)} m${sim.inZone ? " · ALERT" : ""}` : "no estimate delivered"}</div></div>`;
    const link = (label, dead, cls) => `<div class="link ${cls || ""}${dead ? " dead" : ""}"><i class="pk"></i><i class="pk"></i><i class="pk"></i><small>${label}</small></div>`;
    $("#flow").innerHTML = assetNode + link("BLE adverts", !(a.asset && a.asset.broadcasting)) + anchorsNode +
      link("RSSI via Wi-Fi", forwarding === 0 || !a.gateway, "link--gw") + gwNode + link("RSSI vector", !a.gateway, "link--gw") + engNode +
      link("estimate", !(a.gateway && a.gateway.uplink), "link--ml") + dashNode;
    $("#flow").classList.toggle("flowing", sim.state === "running");
  }

  // ------------------------------------------------------------------ devices pane
  function renderDevices() {
    const active = document.activeElement;
    const focusKey = active && active.closest && active.closest(".dcard") ? [active.closest(".dcard").dataset.id, active.dataset.k || active.dataset.q || active.dataset.act] : null;
    const host = $("#devs");
    host.innerHTML = sim.cfg.devices.map((d) => {
      const open = ui.expanded.has(d.id);
      const status = !d.active ? ["off", "powered off"] : !d.connected ? ["err", "disconnected"] : !d.ble ? ["warn", "BLE off"] : ["", "online"];
      const q = (role, label) => `<button data-q="${role}" aria-pressed="${d.role === role}" title="${E.ROLE_LABELS[role]}">${label}</button>`;
      const sw = (k, label) => `<label class="sw"><input type="checkbox" data-k="${k}" ${d[k] ? "checked" : ""}>${label}</label>`;
      const rng = (k, label, min, max, step, unitS) => `<label class="field"><span>${label}</span><span class="rv"><input type="range" data-k="${k}" min="${min}" max="${max}" step="${step}" value="${d[k]}"><output>${d[k]} ${unitS}</output></span></label>`;
      return `<div class="dcard role-${d.role}" data-id="${d.id}">
        <div class="dcard-h" data-act="toggle" role="button" tabindex="0" aria-expanded="${open}">
          <div class="dcard-ic"><svg><use href="#ic-${d.type}"/></svg></div>
          <div class="dcard-t"><div class="dcard-n">${esc(d.name)}</div><div class="dcard-r"><i class="dot ${status[0]}"></i>${esc(E.ROLE_LABELS[d.role])} · ${status[1]} · <span class="mono">${esc(d.id)}</span></div></div>
          <span class="muted" aria-hidden="true">${open ? "▴" : "▾"}</span>
        </div>
        <div class="quick">${q("asset", "Asset")}${q("anchor", "Anchor")}${q("gateway", "Gateway")}${q("inactive", "Off")}</div>
        ${open ? `<div class="dcard-b">
          <label class="field"><span>Name</span><input type="text" data-k="name" value="${esc(d.name)}" maxlength="28"></label>
          <label class="field"><span>Device type</span><select data-k="type">${Object.entries(TYPE_LABEL).map(([k, l]) => `<option value="${k}" ${d.type === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
          <label class="field"><span>Role</span><select data-k="role">${E.ROLES.map((r) => `<option value="${r}" ${d.role === r ? "selected" : ""}>${E.ROLE_LABELS[r]}</option>`).join("")}</select></label>
          <div class="field"><span>Position (m)</span><span class="pair"><input type="number" data-k="x" step="0.1" min="0" max="${E.FLOOR.width}" value="${d.x.toFixed(1)}" aria-label="X coordinate"><input type="number" data-k="y" step="0.1" min="0" max="${E.FLOOR.height}" value="${d.y.toFixed(1)}" aria-label="Y coordinate"></span></div>
          <div class="switches">${sw("active", "Powered on")}${sw("connected", "Connected")}${sw("ble", "Bluetooth")}${sw("wifi", "Wi-Fi")}</div>
          ${rng("txPower", "Tx power @1 m", -80, -40, 1, "dBm")}
          ${rng("noise", "Signal noise σ", 0, 10, 0.5, "dB")}
          <label class="field"><span>Scan interval</span><select data-k="scanMs">${[100, 200, 400, 800, 1000, 2000].map((v) => `<option value="${v}" ${d.scanMs === v ? "selected" : ""}>${v} ms</option>`).join("")}</select></label>
          <div><button class="btn btn--sm btn--ghost" data-act="remove" ${sim.cfg.devices.length <= 1 ? "disabled" : ""}>Remove device</button></div>
        </div>` : ""}
      </div>`;
    }).join("");
    if (focusKey) {
      const card = $(`.dcard[data-id="${focusKey[0]}"]`);
      const t = card && (card.querySelector(`[data-k="${focusKey[1]}"]`) || card.querySelector(`[data-q="${focusKey[1]}"]`) || card.querySelector(`[data-act="${focusKey[1]}"]`));
      if (t) t.focus();
    }
  }

  function syncDeviceFields(id) {
    const d = sim.device(id);
    const card = $(`.dcard[data-id="${id}"]`);
    if (!d || !card) return;
    for (const k of ["x", "y"]) {
      const inp = card.querySelector(`[data-k="${k}"]`);
      if (inp && document.activeElement !== inp) inp.value = d[k].toFixed(1);
    }
  }

  const devs = $("#devs");
  devs.addEventListener("click", (e) => {
    const card = e.target.closest(".dcard");
    if (!card) return;
    const id = card.dataset.id;
    const q = e.target.closest("[data-q]");
    if (q) { setRole(id, q.dataset.q); return; }
    const act = e.target.closest("[data-act]");
    if (!act) return;
    if (act.dataset.act === "toggle") { ui.expanded.has(id) ? ui.expanded.delete(id) : ui.expanded.add(id); renderDevices(); }
    else if (act.dataset.act === "remove") {
      const d = sim.device(id);
      sim.cfg.devices = sim.cfg.devices.filter((x) => x.id !== id);
      sim.setConfig(sim.cfg);
      configChanged(true, `${d.name} removed`);
    }
  });
  devs.addEventListener("keydown", (e) => {
    const h = e.target.closest("[data-act='toggle']");
    if (h && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); h.click(); }
  });
  devs.addEventListener("input", (e) => {
    const card = e.target.closest(".dcard");
    const k = e.target.dataset.k;
    if (!card || !k) return;
    const d = sim.device(card.dataset.id);
    if (k === "name") {
      d.name = e.target.value.slice(0, 28);
      const n = card.querySelector(".dcard-n"); if (n) n.textContent = d.name || "(unnamed)";
      renderIssues(); renderPipeline();
    } else if (k === "txPower" || k === "noise") {
      d[k] = +e.target.value;
      e.target.nextElementSibling.textContent = `${d[k]} ${k === "txPower" ? "dBm" : "dB"}`;
    }
  });
  devs.addEventListener("change", (e) => {
    const card = e.target.closest(".dcard");
    const k = e.target.dataset.k;
    if (!card || !k) return;
    const d = sim.device(card.dataset.id);
    if (k === "role") { setRole(d.id, e.target.value); return; }
    if (k === "type") { d.type = e.target.value; configChanged(true, `${d.name} is now a ${TYPE_LABEL[d.type]}`); return; }
    if (k === "x" || k === "y") {
      const v = parseFloat(e.target.value);
      if (!isFinite(v)) { e.target.value = d[k].toFixed(1); return; }
      const nx = k === "x" ? v : d.x, ny = k === "y" ? v : d.y;
      if (nx < 0 || nx > E.FLOOR.width || ny < 0 || ny > E.FLOOR.height) toast(`Position clamped to the floor (0–${E.FLOOR.width} × 0–${E.FLOOR.height} m).`);
      sim.placeDevice(d.id, nx, ny);
      e.target.value = d[k].toFixed(1);
      if (d.role === "asset") sim.stopMotion();
      configChanged(false);
      return;
    }
    if (["active", "connected", "ble", "wifi"].includes(k)) {
      d[k] = e.target.checked;
      const label = { active: "power", connected: "connection", ble: "Bluetooth", wifi: "Wi-Fi" }[k];
      configChanged(true, `${d.name}: ${label} ${d[k] ? "on" : "off"}`);
      return;
    }
    if (k === "scanMs") { d.scanMs = +e.target.value; configChanged(false); return; }
    if (k === "txPower" || k === "noise") { d[k] = +e.target.value; configChanged(false); }
  });

  let addCount = 0;
  $("#btnAdd").addEventListener("click", () => {
    const type = $("#addType").value;
    addCount += 1;
    const sameType = sim.cfg.devices.filter((d) => d.type === type).length;
    const base = TYPE_LABEL[type];
    let name = `${base} ${sameType + 1}`;
    while (sim.cfg.devices.some((d) => d.name === name)) name += "'";
    const id = `${type.slice(0, 2)}x${Date.now().toString(36)}${addCount}`;
    const spots = [[12, 13], [21, 3], [5, 1.2], [12, 7], [19, 12.6], [1.2, 7]];
    const p = spots[(sim.cfg.devices.length + addCount) % spots.length];
    sim.cfg.devices.push(E.device(id, name, type, "anchor", p[0], p[1]));
    colorFor(id);
    sim.setConfig(sim.cfg);
    ui.expanded.add(id);
    configChanged(true, `${name} added as a Fixed anchor`);
  });

  // ------------------------------------------------------------------ environment pane
  function renderEnv() {
    const env = sim.cfg.env;
    const sw = (k, label, checked) => `<label class="sw"><input type="checkbox" data-e="${k}" ${checked ? "checked" : ""}>${label}</label>`;
    const rng = (k, label, min, max, step, val, fmt) => `<label class="field"><span>${label}</span><span class="rv"><input type="range" data-e="${k}" min="${min}" max="${max}" step="${step}" value="${val}"><output data-o="${k}">${fmt(val)}</output></span></label>`;
    $("#envPane").innerHTML = `
      <div class="sec"><div class="sec-h">Localisation</div>
        <label class="field"><span>Algorithm</span><select data-e="algorithm">${Object.entries(E.ALGORITHMS).map(([k, a]) => `<option value="${k}" ${env.algorithm === k ? "selected" : ""}>${a.label}${a.family === "ml" ? " (sim-trained)" : ""}</option>`).join("")}</select></label>
        <div class="switches" style="margin-top:8px">${sw("compareAll", "Compare all algorithms", env.compareAll)}${sw("smoothing", "Temporal smoothing", env.smoothing)}</div>
      </div>
      <div class="sec"><div class="sec-h">Simulation model</div><div class="model" id="modelCard"></div></div>
      <div class="sec"><div class="sec-h">Radio environment <small>log-distance path loss</small></div>
        <div class="switches" style="margin-bottom:8px">${sw("noiseEnabled", "Signal noise", env.noiseEnabled)}${sw("wallsEnabled", "Wall interference", env.wallsEnabled)}${sw("packetLossEnabled", "Packet loss", env.packetLossEnabled)}</div>
        <div style="display:grid;gap:7px">
        ${rng("pathLossExponent", "Path-loss n", 1.6, 4, 0.1, env.pathLossExponent, (v) => (+v).toFixed(1))}
        ${rng("wallLossDb", "Loss per wall", 0, 15, 0.5, env.wallLossDb, (v) => `${v} dB`)}
        ${rng("envNoiseDb", "Extra noise σ", 0, 10, 0.5, env.envNoiseDb, (v) => `${v} dB`)}
        ${rng("packetLossRate", "Loss rate", 0, 0.6, 0.01, env.packetLossRate, (v) => `${Math.round(v * 100)} %`)}
        <label class="field"><span>Random seed</span><span class="pair"><input type="number" data-e="seed" value="${env.seed}" step="1" aria-label="Random seed"><button class="btn btn--sm" data-act="reseed">Apply &amp; restart</button></span></label>
        </div>
        <p class="note">RSSI = P<sub>1m</sub> − 10·n·log<sub>10</sub>(d) − walls × loss + noise. The same seed reproduces the same run for the same actions.</p>
      </div>
      <div class="sec"><div class="sec-h">Restricted zones</div><div class="switches">${E.FLOOR.rooms.map((r) => `<label class="sw"><input type="checkbox" data-zone="${r.id}" ${(sim.cfg.restrictedRooms || []).includes(r.id) ? "checked" : ""}>${esc(r.name)}</label>`).join("")}</div></div>
      <div class="sec"><div class="sec-h">Floor layers</div><div class="switches" id="envLayers"></div>
        <div class="switches" style="margin-top:6px">${`<label class="sw"><input type="checkbox" data-ui="allowAnchorMove" ${ui.allowAnchorMove ? "checked" : ""}>Allow anchor repositioning while running</label>`}</div>
      </div>`;
    renderEnvLayers();
    renderModel();
  }

  function renderEnvLayers() {
    const host = $("#envLayers");
    if (!host) return;
    const names = { coverage: "Signal coverage", truth: "Ground truth", estimate: "Estimated position", trails: "Movement history" };
    host.innerHTML = Object.entries(names).map(([k, l]) => `<label class="sw"><input type="checkbox" data-layer="${k}" ${ui.layers[k] ? "checked" : ""}>${l}</label>`).join("");
  }

  function renderLayers() {
    const host = $("#layers");
    const names = { coverage: ["Coverage", "#257de0"], truth: ["Truth", INK], estimate: ["Estimate", ORANGE], trails: ["History", MUTED] };
    host.innerHTML = Object.entries(names).map(([k, [l, c]]) => `<button class="toggle-chip" data-layer="${k}" aria-pressed="${ui.layers[k]}" style="--c:${c}"><i></i>${l}</button>`).join("");
  }
  $("#layers").addEventListener("click", (e) => { const b = e.target.closest("[data-layer]"); if (b) setLayer(b.dataset.layer, !ui.layers[b.dataset.layer]); });

  function renderModel() {
    const host = $("#modelCard");
    if (!host) return;
    const m = sim.models;
    const compat = sim.modelCompatible();
    let pill;
    if (ui.training) pill = `<span class="pill pill--info">Training…</span>`;
    else if (!m) pill = `<span class="pill pill--warn">Not trained</span>`;
    else if (!compat) pill = `<span class="pill pill--err">Incompatible</span>`;
    else pill = `<span class="pill pill--ok">Ready · v${m.version}</span>`;
    const detail = m ? `${m.samples.toLocaleString()} synthetic samples · ${m.anchorIds.length} anchor features · survey ${Math.round(m.surveyMs)} ms · train ${Math.round(m.trainMs)} ms` : "KNN and Random Forest fingerprint models are trained on a simulated site survey of this floor.";
    host.innerHTML = `<div class="model-h"><b>KNN + Random Forest</b>${pill}</div>
      <div class="note">${esc(detail)}</div>
      ${m && !compat && !ui.training ? `<div class="note" style="color:var(--red)">Anchors or radio parameters changed since v${m.version} was trained. ML estimates are disabled until you retrain.</div>` : ""}
      <div class="note"><b>Simulation-trained.</b> Not trained on real BLE measurements; the real-dataset model is never used for simulated anchors.</div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><button class="btn btn--sm" data-act="retrain" ${ui.training ? "disabled" : ""}>Retrain simulation model</button>
      <label class="sw"><input type="checkbox" data-e="autoRetrain" ${sim.cfg.env.autoRetrain ? "checked" : ""}>Auto-retrain</label></div>`;
  }

  const envPane = $("#envPane");
  envPane.addEventListener("input", (e) => {
    const k = e.target.dataset.e;
    if (!k || e.target.type !== "range") return;
    const v = +e.target.value;
    sim.cfg.env[k] = v;
    const o = envPane.querySelector(`[data-o="${k}"]`);
    if (o) o.textContent = k === "pathLossExponent" ? v.toFixed(1) : k === "packetLossRate" ? `${Math.round(v * 100)} %` : `${v} dB`;
  });
  envPane.addEventListener("change", (e) => {
    const t = e.target;
    if (t.dataset.layer) { setLayer(t.dataset.layer, t.checked); return; }
    if (t.dataset.ui) { ui[t.dataset.ui] = t.checked; updateDynamic(); return; }
    if (t.dataset.zone) {
      const set = new Set(sim.cfg.restrictedRooms || []);
      t.checked ? set.add(t.dataset.zone) : set.delete(t.dataset.zone);
      sim.cfg.restrictedRooms = Array.from(set);
      buildFloor(); renderAlerts();
      return;
    }
    const k = t.dataset.e;
    if (!k || k === "seed") return;
    const env = sim.cfg.env;
    if (t.type === "checkbox") env[k] = t.checked;
    else if (t.type === "range") env[k] = +t.value;
    else env[k] = t.value;
    if (k === "algorithm") { toast(`Localisation: ${E.ALGORITHMS[env.algorithm].label}`); sim.smoothEst = null; }
    if (k === "smoothing" && !env.smoothing) { sim.smoothEst = null; sim.smoothRssi = {}; }
    configChanged(false);
  });
  envPane.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    if (b.dataset.act === "retrain") train();
    if (b.dataset.act === "reseed") {
      const v = parseInt(envPane.querySelector('[data-e="seed"]').value, 10);
      if (!isFinite(v)) { toast("Seed must be an integer."); return; }
      sim.cfg.env.seed = v;
      const running = sim.state !== "stopped";
      const speed = sim.motion.speed, models = sim.models;
      sim.reset(); sim.models = models; sim.setSpeed(speed); sim.timeline = scenario.timeline;
      ui.freshRun = false; ui.scenarioStarted = false; ui.lastOutcome = {};
      configChanged(false, `Seed ${v} applied; run restarted`);
      if (running) start(); else renderRun();
    }
  });

  // ------------------------------------------------------------------ guided demo
  const GUIDE = [
    { title: "Device configuration", body: "Four virtual devices: two smartphones and two laptops. None is hard-wired to a role: Smartphone 1 is the moving asset, Smartphone 2 and Laptop 1 are anchors, Laptop 2 is anchor and gateway.",
      run() { loadScenario(1, { silent: true }); setTab("devices"); }, focus: "#side" },
    { title: "Anchor placement", body: "Anchors are BLE scanners at known, fixed positions. The shaded circles show each anchor's free-space range. Anchor geometry drives accuracy; drag an anchor to see it.",
      run() { setTab("live"); setLayer("coverage", true); ui.spotAnchors = true; }, focus: "#floorWrap" },
    { title: "BLE broadcasting", body: "The asset advertises every 300 ms. Each expanding ring is one advertisement leaving the moving device.",
      run() { ui.spotAnchors = false; if (sim.state !== "running") start(); sim.stopMotion(); setMove("drag", true); }, focus: "#floorWrap" },
    { title: "RSSI collection", body: "Each anchor measures RSSI from the log-distance path-loss model, attenuated by walls and noise, then forwards it over Wi-Fi to the gateway. Lines show live observations.",
      run() { setTab("live"); }, focus: "#side" },
    { title: "Localisation inference", body: "The gateway feeds only the RSSI vector to the localisation engine, never the true position. Orange is the estimate; the dashed gap to the black marker is the error.",
      run() {}, focus: "#pipeline" },
    { title: "Asset movement", body: "The asset now walks a patrol route through the doors. Watch RSSI rise as it nears each anchor and the error change with geometry.",
      run() { setMove("route", true); ui.route = "patrol"; $("#routeSel").value = "patrol"; followRoute(); }, focus: ".chart--rssi" },
    { title: "Anchor failure", body: "Laptop 1 disconnects. With only two anchors left, signal availability drops and trilateration degrades to a centroid fallback, so the error grows.",
      run() { const d = sim.device("lt1"); if (d) { d.connected = false; configChanged(true, "Laptop 1 disconnected"); } }, focus: "#stats" },
    { title: "Restricted-zone alert", body: "Laptop 1 is back. The asset heads into the restricted Server Room; the geofence fires from the estimated position, as a deployed system would.",
      run() { const d = sim.device("lt1"); if (d && !d.connected) { d.connected = true; configChanged(true, "Laptop 1 reconnected"); } ui.route = "restricted"; $("#routeSel").value = "restricted"; setMove("route", true); followRoute(); setTab("live"); }, focus: "#alerts" },
  ];
  const guide = { on: false, i: 0, auto: true, timer: null, focusEl: null };

  function guideShow() {
    const g = GUIDE[guide.i];
    const box = $("#guide");
    box.hidden = false;
    box.innerHTML = `<div class="guide-top"><span class="guide-step">STEP ${guide.i + 1} / ${GUIDE.length}</span><h4>${esc(g.title)}</h4>
      <div class="guide-dots">${GUIDE.map((_, i) => `<i class="${i <= guide.i ? "on" : ""}"></i>`).join("")}</div></div>
      <p>${esc(g.body)}</p>
      <div class="guide-ctl"><button class="btn" data-g="prev" ${guide.i === 0 ? "disabled" : ""}>Back</button>
      <button class="btn btn--primary" data-g="next">${guide.i === GUIDE.length - 1 ? "Finish" : "Next"}</button>
      <button class="btn" data-g="auto">${guide.auto ? "Pause autoplay" : "Autoplay"}</button>
      <button class="btn" data-g="exit">Exit</button>
      <span class="guide-auto">${guide.auto ? "Advancing automatically" : "Manual control: interact freely"}</span></div>`;
    if (guide.focusEl) guide.focusEl.classList.remove("focus-ring");
    guide.focusEl = $(g.focus);
    if (guide.focusEl) guide.focusEl.classList.add("focus-ring");
  }
  function guideGo(i) {
    guide.i = Math.max(0, Math.min(GUIDE.length - 1, i));
    GUIDE[guide.i].run();
    guideShow();
    guideSchedule();
  }
  function guideSchedule() {
    clearTimeout(guide.timer);
    if (guide.on && guide.auto) guide.timer = setTimeout(() => { if (guide.i < GUIDE.length - 1) guideGo(guide.i + 1); else { guide.auto = false; guideShow(); } }, 11000);
  }
  function guideStart() { guide.on = true; guide.auto = true; guideGo(0); }
  function guideExit() {
    guide.on = false; clearTimeout(guide.timer); ui.spotAnchors = false;
    $("#guide").hidden = true;
    if (guide.focusEl) guide.focusEl.classList.remove("focus-ring");
  }
  function guideInterrupt() {
    if (guide.on && guide.auto) { guide.auto = false; clearTimeout(guide.timer); guideShow(); }
  }
  $("#guide").addEventListener("pointerdown", (e) => e.stopPropagation());
  $("#guide").addEventListener("click", (e) => {
    const b = e.target.closest("[data-g]");
    if (!b) return;
    const a = b.dataset.g;
    if (a === "next") { if (guide.i === GUIDE.length - 1) guideExit(); else guideGo(guide.i + 1); }
    else if (a === "prev") guideGo(guide.i - 1);
    else if (a === "auto") { guide.auto = !guide.auto; guideShow(); guideSchedule(); }
    else if (a === "exit") guideExit();
  });
  // Any manual interaction outside the guide card hands control to the presenter.
  $("#side").addEventListener("pointerdown", guideInterrupt);
  $(".lab-head").addEventListener("pointerdown", (e) => { if (!e.target.closest("#btnGuide")) guideInterrupt(); });

  // ------------------------------------------------------------------ presentation mode
  // The component iframe is same-origin with the Streamlit page, so presentation mode can lift the iframe over the
  // whole page and ask the top document for fullscreen (the iframe itself is not allowed to go fullscreen).
  function hostFrame() { try { return window.frameElement; } catch (err) { return null; } }
  function hostDoc() { try { return window.parent.document; } catch (err) { return null; } }
  let savedFrameStyle = null;
  async function setPresent(on) {
    ui.present = on;
    const lab = $("#lab");
    lab.classList.toggle("present", on);
    document.documentElement.classList.toggle("presenting", on);
    $("#btnPresent").setAttribute("aria-pressed", String(on));
    $("#btnPresent span").textContent = on ? "Exit presentation" : "Present";
    const fe = hostFrame(), doc = hostDoc();
    if (on) {
      setTab("live");
      if (fe) {
        savedFrameStyle = fe.getAttribute("style") || "";
        fe.style.cssText = savedFrameStyle + ";position:fixed;inset:0;width:100vw;height:100vh;z-index:1000000;background:#f4f3ee;";
      }
      const target = fe && doc ? doc.documentElement : lab;
      try { if (target.requestFullscreen && !(doc || document).fullscreenElement) await target.requestFullscreen(); }
      catch (err) { toast("Browser fullscreen was blocked; the lab still fills the window. Press F11 for fullscreen."); }
    } else {
      if (fe && savedFrameStyle != null) { fe.setAttribute("style", savedFrameStyle); savedFrameStyle = null; }
      const d = (doc && doc.fullscreenElement) ? doc : document.fullscreenElement ? document : null;
      if (d) { try { await d.exitFullscreen(); } catch (err) { /* ignore */ } }
      lastH = 0; reportHeight();
    }
    requestAnimationFrame(() => { buildFloor(); renderCharts(); });
  }
  const onFsChange = () => {
    const doc = hostDoc() || document;
    if (!doc.fullscreenElement && !document.fullscreenElement && ui.present && fsWasOn) setPresent(false);
    fsWasOn = !!(doc.fullscreenElement || document.fullscreenElement);
  };
  let fsWasOn = false;
  document.addEventListener("fullscreenchange", onFsChange);
  if (hostDoc()) hostDoc().addEventListener("fullscreenchange", onFsChange);

  // ------------------------------------------------------------------ wiring
  $("#btnRun").addEventListener("click", () => { if (sim.state === "running") pause(); else if (sim.state === "paused") resume(); else start(); });
  $("#btnStop").addEventListener("click", stop);
  $("#btnReset").addEventListener("click", reset);
  $("#simSpeed").addEventListener("change", (e) => { ui.speed = +e.target.value; });
  $("#assetSpeed").addEventListener("input", (e) => { sim.setSpeed(+e.target.value); $("#assetSpeedOut").textContent = `${(+e.target.value).toFixed(1)} m/s`; });
  $("#btnGuide").addEventListener("click", () => (guide.on ? guideExit() : guideStart()));
  $("#btnPresent").addEventListener("click", () => setPresent(!ui.present));
  $$(".tab").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
  $$("#moveMode button").forEach((b) => b.addEventListener("click", () => setMove(b.dataset.m)));
  const routeSel = $("#routeSel");
  routeSel.innerHTML = Object.entries(E.ROUTES).map(([k, r]) => `<option value="${k}">${esc(r.name)}</option>`).join("");
  routeSel.addEventListener("change", () => { ui.route = routeSel.value; if (sim.state === "running") followRoute(); });
  $("#btnFollow").addEventListener("click", () => { followRoute(); if (sim.state !== "running") toast("Route set. The asset walks it while the simulation runs."); });
  $("#btnWpRun").addEventListener("click", () => {
    if (!ui.waypoints.length) return;
    sim.followRoute(ui.waypoints, true);
    sim.motion.path = ui.waypoints.map((p) => p.slice());
    sim.motion.idx = 0;
    if (sim.state !== "running") toast("Waypoints set. The asset walks them while the simulation runs.");
  });
  $("#btnWpClear").addEventListener("click", () => { ui.waypoints = []; renderWaypoints(); if (sim.motion.mode === "route" && ui.move === "waypoints") sim.stopMotion(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { hidePop(); if (guide.on) guideExit(); }
    if (e.target.matches("input, select, textarea")) return;
    if (e.key === " " && e.target === document.body) { e.preventDefault(); $("#btnRun").click(); }
  });

  // ------------------------------------------------------------------ main loop
  let lastFrame = performance.now(), lastPanel = 0, lastPipe = 0;
  function frame(now) {
    const dt = Math.min(100, now - lastFrame);
    lastFrame = now;
    if (sim.state === "running") {
      let total = dt * ui.speed;
      while (total > 0) { const s = Math.min(50, total); sim.step(s); total -= s; }
      for (const ev of sim.drainEvents()) {
        if (ev.type === "advert" && now - ui.lastPulse > 650) { ui.lastPulse = now; spawnPulse(); }
        else if (ev.type === "scan") {
          ui.lastOutcome[ev.anchor] = ev.outcome;
          if (ev.outcome === "ok" && now - (ui.lastHit[ev.anchor] || 0) > 450) { ui.lastHit[ev.anchor] = now; flashAnchor(ev.anchor); }
        } else if (ev.type === "alert") toast(`ALERT · ${ev.alert.message} (t = ${(ev.t / 1000).toFixed(1)} s)`, "alert");
        else if (ev.type === "timeline") {
          toast(`${deviceName(ev.ev.device)} ${ev.ev.action === "disconnect" ? "disconnected" : "reconnected"} (scenario timeline)`, ev.ev.action === "disconnect" ? "alert" : null);
          renderDevices(); renderPipeline();
        }
      }
    }
    updateDynamic();
    if (popId && drag == null) positionPop();
    if (now - lastPanel > 250) {
      lastPanel = now;
      updateTrails(); renderStats(); renderRssi(); renderReadout(); renderAlerts(); renderCharts();
    }
    if (now - lastPipe > 700) { lastPipe = now; renderPipeline(); }
    requestAnimationFrame(frame);
  }

  // ------------------------------------------------------------------ boot
  renderLayers();
  loadScenario(1, { silent: true });
  renderRun();
  let resizeTimer = null;
  const ro = new ResizeObserver(() => {
    reportHeight();
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { const before = unit; computeUnit(); if (wantRotated() !== rotated || Math.abs(before - unit) / unit > 0.04) buildFloor(); renderCharts(); }, 120);
  });
  ro.observe($("#lab"));
  window.addEventListener("message", (e) => { if (e.data && e.data.type === "streamlit:render") reportHeight(); });
  post("streamlit:componentReady", { apiVersion: 1 });
  reportHeight();
  requestAnimationFrame(frame);
  // Exposed for automated browser checks only.
  window.__simlab = { sim, ui, E, start, pause, resume, stop, reset, loadScenario, setRole, setPresent, guideStart, guideExit, train, guide };
})();
