/* Trains the simulation fingerprint models off the UI thread so the floor animation never stalls. */
/* global importScripts, SimEngine */
importScripts("engine.js");
self.onmessage = (e) => {
  const { id, cfg, version } = e.data;
  try {
    const models = SimEngine.trainModels(cfg, SimEngine.FLOOR, version);
    self.postMessage({ id, models });
  } catch (err) {
    self.postMessage({ id, error: String(err && err.message || err) });
  }
};
