// Simulation Lab engine tests. Run: node --test tests/js/   (also invoked from tests/test_simlab.py)
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const E = require(path.join(__dirname, "..", "..", "simlab", "frontend", "engine.js"));

function sim(cfg) {
  const s = new E.Simulation(cfg || E.defaultConfig());
  s.state = "running";
  return s;
}
function run(s, ms, step = 50) {
  for (let t = 0; t < ms; t += step) s.step(step);
}
function cfgWithEnv(env) {
  const c = E.defaultConfig();
  Object.assign(c.env, env);
  return c;
}

// 1 + 2: every device can take every role, and roles change dynamically
test("every device accepts every role and the single-asset rule is enforced", () => {
  for (const d of E.defaultDevices()) {
    for (const role of E.ROLES) {
      const cfg = E.defaultConfig();
      E.assignRole(cfg, d.id, role);
      assert.equal(cfg.devices.find((q) => q.id === d.id).role, role);
      assert.ok(cfg.devices.filter((q) => q.role === "asset").length <= 1);
      assert.ok(cfg.devices.filter((q) => E.isGatewayRole(q)).length <= 1);
    }
  }
});

test("role reversal at runtime switches which device advertises", () => {
  const s = sim();
  run(s, 3000);
  const cfg = E.cloneConfig(s.cfg);
  E.assignRole(cfg, "lt1", "asset"); // laptop 1 becomes the asset, smartphone 1 is demoted to anchor
  assert.equal(cfg.devices.find((d) => d.id === "sp1").role, "anchor");
  s.setConfig(cfg);
  assert.equal(s.asset().id, "lt1");
  run(s, 3000);
  const obs = s.gatewayObservations().map((o) => o.id);
  assert.ok(obs.includes("sp1"), "smartphone 1 now reports as an anchor");
  assert.ok(!obs.includes("lt1"), "laptop 1 no longer reports as an anchor");
});

// 3: repositioning
test("devices can be repositioned and are clamped to floor bounds", () => {
  const s = sim();
  s.placeDevice("lt1", 5, 5);
  assert.deepEqual([s.device("lt1").x, s.device("lt1").y], [5, 5]);
  s.placeDevice("lt1", -10, 99);
  const d = s.device("lt1");
  assert.ok(d.x > 0 && d.x < E.FLOOR.width && d.y > 0 && d.y < E.FLOOR.height);
});

// 4 + 5: RSSI follows distance and environment
test("path-loss model: RSSI decreases with distance and with walls", () => {
  const near = E.meanRssi(-59, 2.2, 1, 0, 4.5);
  const far = E.meanRssi(-59, 2.2, 10, 0, 4.5);
  const walled = E.meanRssi(-59, 2.2, 10, 2, 4.5);
  assert.equal(near, -59);
  assert.ok(Math.abs(far - (-59 - 22)) < 1e-9);
  assert.ok(Math.abs(walled - (far - 9)) < 1e-9);
  assert.ok(Math.abs(E.rssiToDistance(far, -59, 2.2) - 10) < 1e-9);
});

test("moving the asset towards an anchor raises its observed RSSI", () => {
  const cfg = cfgWithEnv({ noiseEnabled: false, packetLossEnabled: false, smoothing: false });
  const s = sim(cfg);
  s.placeDevice("sp1", 20, 11); // far from smartphone 2 at (1.2, 12.6)
  run(s, 1500);
  const farRssi = s.gatewayObservations().find((o) => o.id === "sp2").rssi;
  s.placeDevice("sp1", 2.5, 12);
  run(s, 1500);
  const nearRssi = s.gatewayObservations().find((o) => o.id === "sp2").rssi;
  assert.ok(nearRssi > farRssi + 15, `near ${nearRssi} vs far ${farRssi}`);
});

test("wall interference toggle changes RSSI through walls only", () => {
  const base = { noiseEnabled: false, packetLossEnabled: false, smoothing: false };
  const a = sim(cfgWithEnv(Object.assign({ wallsEnabled: true }, base)));
  const b = sim(cfgWithEnv(Object.assign({ wallsEnabled: false }, base)));
  for (const s of [a, b]) { s.placeDevice("sp1", 2.5, 3); run(s, 1500); }
  const get = (s, id) => s.gatewayObservations().find((o) => o.id === id).rssi;
  // smartphone 2 (meeting room) is behind two walls from the lobby
  assert.ok(get(b, "sp2") - get(a, "sp2") > 8);
});

test("noise toggle: with noise disabled repeated scans are identical", () => {
  const s = sim(cfgWithEnv({ noiseEnabled: false, packetLossEnabled: false, smoothing: false }));
  const vals = new Set();
  for (let i = 0; i < 10; i++) { run(s, 500); vals.add(s.gatewayObservations().find((o) => o.id === "lt1").rssi); }
  assert.equal(vals.size, 1);
  const n = sim(cfgWithEnv({ noiseEnabled: true, packetLossEnabled: false, smoothing: false }));
  const nv = new Set();
  for (let i = 0; i < 10; i++) { run(n, 500); nv.add(n.gatewayObservations().find((o) => o.id === "lt1").rssi); }
  assert.ok(nv.size > 3);
});

test("same seed gives identical runs; different seed differs", () => {
  const a = sim(cfgWithEnv({ seed: 7 })), b = sim(cfgWithEnv({ seed: 7 })), c = sim(cfgWithEnv({ seed: 8 }));
  for (const s of [a, b, c]) { s.followRoute(E.ROUTES.patrol.points, true); run(s, 8000); }
  assert.deepEqual(a.hist.rssi, b.hist.rssi);
  assert.deepEqual(a.hist.est, b.hist.est);
  assert.notDeepEqual(a.hist.rssi, c.hist.rssi);
});

test("packet loss toggle drops packets at roughly the configured rate", () => {
  const s = sim(cfgWithEnv({ packetLossEnabled: true, packetLossRate: 0.3 }));
  run(s, 30000);
  const rate = s.stats.packetLost / s.stats.expected;
  assert.ok(rate > 0.22 && rate < 0.38, `loss rate ${rate}`);
  const z = sim(cfgWithEnv({ packetLossEnabled: false }));
  run(z, 10000);
  assert.equal(z.stats.packetLost, 0);
});

// 6: anchor disconnection
test("disconnecting an anchor removes it from the gateway's observations", () => {
  const s = sim(cfgWithEnv({ packetLossEnabled: false }));
  s.placeDevice("sp1", 12, 7); // corridor centre: every anchor in range
  run(s, 2000);
  assert.ok(s.gatewayObservations().some((o) => o.id === "lt1"));
  s.device("lt1").connected = false;
  run(s, 3000);
  assert.ok(!s.gatewayObservations().some((o) => o.id === "lt1"));
  assert.equal(s.metrics().anchorsReporting, 2);
});

test("anchor with Wi-Fi off cannot forward to the gateway", () => {
  const s = sim();
  s.device("sp2").wifi = false;
  run(s, 3000);
  assert.ok(!s.gatewayObservations().some((o) => o.id === "sp2"));
  assert.ok(s.stats.unforwarded > 0);
});

// 7: estimate independent of ground truth
test("localisation functions never see the true position", () => {
  const s = sim(cfgWithEnv({ noiseEnabled: false, packetLossEnabled: false, smoothing: false }));
  s.train();
  run(s, 2000);
  const obs = s.gatewayObservations();
  const ctx = { floor: E.FLOOR, txPower: -59, n: 2.2, models: s.models, signature: s.signature() };
  const before = {};
  for (const alg of Object.keys(E.ALGORITHMS)) before[alg] = E.localize(alg, obs, ctx);
  s.placeDevice("sp1", 20, 12); // move truth, keep observations fixed
  for (const alg of Object.keys(E.ALGORITHMS)) {
    const after = E.localize(alg, obs, ctx);
    assert.equal(after.x, before[alg].x, alg);
    assert.equal(after.y, before[alg].y, alg);
  }
  // and the estimate is not a copy of truth
  assert.ok(obs.every((o) => !("truth" in o)));
});

test("trilateration recovers a noiseless free-space position", () => {
  const anchors = [{ id: "a", x: 1, y: 1 }, { id: "b", x: 20, y: 2 }, { id: "c", x: 10, y: 13 }, { id: "d", x: 22, y: 12 }];
  const truth = [8, 6];
  const obs = anchors.map((a) => Object.assign({}, a, { rssi: E.meanRssi(-59, 2.2, E.dist(truth[0], truth[1], a.x, a.y), 0, 0) }));
  const r = E.trilaterate(obs, { txPower: -59, n: 2.2 }, E.FLOOR);
  assert.ok(E.dist(r.x, r.y, truth[0], truth[1]) < 0.05, JSON.stringify(r));
});

// 8: localisation error
test("reported localisation error equals the Euclidean distance between estimate and truth", () => {
  const s = sim(cfgWithEnv({ algorithm: "trilateration" }));
  s.followRoute(E.ROUTES.patrol.points, true);
  run(s, 5000);
  const last = s.hist.xy[s.hist.xy.length - 1];
  const err = s.hist.err[s.hist.err.length - 1][1];
  assert.ok(Math.abs(err - Math.hypot(last[1] - last[3], last[2] - last[4])) < 1e-9);
  assert.ok(Math.abs(s.estimate.error - err) < 1e-9);
});

// 9: model compatibility
test("fingerprint models are invalidated when anchors move and valid again after retraining", () => {
  const s = sim();
  s.train();
  assert.ok(s.modelCompatible());
  assert.equal(s.models.anchorIds.length, 3);
  s.placeDevice("sp2", 6, 12);
  assert.ok(!s.modelCompatible());
  const r = E.localize("rf", [{ id: "sp2", x: 6, y: 12, rssi: -60 }], { floor: E.FLOOR, txPower: -59, n: 2.2, models: s.models, signature: s.signature() });
  assert.equal(r.ok, false);
  assert.match(r.reason, /retrain/);
  s.train();
  assert.ok(s.modelCompatible());
  assert.equal(s.models.version, 2);
});

test("runtime disconnects keep the model valid; adding an anchor invalidates it", () => {
  const s = sim();
  s.train();
  s.device("lt1").connected = false;
  assert.ok(s.modelCompatible());
  const cfg = E.cloneConfig(s.cfg);
  cfg.devices.push(E.device("lt3", "Laptop 3", "laptop", "anchor", 20, 3));
  s.setConfig(cfg);
  assert.ok(!s.modelCompatible());
});

test("simulation-trained fingerprint models localise on their own synthetic data", () => {
  const cfg = cfgWithEnv({ noiseEnabled: true });
  cfg.devices.push(E.device("lt3", "Laptop 3", "laptop", "anchor", 21, 2));
  const m = E.trainModels(cfg, E.FLOOR);
  assert.ok(m.samples > 1000);
  assert.match(m.label, /Simulation-trained/);
  // held-out survey with a different seed
  const test = E.generateFingerprints(Object.assign({}, cfg, { env: Object.assign({}, cfg.env, { seed: 999 }) }), E.FLOOR, { spacing: 1.7, samplesPerPoint: 1 });
  let ek = 0, er = 0;
  test.X.forEach((row, i) => {
    const k = E.predictKnn(m.knn, row), r = E.predictForest(m.rf, row);
    ek += E.dist(k.x, k.y, test.Y[i][0], test.Y[i][1]);
    er += E.dist(r.x, r.y, test.Y[i][0], test.Y[i][1]);
  });
  ek /= test.X.length; er /= test.X.length;
  // sanity bound only: random guessing on a 24 x 14 m floor averages ~9 m
  assert.ok(ek < 4 && er < 4, `knn ${ek.toFixed(2)} m, rf ${er.toFixed(2)} m`);
});

// 10: lifecycle (engine part; UI buttons map onto these states)
test("step does nothing unless running; reset clears history", () => {
  const s = new E.Simulation(E.defaultConfig());
  s.step(1000);
  assert.equal(s.t, 0);
  s.state = "running"; run(s, 2000);
  assert.ok(s.t >= 2000 && s.hist.truth.length > 0);
  s.state = "paused"; const t = s.t; s.step(500);
  assert.equal(s.t, t);
  s.reset();
  assert.equal(s.t, 0);
  assert.equal(s.hist.truth.length, 0);
  assert.equal(s.state, "stopped");
});

// 11: scenarios
test("all predefined scenarios validate and run", () => {
  for (const sc of E.SCENARIOS) {
    const { cfg, route, timeline } = E.scenarioConfig(sc.id);
    const v = E.validateConfig(cfg);
    assert.ok(v.ok, `scenario ${sc.id}: ${v.errors.join("; ")}`);
    const s = sim(cfg);
    s.timeline = timeline;
    if (route) s.followRoute(E.ROUTES[route].points, true);
    s.train();
    run(s, 30000, 100);
    assert.ok(s.hist.est.length > 50, `scenario ${sc.id} produced estimates`);
  }
  const s2 = E.scenarioConfig(2).cfg;
  assert.equal(s2.devices.find((d) => d.id === "lt1").role, "asset");
  assert.equal(s2.devices.find((d) => d.id === "sp1").role, "anchor");
});

test("scenario 3 disconnects and reconnects Laptop 1 on its timeline", () => {
  const { cfg, route, timeline } = E.scenarioConfig(3);
  const s = sim(cfg);
  s.timeline = timeline;
  s.followRoute(E.ROUTES[route].points, true);
  run(s, 12000, 100);
  assert.equal(s.device("lt1").connected, false);
  assert.ok(!s.gatewayObservations().some((o) => o.id === "lt1"));
  run(s, 14000, 100);
  assert.equal(s.device("lt1").connected, true);
});

// 12: geofence
test("restricted-zone alert fires when the estimate enters the restricted room", () => {
  const { cfg } = E.scenarioConfig(6);
  cfg.devices.push(E.device("lt3", "Laptop 3", "laptop", "anchor", 21, 1.5)); // anchor inside the server room
  Object.assign(cfg.env, { noiseEnabled: false, packetLossEnabled: false, algorithm: "trilateration" });
  const s = sim(cfg);
  s.placeDevice("sp1", 21, 2.5);
  run(s, 3000);
  assert.ok(s.alerts.length >= 1, "alert fired");
  assert.equal(s.alerts[0].type, "zone_violation");
  assert.equal(s.alerts[0].roomId, "server");
  assert.equal(s.metrics().activeAlerts, 1);
  s.placeDevice("sp1", 3, 3);
  run(s, 4000);
  assert.equal(s.metrics().activeAlerts, 0, "alert clears after leaving");
});

test("no alert when no room is restricted", () => {
  const { cfg } = E.scenarioConfig(6);
  cfg.restrictedRooms = [];
  cfg.env.algorithm = "trilateration";
  const s = sim(cfg);
  s.placeDevice("sp1", 21, 2.5);
  run(s, 3000);
  assert.equal(s.alerts.length, 0);
});

// 16: validation messages
test("invalid configurations produce understandable messages", () => {
  const noAsset = E.defaultConfig();
  noAsset.devices.find((d) => d.id === "sp1").role = "anchor";
  assert.match(E.validateConfig(noAsset).errors.join(" "), /Moving asset/);

  const noGw = E.defaultConfig();
  noGw.devices.find((d) => d.id === "lt2").role = "anchor";
  assert.match(E.validateConfig(noGw).errors.join(" "), /Gateway/);

  const few = E.defaultConfig();
  few.devices.find((d) => d.id === "sp2").role = "inactive";
  const v = E.validateConfig(few);
  assert.ok(v.ok);
  assert.match(v.warnings.join(" "), /Trilateration needs 3/);

  const bleOff = E.defaultConfig();
  bleOff.devices.find((d) => d.id === "sp1").ble = false;
  assert.match(E.validateConfig(bleOff).errors.join(" "), /Bluetooth disabled/);

  const twoAssets = E.defaultConfig();
  twoAssets.devices.find((d) => d.id === "sp2").role = "asset";
  assert.match(E.validateConfig(twoAssets).errors.join(" "), /More than one/);

  const badScan = E.defaultConfig();
  badScan.devices[1].scanMs = 10;
  assert.match(E.validateConfig(badScan).errors.join(" "), /scanning interval/);
});

test("architecture view follows role assignments", () => {
  const cfg = E.defaultConfig();
  let a = E.architecture(cfg);
  assert.equal(a.asset.name, "Smartphone 1");
  assert.equal(a.gateway.name, "Laptop 2");
  assert.deepEqual(a.anchors.map((x) => x.name).sort(), ["Laptop 1", "Laptop 2", "Smartphone 2"]);
  E.assignRole(cfg, "lt1", "asset");
  a = E.architecture(cfg);
  assert.equal(a.asset.name, "Laptop 1");
  assert.ok(a.anchors.some((x) => x.name === "Smartphone 1"));
});

test("compare mode scores every algorithm on identical observations", () => {
  const s = sim();
  s.train();
  s.followRoute(E.ROUTES.patrol.points, true);
  run(s, 20000, 100);
  const sum = s.algorithmSummary();
  for (const k of Object.keys(E.ALGORITHMS)) assert.ok(sum[k].n > 20, `${k} scored`);
  const ns = Object.values(sum).map((v) => v.n);
  assert.equal(Math.max(...ns), Math.min(...ns), "same number of inferences for every algorithm");
});

test("ML algorithm without a trained model reports a reason instead of an estimate", () => {
  const s = sim(); // default algorithm is the simulation-trained Random Forest
  run(s, 2000);
  assert.equal(s.estimate.ok, false);
  assert.match(s.estimate.reason, /not trained/);
  s.train();
  run(s, 1000);
  assert.equal(s.estimate.ok, true);
});
