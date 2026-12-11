/*
 * BLE Simulation Lab engine.
 *
 * Pure simulation + localisation logic with no DOM access, so it runs in the browser component and under
 * `node --test` (tests/js/engine.test.js). Everything here is SYNTHETIC: the floor, the RSSI values and the
 * simulation-trained models are generated from a configurable log-distance path-loss model. Nothing in this file
 * reads or reuses the public BLE dataset or the real-data model.
 *
 * Coordinate system: metres, origin top-left, x to the right, y downwards (matches the SVG floor plan).
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.SimEngine = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // ------------------------------------------------------------------ random numbers (seeded, reproducible)
  function mulberry32(seed) {
    let a = (seed >>> 0) || 1;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function gaussian(rng) {
    let u = 0;
    while (u === 0) u = rng();
    const v = rng();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  }

  // ------------------------------------------------------------------ synthetic floor (NOT the dataset layout)
  const FLOOR = {
    id: "synthetic-lab-floor",
    label: "Synthetic demo floor (illustrative geometry, not the public dataset's layout)",
    width: 24,
    height: 14,
    rooms: [
      { id: "lobby", name: "Lobby", x: 0, y: 0, w: 8, h: 6, restricted: false },
      { id: "lab", name: "Open Lab", x: 8, y: 0, w: 9, h: 6, restricted: false },
      { id: "server", name: "Server Room", x: 17, y: 0, w: 7, h: 6, restricted: true },
      { id: "corridor", name: "Corridor", x: 0, y: 6, w: 24, h: 2, restricted: false },
      { id: "meeting", name: "Meeting Room", x: 0, y: 8, w: 8, h: 6, restricted: false },
      { id: "workshop", name: "Workshop", x: 8, y: 8, w: 8, h: 6, restricted: false },
      { id: "storage", name: "Storage", x: 16, y: 8, w: 8, h: 6, restricted: false },
    ],
    // Wall segments [x1, y1, x2, y2]. Gaps between segments are doors.
    walls: [
      [0, 0, 24, 0], [24, 0, 24, 14], [24, 14, 0, 14], [0, 14, 0, 0],
      [0, 6, 3.4, 6], [4.6, 6, 12, 6], [13.2, 6, 20, 6], [21.2, 6, 24, 6],
      [0, 8, 3.4, 8], [4.6, 8, 11.4, 8], [12.6, 8, 19.4, 8], [20.6, 8, 24, 8],
      [8, 0, 8, 2.4], [8, 3.6, 8, 6], [17, 0, 17, 6],
      [8, 8, 8, 14], [16, 8, 16, 14],
    ],
    doors: [
      [3.4, 6, 4.6, 6], [12, 6, 13.2, 6], [20, 6, 21.2, 6],
      [3.4, 8, 4.6, 8], [11.4, 8, 12.6, 8], [19.4, 8, 20.6, 8],
      [8, 2.4, 8, 3.6],
    ],
  };

  // Predefined routes pass through doors, so the asset never walks through a wall.
  const ROUTES = {
    patrol: {
      name: "Patrol loop",
      points: [[2.5, 3], [4, 4.5], [4, 7], [12.6, 7], [12.6, 3.5], [15, 2], [12.6, 3.5], [12.6, 7], [4, 7],
        [4, 10.5], [2.5, 12], [4, 10.5], [4, 7], [4, 4.5]],
    },
    restricted: {
      name: "Into restricted zone",
      points: [[4, 7], [14, 7], [20.6, 7], [20.6, 3.5], [22.5, 2], [20.6, 3.5], [20.6, 7], [14, 7]],
    },
    sweep: {
      name: "Workshop + storage sweep",
      points: [[4, 7], [12, 7], [12, 10.5], [13.5, 12.5], [10, 12], [12, 9], [12, 7], [20, 7], [20, 10.5],
        [22, 12.5], [18, 12], [20, 9], [20, 7]],
    },
  };

  const SENSITIVITY_DBM = -100; // below this a scan does not see the advertisement
  const MISSING_DBM = -105; // feature value used by fingerprint models for "anchor not heard"

  // ------------------------------------------------------------------ geometry
  function dist(ax, ay, bx, by) {
    return Math.hypot(ax - bx, ay - by);
  }

  function segmentsIntersect(p1x, p1y, p2x, p2y, q1x, q1y, q2x, q2y) {
    const d1x = p2x - p1x, d1y = p2y - p1y, d2x = q2x - q1x, d2y = q2y - q1y;
    const den = d1x * d2y - d1y * d2x;
    if (Math.abs(den) < 1e-12) return false; // parallel / collinear: treat as no crossing
    const t = ((q1x - p1x) * d2y - (q1y - p1y) * d2x) / den;
    const u = ((q1x - p1x) * d1y - (q1y - p1y) * d1x) / den;
    return t > 1e-9 && t < 1 - 1e-9 && u >= 0 && u <= 1;
  }

  function wallCrossings(ax, ay, bx, by, walls) {
    let n = 0;
    for (const w of walls) if (segmentsIntersect(ax, ay, bx, by, w[0], w[1], w[2], w[3])) n++;
    return n;
  }

  function roomAt(floor, x, y) {
    if (x == null || y == null) return null;
    // corridor is listed after the rooms it touches; prefer the most specific (smallest) room on shared edges
    let best = null;
    for (const r of floor.rooms) {
      if (x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h) {
        if (!best || r.w * r.h < best.w * best.h) best = r;
      }
    }
    return best;
  }

  function clampToFloor(floor, x, y, margin) {
    const m = margin == null ? 0.2 : margin;
    return [Math.min(floor.width - m, Math.max(m, x)), Math.min(floor.height - m, Math.max(m, y))];
  }

  // ------------------------------------------------------------------ propagation model
  /**
   * Log-distance path loss: RSSI(d) = P1m - 10 * n * log10(d / 1 m) - walls * wallLoss.
   * P1m is the asset's calibrated transmit power measured at 1 m (dBm). Deterministic part only.
   */
  function meanRssi(txPower1m, n, d, walls, wallLossDb) {
    const dd = Math.max(d, 0.3);
    return txPower1m - 10 * n * Math.log10(dd) - walls * wallLossDb;
  }

  /** Inverse of the free-space part of the model (walls are unknown to the receiver). */
  function rssiToDistance(rssi, txPower1m, n) {
    return Math.pow(10, (txPower1m - rssi) / (10 * n));
  }

  // ------------------------------------------------------------------ device roles
  const ROLES = ["asset", "anchor", "gateway", "gateway-only", "inactive"];
  const ROLE_LABELS = {
    asset: "Moving asset",
    anchor: "Fixed anchor",
    gateway: "Gateway + anchor",
    "gateway-only": "Gateway only",
    inactive: "Inactive",
  };

  function isAssetRole(d) { return d.role === "asset"; }
  function scansAsAnchor(d) { return d.role === "anchor" || d.role === "gateway"; }
  function isGatewayRole(d) { return d.role === "gateway" || d.role === "gateway-only"; }
  /** An anchor that can currently hear BLE advertisements. */
  function anchorOnline(d) { return scansAsAnchor(d) && d.active && d.connected && d.ble; }

  // ------------------------------------------------------------------ default configuration
  const DEFAULT_ENV = {
    pathLossExponent: 2.2, // n
    wallLossDb: 4.5,
    noiseEnabled: true,
    envNoiseDb: 1.0, // extra environment interference (sigma, dB) on top of per-device noise
    wallsEnabled: true,
    packetLossEnabled: true,
    packetLossRate: 0.08,
    smoothing: true,
    seed: 42,
    algorithm: "rf",
    compareAll: true,
    autoRetrain: true,
  };

  function device(id, name, type, role, x, y, extra) {
    return Object.assign({
      id, name, type, role, x, y,
      ble: true, wifi: true, active: true, connected: true,
      txPower: -59, // dBm at 1 m (used when this device advertises as the asset)
      noise: 2.0, // dB sigma contributed by this device's radio
      scanMs: 400, // scanning interval when acting as an anchor
    }, extra || {});
  }

  function defaultDevices() {
    return [
      device("sp1", "Smartphone 1", "phone", "asset", 2.5, 3),
      device("sp2", "Smartphone 2", "phone", "anchor", 1.2, 12.6),
      device("lt1", "Laptop 1", "laptop", "anchor", 12.6, 1.2),
      device("lt2", "Laptop 2", "laptop", "gateway", 22.6, 12.6),
    ];
  }

  function cloneConfig(cfg) {
    return JSON.parse(JSON.stringify(cfg));
  }

  function defaultConfig() {
    return {
      devices: defaultDevices(),
      env: Object.assign({}, DEFAULT_ENV),
      restrictedRooms: FLOOR.rooms.filter((r) => r.restricted).map((r) => r.id),
    };
  }

  // ------------------------------------------------------------------ validation
  function validateConfig(cfg, floor) {
    floor = floor || FLOOR;
    const errors = [];
    const warnings = [];
    const devs = cfg.devices || [];
    const assets = devs.filter(isAssetRole);
    const gateways = devs.filter((d) => isGatewayRole(d) && d.active);
    const anchors = devs.filter(anchorOnline);
    const forwarding = anchors.filter((a) => isGatewayRole(a) || a.wifi);

    if (assets.length === 0) errors.push("No device is assigned the Moving asset role. Assign one device as the asset.");
    if (assets.length > 1) errors.push("More than one Moving asset is configured. This lab tracks exactly one asset.");
    const asset = assets[0];
    if (asset && !asset.active) errors.push(`${asset.name} (asset) is powered off, so nothing is advertising.`);
    if (asset && !asset.ble) errors.push(`${asset.name} (asset) has Bluetooth disabled, so nothing is advertising.`);
    if (gateways.length === 0) errors.push("No active Gateway is configured. Assign a Gateway role so observations can be aggregated.");
    if (gateways.length > 1) warnings.push(`${gateways.length} gateways are active; only ${gateways[0].name} aggregates observations.`);
    const gw = gateways[0];
    if (gw && !gw.wifi) warnings.push(`${gw.name} (gateway) has Wi-Fi off: predictions cannot reach the dashboard.`);
    if (anchors.length === 0) errors.push("No active anchors with Bluetooth enabled. At least one anchor is needed.");
    else if (forwarding.length < 3) {
      warnings.push(`Only ${forwarding.length} anchor(s) can reach the gateway. Trilateration needs 3 or more; ` +
        "estimates will be coarse (strongest-anchor / centroid fallback).");
    }
    for (const a of anchors) {
      if (!isGatewayRole(a) && !a.wifi) warnings.push(`${a.name} has Wi-Fi off: its observations cannot be forwarded to the gateway.`);
    }
    const names = new Map();
    for (const d of devs) {
      const key = (d.name || "").trim().toLowerCase();
      if (!key) errors.push(`Device ${d.id} has an empty name.`);
      else if (names.has(key)) warnings.push(`Two devices are named "${d.name}".`);
      names.set(key, true);
      if (!(d.x >= 0 && d.x <= floor.width && d.y >= 0 && d.y <= floor.height)) {
        errors.push(`${d.name} is outside the floor boundaries (0–${floor.width} m × 0–${floor.height} m).`);
      }
      if (!(d.scanMs >= 100 && d.scanMs <= 5000)) errors.push(`${d.name}: scanning interval must be 100–5000 ms.`);
      if (!(d.txPower >= -100 && d.txPower <= 0)) errors.push(`${d.name}: transmit power must be between -100 and 0 dBm.`);
      if (!(d.noise >= 0 && d.noise <= 20)) errors.push(`${d.name}: noise must be between 0 and 20 dB.`);
    }
    // Anchors sharing (almost) one spot give no geometric information.
    for (let i = 0; i < anchors.length; i++) {
      for (let j = i + 1; j < anchors.length; j++) {
        if (dist(anchors[i].x, anchors[i].y, anchors[j].x, anchors[j].y) < 0.5) {
          warnings.push(`${anchors[i].name} and ${anchors[j].name} are less than 0.5 m apart.`);
        }
      }
    }
    if (forwarding.length >= 3 && collinear(forwarding)) {
      warnings.push("All anchors are almost on one line: position along that line is ambiguous.");
    }
    const env = cfg.env || {};
    if (!(env.pathLossExponent >= 1.5 && env.pathLossExponent <= 5)) errors.push("Path-loss exponent must be 1.5–5.");
    if (!(env.packetLossRate >= 0 && env.packetLossRate <= 0.9)) errors.push("Packet loss rate must be 0–90 %.");
    return { ok: errors.length === 0, errors, warnings };
  }

  function collinear(pts) {
    // Ratio of the smaller to the larger principal spread of the anchor positions.
    const n = pts.length;
    const mx = pts.reduce((s, p) => s + p.x, 0) / n;
    const my = pts.reduce((s, p) => s + p.y, 0) / n;
    let sxx = 0, syy = 0, sxy = 0;
    for (const p of pts) { sxx += (p.x - mx) ** 2; syy += (p.y - my) ** 2; sxy += (p.x - mx) * (p.y - my); }
    const tr = sxx + syy, det = sxx * syy - sxy * sxy;
    const disc = Math.sqrt(Math.max(0, tr * tr / 4 - det));
    const l1 = tr / 2 + disc, l2 = tr / 2 - disc;
    return l1 > 0 && l2 / l1 < 0.01;
  }

  // ------------------------------------------------------------------ localisation algorithms
  // Every algorithm receives ONLY anchor positions + observed RSSI (+ the advertised calibrated tx power).
  // None of them receives the asset's true position.

  function strongestAnchor(obs) {
    if (!obs.length) return null;
    let best = obs[0];
    for (const o of obs) if (o.rssi > best.rssi) best = o;
    return { x: best.x, y: best.y, uncertainty: null, note: `nearest to ${best.name || best.id}` };
  }

  function weightedCentroid(obs, model) {
    if (!obs.length) return null;
    let sw = 0, sx = 0, sy = 0;
    for (const o of obs) {
      const d = Math.max(0.5, rssiToDistance(o.rssi, model.txPower, model.n));
      const w = 1 / (d * d);
      sw += w; sx += w * o.x; sy += w * o.y;
    }
    return { x: sx / sw, y: sy / sw, uncertainty: null, note: "distance-weighted centroid" };
  }

  /** Weighted non-linear least squares (Gauss-Newton) on RSSI-derived ranges. Needs >= 3 anchors. */
  function trilaterate(obs, model, floor) {
    if (obs.length < 3) {
      const c = weightedCentroid(obs, model);
      if (c) c.note = `degraded: ${obs.length} anchor(s), centroid fallback`;
      if (c) c.degraded = true;
      return c;
    }
    // Walls only ever lengthen RSSI-derived ranges, so cap them at 75 % of the floor diagonal.
    const cap = 0.75 * Math.hypot(floor.width, floor.height);
    const ranges = obs.map((o) => ({ x: o.x, y: o.y, d: Math.min(cap, rssiToDistance(o.rssi, model.txPower, model.n)) }));
    const start = weightedCentroid(obs, model);
    let x = start.x, y = start.y;
    for (let it = 0; it < 25; it++) {
      let a11 = 0, a12 = 0, a22 = 0, b1 = 0, b2 = 0;
      for (const r of ranges) {
        const dx = x - r.x, dy = y - r.y;
        const est = Math.max(1e-6, Math.hypot(dx, dy));
        const w = 1 / Math.max(1, r.d * r.d); // far ranges are noisier in log-distance models
        const jx = dx / est, jy = dy / est;
        const res = est - r.d;
        a11 += w * jx * jx; a12 += w * jx * jy; a22 += w * jy * jy;
        b1 += w * jx * res; b2 += w * jy * res;
      }
      const lambda = 1e-3 * (a11 + a22); // Levenberg damping keeps the step stable
      const m11 = a11 + lambda, m22 = a22 + lambda;
      const det = m11 * m22 - a12 * a12;
      if (Math.abs(det) < 1e-12) break;
      const sx = (m22 * b1 - a12 * b2) / det;
      const sy = (m11 * b2 - a12 * b1) / det;
      x -= sx; y -= sy;
      [x, y] = clampToFloor(floor, x, y, 0.1);
      if (Math.hypot(sx, sy) < 1e-4) break;
    }
    let rss = 0;
    for (const r of ranges) rss += (Math.hypot(x - r.x, y - r.y) - r.d) ** 2;
    return { x, y, uncertainty: Math.sqrt(rss / ranges.length), uncertaintyKind: "range residual RMS", note: `${obs.length} ranges` };
  }

  // ---------------- fingerprint models (trained on a synthetic survey of the configured floor + anchors)

  /** Simulated site survey: grid points over the floor, several noisy RSSI samples per point and anchor. */
  function generateFingerprints(cfg, floor, opts) {
    floor = floor || FLOOR;
    opts = Object.assign({ spacing: 0.6, samplesPerPoint: 2 }, opts || {});
    const env = cfg.env;
    const asset = cfg.devices.find(isAssetRole);
    const anchors = signatureAnchors(cfg); // includes temporarily disconnected anchors (missing at runtime)
    const rng = mulberry32((env.seed | 0) + 7919);
    const tx = asset ? asset.txPower : -59;
    const sigmaAsset = asset ? asset.noise : 2;
    const X = [], Y = [];
    for (let y = opts.spacing / 2; y < floor.height; y += opts.spacing) {
      for (let x = opts.spacing / 2; x < floor.width; x += opts.spacing) {
        for (let s = 0; s < opts.samplesPerPoint; s++) {
          const row = anchors.map((a) => {
            const walls = env.wallsEnabled ? wallCrossings(x, y, a.x, a.y, floor.walls) : 0;
            let r = meanRssi(tx, env.pathLossExponent, dist(x, y, a.x, a.y), walls, env.wallLossDb);
            if (env.noiseEnabled) {
              const sigma = Math.sqrt(sigmaAsset ** 2 + a.noise ** 2 + env.envNoiseDb ** 2);
              r += sigma * gaussian(rng);
            }
            return r < SENSITIVITY_DBM ? MISSING_DBM : r;
          });
          X.push(row); Y.push([x, y]);
        }
      }
    }
    return { X, Y, anchorIds: anchors.map((a) => a.id) };
  }

  /** Signature of everything a fingerprint model depends on. A model is only valid for an identical signature. */
  function modelSignature(cfg) {
    const env = cfg.env;
    const asset = cfg.devices.find(isAssetRole);
    const anchors = signatureAnchors(cfg).map((a) => [a.id, +a.x.toFixed(2), +a.y.toFixed(2)]);
    anchors.sort((p, q) => (p[0] < q[0] ? -1 : 1));
    return JSON.stringify({
      anchors,
      n: env.pathLossExponent,
      wall: env.wallsEnabled ? env.wallLossDb : 0,
      tx: asset ? asset.txPower : null,
      seed: env.seed,
    });
  }

  // Runtime connection drops do not change the signature: the model stays valid, it just sees missing features.
  function signatureAnchors(cfg) {
    return cfg.devices.filter((d) => scansAsAnchor(d) && d.active && d.ble);
  }
  const modelSignatureStable = modelSignature;

  function featureVector(obsById, anchorIds) {
    return anchorIds.map((id) => (obsById[id] == null ? MISSING_DBM : obsById[id]));
  }

  function trainKnn(data, k) {
    return { kind: "knn", k: k || 5, X: data.X, Y: data.Y, anchorIds: data.anchorIds };
  }

  function predictKnn(model, vec) {
    const k = Math.min(model.k, model.X.length);
    const best = []; // [distance, index], kept sorted ascending, length <= k
    for (let i = 0; i < model.X.length; i++) {
      const row = model.X[i];
      let s = 0;
      for (let j = 0; j < vec.length; j++) { const d = row[j] - vec[j]; s += d * d; }
      if (best.length < k || s < best[best.length - 1][0]) {
        best.push([s, i]);
        best.sort((a, b) => a[0] - b[0]);
        if (best.length > k) best.pop();
      }
    }
    let sw = 0, sx = 0, sy = 0;
    for (const [s, i] of best) { const w = 1 / (Math.sqrt(s) + 1e-3); sw += w; sx += w * model.Y[i][0]; sy += w * model.Y[i][1]; }
    const x = sx / sw, y = sy / sw;
    let spread = 0;
    for (const [, i] of best) spread += Math.hypot(model.Y[i][0] - x, model.Y[i][1] - y);
    return { x, y, uncertainty: spread / best.length, uncertaintyKind: "neighbour spread" };
  }

  /** Small multi-output regression random forest (CART, variance reduction on x and y). */
  function trainForest(data, opts) {
    opts = Object.assign({ trees: 24, maxDepth: 13, minLeaf: 3, seed: 1 }, opts || {});
    const rng = mulberry32(opts.seed + 104729);
    const n = data.X.length, f = data.anchorIds.length;
    const mtry = Math.max(1, Math.min(f, Math.ceil(Math.sqrt(f)) + 1));
    const trees = [];
    for (let t = 0; t < opts.trees; t++) {
      const idx = new Int32Array(n);
      for (let i = 0; i < n; i++) idx[i] = Math.floor(rng() * n);
      trees.push(buildNode(data, Array.from(idx), 0, opts, mtry, f, rng));
    }
    return { kind: "rf", trees, anchorIds: data.anchorIds };
  }

  function leaf(data, idx) {
    let sx = 0, sy = 0;
    for (const i of idx) { sx += data.Y[i][0]; sy += data.Y[i][1]; }
    return { leaf: true, x: sx / idx.length, y: sy / idx.length };
  }

  function buildNode(data, idx, depth, opts, mtry, f, rng) {
    if (depth >= opts.maxDepth || idx.length < 2 * opts.minLeaf) return leaf(data, idx);
    // candidate features (sampled without replacement)
    const feats = [];
    const pool = Array.from({ length: f }, (_, i) => i);
    for (let i = 0; i < mtry && pool.length; i++) feats.push(pool.splice(Math.floor(rng() * pool.length), 1)[0]);
    let best = null;
    const n = idx.length;
    let tx = 0, ty = 0, txx = 0, tyy = 0;
    for (const i of idx) { const p = data.Y[i]; tx += p[0]; ty += p[1]; txx += p[0] * p[0]; tyy += p[1] * p[1]; }
    const parentSse = txx - tx * tx / n + tyy - ty * ty / n;
    if (parentSse < 1e-6) return leaf(data, idx);
    for (const feat of feats) {
      const sorted = idx.slice().sort((a, b) => data.X[a][feat] - data.X[b][feat]);
      let lx = 0, ly = 0, lxx = 0, lyy = 0;
      for (let k = 0; k < n - 1; k++) {
        const p = data.Y[sorted[k]];
        lx += p[0]; ly += p[1]; lxx += p[0] * p[0]; lyy += p[1] * p[1];
        const nl = k + 1, nr = n - nl;
        if (nl < opts.minLeaf || nr < opts.minLeaf) continue;
        const v = data.X[sorted[k]][feat], vn = data.X[sorted[k + 1]][feat];
        if (v === vn) continue;
        const rx = tx - lx, ry = ty - ly, rxx = txx - lxx, ryy = tyy - lyy;
        const sse = lxx - lx * lx / nl + lyy - ly * ly / nl + rxx - rx * rx / nr + ryy - ry * ry / nr;
        if (!best || sse < best.sse) best = { sse, feat, thr: (v + vn) / 2 };
      }
    }
    if (!best || best.sse >= parentSse - 1e-9) return leaf(data, idx);
    const left = [], right = [];
    for (const i of idx) (data.X[i][best.feat] <= best.thr ? left : right).push(i);
    return {
      leaf: false, feat: best.feat, thr: best.thr,
      l: buildNode(data, left, depth + 1, opts, mtry, f, rng),
      r: buildNode(data, right, depth + 1, opts, mtry, f, rng),
    };
  }

  function predictForest(model, vec) {
    const preds = model.trees.map((t) => {
      let node = t;
      while (!node.leaf) node = vec[node.feat] <= node.thr ? node.l : node.r;
      return node;
    });
    const x = preds.reduce((s, p) => s + p.x, 0) / preds.length;
    const y = preds.reduce((s, p) => s + p.y, 0) / preds.length;
    const sd = Math.sqrt(preds.reduce((s, p) => s + (p.x - x) ** 2 + (p.y - y) ** 2, 0) / preds.length);
    return { x, y, uncertainty: sd, uncertaintyKind: "tree spread" };
  }

  function now() {
    return typeof performance !== "undefined" && performance.now ? performance.now() : Date.now();
  }

  /** Train both fingerprint models for the current config. Returns timing measured on this machine. */
  function trainModels(cfg, floor, version) {
    floor = floor || FLOOR;
    const t0 = now();
    const data = generateFingerprints(cfg, floor);
    const t1 = now();
    const knn = trainKnn(data, 5);
    const rf = trainForest(data, { seed: cfg.env.seed | 0 });
    const t2 = now();
    return {
      version: version || 1,
      signature: modelSignatureStable(cfg),
      anchorIds: data.anchorIds,
      samples: data.X.length,
      knn, rf,
      surveyMs: t1 - t0,
      trainMs: t2 - t1,
      label: "Simulation-trained (synthetic survey). Not trained on real BLE measurements.",
    };
  }

  const ALGORITHMS = {
    strongest: { label: "Strongest anchor", family: "traditional" },
    centroid: { label: "Weighted centroid", family: "traditional" },
    trilateration: { label: "RSSI trilateration", family: "traditional" },
    knn: { label: "KNN fingerprinting", family: "ml" },
    rf: { label: "Random Forest fingerprinting", family: "ml" },
  };

  /**
   * Run one algorithm on a set of gateway observations.
   * obs: [{id, name, x, y, rssi}] — anchor positions and RSSI only.
   */
  function localize(algorithm, obs, ctx) {
    const floor = ctx.floor || FLOOR;
    const model = { txPower: ctx.txPower, n: ctx.n };
    if (!obs.length) return { ok: false, reason: "no observations reached the gateway" };
    let r = null;
    if (algorithm === "strongest") r = strongestAnchor(obs);
    else if (algorithm === "centroid") r = weightedCentroid(obs, model);
    else if (algorithm === "trilateration") r = trilaterate(obs, model, floor);
    else if (algorithm === "knn" || algorithm === "rf") {
      const m = ctx.models;
      if (!m) return { ok: false, reason: "model not trained" };
      if (m.signature !== ctx.signature) return { ok: false, reason: "model incompatible with current anchors — retrain" };
      const byId = {};
      for (const o of obs) byId[o.id] = o.rssi;
      const vec = featureVector(byId, m.anchorIds);
      r = algorithm === "knn" ? predictKnn(m.knn, vec) : predictForest(m.rf, vec);
    } else return { ok: false, reason: `unknown algorithm ${algorithm}` };
    if (!r) return { ok: false, reason: "no estimate" };
    const [x, y] = clampToFloor(floor, r.x, r.y, 0.05);
    return Object.assign({ ok: true }, r, { x, y });
  }

  // ------------------------------------------------------------------ simulation
  const HISTORY = 900;

  function pushCapped(arr, v, cap) {
    arr.push(v);
    if (arr.length > (cap || HISTORY)) arr.shift();
  }

  class Simulation {
    constructor(cfg, floor) {
      this.floor = floor || FLOOR;
      this.cfg = cloneConfig(cfg || defaultConfig());
      this.models = null;
      this.modelVersion = 0;
      this.timeline = [];
      this.reset();
    }

    reset() {
      this.t = 0; // simulated ms
      this.rng = mulberry32(this.cfg.env.seed | 0);
      this.state = "stopped";
      this.motion = { mode: "idle", path: [], idx: 0, loop: false, speed: this.motion ? this.motion.speed : 1.2 };
      this.nextScan = {};
      this.lastAdvert = -Infinity;
      this.gatewayView = {}; // anchorId -> {rssi, raw, t}
      this.smoothRssi = {};
      this.estimate = null;
      this.smoothEst = null;
      this.lastInference = -Infinity;
      this.inferenceMs = 250;
      this.stats = { expected: 0, received: 0, lost: 0, packetLost: 0, outOfRange: 0, unforwarded: 0, window: [] };
      this.hist = { truth: [], est: [], rssi: {}, err: [], xy: [] };
      this.algStats = {};
      for (const k of Object.keys(ALGORITHMS)) this.algStats[k] = { n: 0, sum: 0, errs: [] };
      this.alerts = [];
      this.zoneStreak = 0;
      this.inZone = false;
      this.events = [];
      this.firedTimeline = new Set();
      this.latency = { last: null, avg: null };
      this.compare = {};
    }

    asset() { return this.cfg.devices.find(isAssetRole) || null; }
    gateway() { return this.cfg.devices.find((d) => isGatewayRole(d) && d.active) || null; }
    device(id) { return this.cfg.devices.find((d) => d.id === id) || null; }
    signature() { return modelSignatureStable(this.cfg); }
    modelCompatible() { return !!this.models && this.models.signature === this.signature(); }

    setConfig(cfg) {
      const prevSeed = this.cfg.env.seed;
      this.cfg = cloneConfig(cfg);
      if (this.cfg.env.seed !== prevSeed) this.rng = mulberry32(this.cfg.env.seed | 0);
      // forget gateway state for devices that are no longer anchors
      for (const id of Object.keys(this.gatewayView)) {
        const d = this.device(id);
        if (!d || !scansAsAnchor(d)) delete this.gatewayView[id];
      }
    }

    train() {
      this.modelVersion += 1;
      this.models = trainModels(this.cfg, this.floor, this.modelVersion);
      for (const k of ["knn", "rf"]) this.algStats[k] = { n: 0, sum: 0, errs: [] };
      return this.models;
    }

    // ---- motion
    setSpeed(mps) { this.motion.speed = Math.max(0.1, Math.min(5, mps)); }
    moveTo(x, y) {
      const [cx, cy] = clampToFloor(this.floor, x, y);
      this.motion = Object.assign(this.motion, { mode: "target", path: [[cx, cy]], idx: 0, loop: false });
    }
    followRoute(points, loop) {
      if (!points || !points.length) return;
      const a = this.asset();
      // start with the closest route point so the asset joins smoothly
      let start = 0;
      if (a) {
        let bd = Infinity;
        points.forEach((p, i) => { const d = dist(a.x, a.y, p[0], p[1]); if (d < bd) { bd = d; start = i; } });
      }
      const ordered = points.slice(start).concat(loop ? points.slice(0, start) : []);
      this.motion = Object.assign(this.motion, { mode: "route", path: ordered.map((p) => p.slice()), idx: 0, loop: !!loop, loopPath: points.map((p) => p.slice()) });
    }
    stopMotion() { this.motion = Object.assign(this.motion, { mode: "idle", path: [], idx: 0 }); }
    placeDevice(id, x, y) {
      const d = this.device(id);
      if (!d) return;
      [d.x, d.y] = clampToFloor(this.floor, x, y, 0.15);
    }

    _advanceMotion(dtS) {
      const a = this.asset();
      if (!a || this.motion.mode === "idle" || !this.motion.path.length) return;
      let budget = this.motion.speed * dtS;
      while (budget > 0 && this.motion.idx < this.motion.path.length) {
        const [tx, ty] = this.motion.path[this.motion.idx];
        const d = dist(a.x, a.y, tx, ty);
        if (d <= budget) {
          a.x = tx; a.y = ty; budget -= d; this.motion.idx += 1;
          if (this.motion.idx >= this.motion.path.length) {
            if (this.motion.loop && this.motion.loopPath) { this.motion.path = this.motion.loopPath.map((p) => p.slice()); this.motion.idx = 0; }
            else { this.stopMotion(); break; }
          }
        } else {
          a.x += (tx - a.x) / d * budget; a.y += (ty - a.y) / d * budget; budget = 0;
        }
      }
    }

    // ---- radio
    /** Generate one scan result for an anchor. Returns {rssi} or {lost: reason}. Uses the asset's TRUE position. */
    _scan(anchor, asset) {
      const env = this.cfg.env;
      const d = dist(asset.x, asset.y, anchor.x, anchor.y);
      const walls = env.wallsEnabled ? wallCrossings(asset.x, asset.y, anchor.x, anchor.y, this.floor.walls) : 0;
      let rssi = meanRssi(asset.txPower, env.pathLossExponent, d, walls, env.wallLossDb);
      if (env.noiseEnabled) {
        const sigma = Math.sqrt(asset.noise ** 2 + anchor.noise ** 2 + env.envNoiseDb ** 2);
        rssi += sigma * gaussian(this.rng);
      }
      if (env.packetLossEnabled && this.rng() < env.packetLossRate) return { lost: "packet lost", walls, d };
      if (rssi < SENSITIVITY_DBM) return { lost: "below sensitivity", walls, d };
      return { rssi: Math.round(rssi * 10) / 10, walls, d };
    }

    step(dtMs) {
      if (this.state !== "running") return;
      dtMs = Math.min(dtMs, 1000);
      this.t += dtMs;
      this._runTimeline();
      this._advanceMotion(dtMs / 1000);
      const asset = this.asset();
      const gw = this.gateway();
      const env = this.cfg.env;
      const broadcasting = !!(asset && asset.active && asset.ble);
      if (broadcasting && this.t - this.lastAdvert >= 300) { this.lastAdvert = this.t; this.events.push({ type: "advert", t: this.t }); }

      for (const a of this.cfg.devices.filter(scansAsAnchor)) {
        if (this.nextScan[a.id] == null) this.nextScan[a.id] = this.t + this.rng() * a.scanMs;
        while (this.t >= this.nextScan[a.id]) {
          this.nextScan[a.id] += a.scanMs;
          if (!anchorOnline(a) || !broadcasting) continue;
          this.stats.expected += 1;
          const res = this._scan(a, asset);
          const forwardOk = gw && (a.id === gw.id || (a.wifi && gw.active));
          let outcome;
          if (res.lost) {
            this.stats.lost += 1;
            if (res.lost === "packet lost") this.stats.packetLost += 1; else this.stats.outOfRange += 1;
            outcome = "lost";
          }
          else if (!forwardOk) { this.stats.unforwarded += 1; outcome = "unforwarded"; }
          else {
            this.stats.received += 1; outcome = "ok";
            const prev = this.smoothRssi[a.id];
            const sm = env.smoothing && prev != null ? prev + 0.35 * (res.rssi - prev) : res.rssi;
            this.smoothRssi[a.id] = sm;
            this.gatewayView[a.id] = { rssi: Math.round(sm * 10) / 10, raw: res.rssi, t: this.t, walls: res.walls };
          }
          pushCapped(this.stats.window, outcome === "ok" ? 1 : 0, 200);
          this.events.push({ type: "scan", anchor: a.id, outcome, rssi: res.rssi, t: this.t });
        }
      }

      if (this.t - this.lastInference >= this.inferenceMs) {
        this.lastInference = this.t;
        this._infer();
      }
    }

    /** Observations currently held by the gateway (fresh only). This is the ONLY input to localisation. */
    gatewayObservations() {
      const out = [];
      for (const d of this.cfg.devices) {
        if (!scansAsAnchor(d)) continue;
        const v = this.gatewayView[d.id];
        if (!v) continue;
        const maxAge = Math.max(1500, 2.5 * d.scanMs);
        if (this.t - v.t > maxAge) continue;
        out.push({ id: d.id, name: d.name, x: d.x, y: d.y, rssi: v.rssi });
      }
      return out;
    }

    _infer() {
      const gw = this.gateway();
      const asset = this.asset();
      if (!gw || !asset) { this.estimate = { ok: false, reason: gw ? "no asset" : "no active gateway" }; return; }
      const obs = this.gatewayObservations();
      const env = this.cfg.env;
      const ctx = { floor: this.floor, txPower: asset.txPower, n: env.pathLossExponent, models: this.models, signature: this.signature() };
      const algs = env.compareAll ? Object.keys(ALGORITHMS) : [env.algorithm];
      const truth = { x: asset.x, y: asset.y };
      let main = null;
      for (const alg of algs) {
        const t0 = now();
        const r = localize(alg, obs, ctx);
        const ms = now() - t0;
        r.algorithm = alg;
        r.computeMs = ms;
        if (alg === env.algorithm) main = r;
        if (r.ok) {
          const e = dist(r.x, r.y, truth.x, truth.y);
          const s = this.algStats[alg];
          s.n += 1; s.sum += e; pushCapped(s.errs, e, 400);
        }
        this.compare[alg] = r;
      }
      if (!main) main = { ok: false, reason: "no estimate" };
      if (main.ok && env.smoothing) {
        const p = this.smoothEst;
        if (p) { main.x = p.x + 0.45 * (main.x - p.x); main.y = p.y + 0.45 * (main.y - p.y); }
        this.smoothEst = { x: main.x, y: main.y };
      } else if (main.ok) this.smoothEst = { x: main.x, y: main.y };
      main.anchorsUsed = obs.length;
      main.delivered = !!gw.wifi; // gateway -> dashboard link
      this.estimate = main;
      if (main.computeMs != null) {
        this.latency.last = main.computeMs;
        this.latency.avg = this.latency.avg == null ? main.computeMs : this.latency.avg * 0.9 + main.computeMs * 0.1;
      }
      pushCapped(this.hist.truth, [this.t, truth.x, truth.y]);
      for (const d of this.cfg.devices.filter(scansAsAnchor)) {
        if (!this.hist.rssi[d.id]) this.hist.rssi[d.id] = [];
        const o = obs.find((q) => q.id === d.id);
        pushCapped(this.hist.rssi[d.id], [this.t, o ? o.rssi : null]);
      }
      if (main.ok && main.delivered) {
        const err = dist(main.x, main.y, truth.x, truth.y);
        main.error = err;
        main.room = roomAt(this.floor, main.x, main.y);
        pushCapped(this.hist.est, [this.t, main.x, main.y]);
        pushCapped(this.hist.err, [this.t, err]);
        pushCapped(this.hist.xy, [this.t, truth.x, truth.y, main.x, main.y]);
        this._geofence(main, truth);
      } else {
        pushCapped(this.hist.err, [this.t, null]);
        pushCapped(this.hist.xy, [this.t, truth.x, truth.y, null, null]);
        this.zoneStreak = 0;
      }
    }

    /** Geofence on the ESTIMATED position (what the system actually knows); 2 consecutive hits to fire. */
    _geofence(est, truth) {
      const room = est.room;
      const restricted = !!room && (this.cfg.restrictedRooms || []).includes(room.id);
      if (restricted) {
        this.zoneStreak += 1;
        if (this.zoneStreak >= 2 && !this.inZone) {
          this.inZone = true;
          const actual = roomAt(this.floor, truth.x, truth.y);
          const asset = this.asset();
          const alert = {
            id: `sim-alert-${this.alerts.length + 1}`,
            type: "zone_violation",
            t: this.t,
            roomId: room.id,
            roomName: room.name,
            assetName: asset ? asset.name : "asset",
            actualRoom: actual ? actual.name : null,
            truePositive: !!actual && actual.id === room.id,
            message: `${asset ? asset.name : "Asset"} estimated inside restricted ${room.name}`,
            active: true,
          };
          this.alerts.push(alert);
          this.events.push({ type: "alert", alert, t: this.t });
        }
      } else {
        this.zoneStreak = 0;
        if (this.inZone) {
          this.inZone = false;
          for (const a of this.alerts) a.active = false;
        }
      }
    }

    _runTimeline() {
      for (let i = 0; i < this.timeline.length; i++) {
        const ev = this.timeline[i];
        if (this.firedTimeline.has(i) || this.t < ev.at) continue;
        this.firedTimeline.add(i);
        const d = this.device(ev.device);
        if (ev.action === "disconnect" && d) d.connected = false;
        if (ev.action === "reconnect" && d) d.connected = true;
        this.events.push({ type: "timeline", ev, t: this.t });
      }
    }

    drainEvents() { const e = this.events; this.events = []; return e; }

    metrics() {
      const devs = this.cfg.devices;
      const asset = this.asset();
      const configuredAnchors = devs.filter((d) => scansAsAnchor(d) && d.active && d.role !== "inactive");
      const online = devs.filter(anchorOnline);
      const obs = this.gatewayObservations();
      const w = this.stats.window;
      const recent = w.length ? 1 - w.reduce((s, v) => s + v, 0) / w.length : null;
      const est = this.estimate;
      return {
        activeDevices: devs.filter((d) => d.active && d.role !== "inactive").length,
        totalDevices: devs.length,
        anchorsConfigured: configuredAnchors.length,
        anchorsOnline: online.length,
        anchorsReporting: obs.length,
        availability: configuredAnchors.length ? obs.length / configuredAnchors.length : null,
        packetLossRecent: recent,
        expected: this.stats.expected,
        lost: this.stats.lost,
        packetLost: this.stats.packetLost,
        outOfRange: this.stats.outOfRange,
        unforwarded: this.stats.unforwarded,
        received: this.stats.received,
        truth: asset ? { x: asset.x, y: asset.y, room: roomAt(this.floor, asset.x, asset.y) } : null,
        estimate: est,
        latencyMs: this.latency.last,
        latencyAvgMs: this.latency.avg,
        activeAlerts: this.alerts.filter((a) => a.active).length,
        totalAlerts: this.alerts.length,
      };
    }

    algorithmSummary() {
      const out = {};
      for (const [k, s] of Object.entries(this.algStats)) {
        const errs = s.errs.slice().sort((a, b) => a - b);
        out[k] = {
          n: s.n,
          mean: s.n ? s.sum / s.n : null,
          median: errs.length ? errs[Math.floor(errs.length / 2)] : null,
          p90: errs.length ? errs[Math.min(errs.length - 1, Math.floor(errs.length * 0.9))] : null,
        };
      }
      return out;
    }
  }

  // ------------------------------------------------------------------ scenarios
  function scenarioConfig(id) {
    const cfg = defaultConfig();
    const byId = (k) => cfg.devices.find((d) => d.id === k);
    let route = null, loop = true, timeline = [], note = "";
    switch (id) {
      case 1:
        route = "patrol";
        note = "Smartphone 1 advertises; Smartphone 2 and Laptop 1 scan; Laptop 2 scans and acts as gateway.";
        break;
      case 2: {
        const lt1 = byId("lt1"), sp1 = byId("sp1");
        lt1.role = "asset"; lt1.x = 2.5; lt1.y = 3;
        sp1.role = "anchor"; sp1.x = 12.6; sp1.y = 1.2;
        route = "patrol";
        note = "Roles reversed: Laptop 1 is now the moving asset and Smartphone 1 is a fixed anchor.";
        break;
      }
      case 3:
        route = "patrol";
        timeline = [{ at: 9000, action: "disconnect", device: "lt1" }, { at: 24000, action: "reconnect", device: "lt1" }];
        note = "Laptop 1 disconnects at t = 9 s and reconnects at t = 24 s. Watch availability and error.";
        break;
      case 4:
        Object.assign(cfg.env, { envNoiseDb: 6, wallLossDb: 9, packetLossRate: 0.25, packetLossEnabled: true, noiseEnabled: true, wallsEnabled: true });
        route = "sweep";
        note = "Heavy interference: 6 dB extra noise, 9 dB per wall, 25 % packet loss.";
        break;
      case 5:
        cfg.env.compareAll = true;
        cfg.env.algorithm = "rf";
        route = "patrol";
        note = "Same observations feed every algorithm; compare traditional vs simulation-trained ML errors.";
        break;
      case 6:
        route = "restricted";
        note = "The asset walks into the restricted Server Room; the geofence fires on the estimated position.";
        break;
      case 7:
      default:
        note = "Custom: edit every device, role, position and environment parameter.";
        break;
    }
    return { cfg, route, loop, timeline, note };
  }

  const SCENARIOS = [
    { id: 1, title: "Two phones, two laptops", short: "Baseline" },
    { id: 2, title: "Role reversal", short: "Role swap" },
    { id: 3, title: "Anchor failure", short: "Failure" },
    { id: 4, title: "Signal interference", short: "Interference" },
    { id: 5, title: "AI vs traditional", short: "AI vs RSSI" },
    { id: 6, title: "Restricted-zone alert", short: "Geofence" },
    { id: 7, title: "Custom configuration", short: "Custom" },
  ];

  // ------------------------------------------------------------------ architecture view model
  function architecture(cfg) {
    const devs = cfg.devices;
    const asset = devs.find(isAssetRole) || null;
    const gw = devs.find((d) => isGatewayRole(d) && d.active) || null;
    const anchors = devs.filter((d) => scansAsAnchor(d)).map((d) => ({
      id: d.id, name: d.name, type: d.type, gateway: isGatewayRole(d),
      online: anchorOnline(d),
      forwards: anchorOnline(d) && !!gw && (d.id === gw.id || (d.wifi && gw.active)),
    }));
    const inactive = devs.filter((d) => d.role === "inactive" || !d.active).map((d) => ({ id: d.id, name: d.name }));
    return {
      asset: asset && { id: asset.id, name: asset.name, type: asset.type, broadcasting: asset.active && asset.ble },
      anchors,
      gateway: gw && { id: gw.id, name: gw.name, type: gw.type, alsoAnchor: gw.role === "gateway", uplink: gw.wifi },
      inactive,
      algorithm: ALGORITHMS[cfg.env.algorithm] ? ALGORITHMS[cfg.env.algorithm].label : cfg.env.algorithm,
    };
  }

  /** Assign a role; enforces a single moving asset by demoting the previous one to anchor. */
  function assignRole(cfg, id, role) {
    if (!ROLES.includes(role)) throw new Error(`unknown role ${role}`);
    const d = cfg.devices.find((q) => q.id === id);
    if (!d) throw new Error(`unknown device ${id}`);
    const changes = [];
    if (role === "asset") {
      for (const o of cfg.devices) if (o !== d && o.role === "asset") { o.role = "anchor"; changes.push({ id: o.id, role: "anchor" }); }
    }
    if (role === "gateway" || role === "gateway-only") {
      for (const o of cfg.devices) {
        if (o !== d && isGatewayRole(o)) {
          const nr = o.role === "gateway" ? "anchor" : "inactive";
          o.role = nr; changes.push({ id: o.id, role: nr });
        }
      }
    }
    d.role = role;
    if (role !== "inactive") d.active = true;
    return changes;
  }

  return {
    FLOOR, ROUTES, ROLES, ROLE_LABELS, ALGORITHMS, SCENARIOS, DEFAULT_ENV, SENSITIVITY_DBM, MISSING_DBM,
    mulberry32, gaussian, dist, segmentsIntersect, wallCrossings, roomAt, clampToFloor,
    meanRssi, rssiToDistance, isAssetRole, scansAsAnchor, isGatewayRole, anchorOnline,
    defaultConfig, defaultDevices, device, cloneConfig, validateConfig, assignRole,
    strongestAnchor, weightedCentroid, trilaterate, generateFingerprints, modelSignature, modelSignatureStable,
    signatureAnchors, featureVector, trainKnn, predictKnn, trainForest, predictForest, trainModels, localize,
    Simulation, scenarioConfig, architecture,
  };
});
