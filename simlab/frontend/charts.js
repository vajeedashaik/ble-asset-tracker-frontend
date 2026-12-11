/* Minimal canvas charts for the Simulation Lab: time-series panels with crosshair tooltips, and horizontal bars.
   No dependencies. Text uses ink tokens; colour only identifies series. */
(function (root) {
  "use strict";
  const INK = "#17181b", INK2 = "#464a52", MUTED = "#7d818a", GRID = "rgba(23,24,27,.07)", AXIS = "#d5d1c6";
  const FONT = '11px "IBM Plex Mono", Consolas, monospace';

  function setup(canvas) {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
  }

  function niceTicks(lo, hi, n) {
    const span = hi - lo || 1;
    const step0 = span / Math.max(1, n);
    const mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) || step0;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6));
    return out;
  }

  function tooltip(canvas) {
    const host = canvas.parentElement;
    let tip = host.querySelector(".tip");
    if (!tip) { tip = document.createElement("div"); tip.className = "tip"; tip.hidden = true; host.appendChild(tip); }
    return tip;
  }

  function attachHover(canvas) {
    if (canvas._hover) return;
    canvas._hover = { x: null };
    const set = (e) => { const r = canvas.getBoundingClientRect(); canvas._hover.x = e.clientX - r.left; if (canvas._redraw) canvas._redraw(); };
    canvas.addEventListener("pointermove", set);
    canvas.addEventListener("pointerdown", set);
    canvas.addEventListener("pointerleave", () => { canvas._hover.x = null; if (canvas._redraw) canvas._redraw(); });
  }

  /**
   * panels: [{ series: [{name, color, points: [[t, v|null]], dash, width}], yRange?: [lo, hi], yLabel, yFmt }]
   * opts: { xRange: [t0, t1] (ms), empty: "message" }
   */
  function timePanels(canvas, panels, opts) {
    attachHover(canvas);
    canvas._redraw = () => timePanels(canvas, panels, opts);
    const { ctx, w, h } = setup(canvas);
    const tip = tooltip(canvas);
    const L = 40, R = 10, T = 6, B = 20, gap = 14;
    const ph = (h - T - B - gap * (panels.length - 1)) / panels.length;
    const [t0, t1] = opts.xRange;
    const xOf = (t) => L + (t - t0) / Math.max(1, t1 - t0) * (w - L - R);
    const hasData = panels.some((p) => p.series.some((s) => s.points.some((q) => q[1] != null)));
    ctx.font = FONT;
    if (!hasData) {
      ctx.fillStyle = MUTED; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(opts.empty || "Start the simulation to see data", w / 2, h / 2);
      tip.hidden = true;
      return;
    }
    const hover = canvas._hover.x;
    let hoverT = null;
    if (hover != null && hover >= L && hover <= w - R) hoverT = t0 + (hover - L) / (w - L - R) * (t1 - t0);
    const tipRows = [];
    panels.forEach((p, pi) => {
      const top = T + pi * (ph + gap), bot = top + ph;
      let lo, hi;
      if (p.yRange) [lo, hi] = p.yRange;
      else {
        const vals = p.series.flatMap((s) => s.points.filter((q) => q[0] >= t0 && q[1] != null).map((q) => q[1]));
        lo = Math.min(...vals); hi = Math.max(...vals);
        if (!isFinite(lo)) { lo = 0; hi = 1; }
        if (p.zero) lo = Math.min(0, lo);
        const pad = (hi - lo) * 0.12 || 1; hi += pad; if (!p.zero) lo -= pad;
      }
      const yOf = (v) => bot - (v - lo) / (hi - lo || 1) * ph;
      // grid + y ticks
      ctx.strokeStyle = GRID; ctx.lineWidth = 1; ctx.fillStyle = MUTED; ctx.textAlign = "right"; ctx.textBaseline = "middle";
      for (const v of niceTicks(lo, hi, Math.max(2, Math.floor(ph / 34)))) {
        const y = Math.round(yOf(v)) + 0.5;
        ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(w - R, y); ctx.stroke();
        ctx.fillText(p.yFmt ? p.yFmt(v) : String(v), L - 6, y);
      }
      if (p.yLabel) { ctx.textAlign = "left"; ctx.fillStyle = INK2; ctx.fillText(p.yLabel, L + 4, top + 7); }
      ctx.strokeStyle = AXIS; ctx.beginPath(); ctx.moveTo(L, bot + 0.5); ctx.lineTo(w - R, bot + 0.5); ctx.stroke();
      ctx.save(); ctx.beginPath(); ctx.rect(L, top - 2, w - L - R, ph + 4); ctx.clip();
      for (const s of p.series) {
        ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 2; ctx.setLineDash(s.dash || []); ctx.lineJoin = "round";
        ctx.beginPath();
        let pen = false;
        for (const [t, v] of s.points) {
          if (t < t0 - 2000) continue;
          if (v == null) { pen = false; continue; }
          const x = xOf(t), y = yOf(v);
          if (!pen) { ctx.moveTo(x, y); pen = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      ctx.restore(); ctx.setLineDash([]);
      if (hoverT != null) {
        for (const s of p.series) {
          let best = null;
          for (const q of s.points) if (!best || Math.abs(q[0] - hoverT) < Math.abs(best[0] - hoverT)) best = q;
          if (!best) continue;
          if (best[1] != null) {
            ctx.fillStyle = "#fff"; ctx.strokeStyle = s.color; ctx.lineWidth = 2;
            ctx.beginPath(); ctx.arc(xOf(best[0]), yOf(best[1]), 4, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
          }
          tipRows.push({ name: (p.prefix || "") + s.name, color: s.color, v: best[1] == null ? "no data" : (p.yFmt ? p.yFmt(best[1], true) : best[1].toFixed(1)), t: best[0] });
        }
      }
    });
    // x ticks (seconds)
    ctx.fillStyle = MUTED; ctx.textAlign = "center"; ctx.textBaseline = "top";
    for (const v of niceTicks(t0 / 1000, t1 / 1000, Math.max(2, Math.floor((w - L - R) / 70)))) {
      if (v < 0) continue;
      ctx.fillText(`${v}s`, xOf(v * 1000), h - B + 6);
    }
    if (hoverT != null && tipRows.length) {
      const x = xOf(Math.max(t0, Math.min(t1, hoverT)));
      ctx.strokeStyle = "rgba(23,24,27,.35)"; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(Math.round(x) + 0.5, T); ctx.lineTo(Math.round(x) + 0.5, h - B); ctx.stroke(); ctx.setLineDash([]);
      tip.innerHTML = `<div style="opacity:.7">t = ${(tipRows[0].t / 1000).toFixed(1)} s</div>` +
        tipRows.map((r) => `<div><i style="background:${r.color}"></i>${esc(r.name)}: ${esc(r.v)}</div>`).join("");
      tip.hidden = false;
      const left = canvas.offsetLeft + x + 12;
      tip.style.left = Math.min(left, canvas.offsetLeft + w - tip.offsetWidth - 4) + "px";
      if (left > canvas.offsetLeft + w - tip.offsetWidth - 4) tip.style.left = Math.max(4, canvas.offsetLeft + x - tip.offsetWidth - 12) + "px";
      tip.style.top = canvas.offsetTop + 8 + "px";
    } else tip.hidden = true;
  }

  /** rows: [{label, value, p90, n, color, tag, strong}] — horizontal bars of mean error with a p90 tick. */
  function bars(canvas, rows, opts) {
    attachHover(canvas);
    canvas._redraw = () => bars(canvas, rows, opts);
    const { ctx, w, h } = setup(canvas);
    const tip = tooltip(canvas);
    ctx.font = FONT;
    const valid = rows.filter((r) => r.value != null);
    if (!valid.length) {
      ctx.fillStyle = MUTED; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(opts.empty || "No results yet", w / 2, h / 2);
      tip.hidden = true;
      return;
    }
    const L = Math.min(170, Math.max(118, w * 0.36)), R = 54, T = 4, B = 18;
    const rh = (h - T - B) / rows.length;
    const max = Math.max(...valid.map((r) => Math.max(r.value, r.p90 || 0))) * 1.08 || 1;
    const xOf = (v) => L + v / max * (w - L - R);
    ctx.strokeStyle = GRID; ctx.fillStyle = MUTED; ctx.textAlign = "center"; ctx.textBaseline = "top";
    for (const v of niceTicks(0, max, Math.max(2, Math.floor((w - L - R) / 60)))) {
      const x = Math.round(xOf(v)) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, T); ctx.lineTo(x, h - B); ctx.stroke();
      ctx.fillText(`${v} m`, x, h - B + 5);
    }
    rows.forEach((r, i) => {
      const cy = T + i * rh + rh / 2, bh = Math.min(16, rh * 0.52);
      ctx.textAlign = "right"; ctx.textBaseline = "middle";
      ctx.fillStyle = r.strong ? INK : INK2; ctx.font = (r.strong ? "600 " : "") + FONT;
      ctx.fillText(r.label, L - 10, cy - (r.tag ? 6 : 0));
      if (r.tag) { ctx.fillStyle = MUTED; ctx.font = '10px "IBM Plex Mono", Consolas, monospace'; ctx.fillText(r.tag, L - 10, cy + 7); }
      ctx.font = FONT;
      if (r.value == null) { ctx.textAlign = "left"; ctx.fillStyle = MUTED; ctx.fillText(r.reason || "n/a", L + 4, cy); return; }
      const x1 = xOf(r.value);
      ctx.fillStyle = r.color;
      roundRect(ctx, L, cy - bh / 2, Math.max(2, x1 - L), bh, 4);
      ctx.fill();
      if (r.p90 != null) {
        const xp = xOf(r.p90);
        ctx.strokeStyle = MUTED; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(xp, cy - bh / 2 - 3); ctx.lineTo(xp, cy + bh / 2 + 3); ctx.stroke();
      }
      ctx.textAlign = "left"; ctx.fillStyle = INK;
      ctx.fillText(r.value.toFixed(2), x1 + 6, cy);
    });
    // tooltip by vertical position
    canvas.onpointermove = (e) => {
      const rct = canvas.getBoundingClientRect();
      const i = Math.floor((e.clientY - rct.top - T) / rh);
      const r = rows[i];
      if (!r || r.value == null) { tip.hidden = true; return; }
      tip.innerHTML = `<div>${esc(r.label)}</div><div>mean ${r.value.toFixed(2)} m · p90 ${r.p90 != null ? r.p90.toFixed(2) : "—"} m</div><div style="opacity:.7">n = ${r.n} inferences</div>`;
      tip.hidden = false;
      tip.style.left = Math.min(canvas.offsetLeft + (e.clientX - rct.left) + 12, canvas.offsetLeft + w - tip.offsetWidth - 4) + "px";
      tip.style.top = canvas.offsetTop + T + i * rh + rh + "px";
    };
    canvas.onpointerleave = () => { tip.hidden = true; };
  }

  function roundRect(ctx, x, y, w, h, r) {
    r = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h); ctx.lineTo(x, y + h); ctx.closePath();
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  root.Charts = { timePanels, bars, esc };
})(typeof self !== "undefined" ? self : this);
