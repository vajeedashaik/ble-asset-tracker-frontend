"""Measure single-sample inference latency of the EXPORTED bundle as shipped (fresh load, n_jobs=1).
Usage (from ml/): python -m bleloc.benchmark --raw ../backend/data/raw/mendeley_3v9mcsvcd2
Writes reports/metrics/latency_benchmark.json.
"""
from __future__ import annotations

import argparse
import json
import platform
import time
from pathlib import Path

import joblib
import numpy as np

from .dataset import load_dataset


def run(raw: Path, artifact: Path, out: Path, n: int = 1000, seed: int = 42) -> dict:
    t0 = time.perf_counter()
    bundle = joblib.load(artifact)  # trusted local artifact
    load_s = time.perf_counter() - t0
    p = bundle["predictor"]
    meta = json.loads((artifact.parent / "model_metadata.json").read_text(encoding="utf-8"))
    ds = load_dataset(raw)
    R = ds.rssi_matrix()[np.isin(ds.device.astype(str), meta["training"]["held_out_test_devices"])]
    R = R[~np.isnan(R).all(axis=1)]
    idx = np.random.default_rng(seed).choice(len(R), size=min(n, len(R)), replace=False)
    dicts = [{a: (None if np.isnan(v) else float(v)) for a, v in zip(p.anchor_ids, R[i])} for i in idx]
    for d in dicts[:20]:
        p.predict(d)  # warm-up
    t = []
    for d in dicts:
        s = time.perf_counter()
        p.predict(d)
        t.append((time.perf_counter() - s) * 1e3)
    t = np.array(t)
    res = {"scope": "LocalizationPredictor.predict(dict), single sample, in-process, fresh bundle load, after 20 warm-up calls",
           "n": len(t), "median_ms": float(np.median(t)), "p95_ms": float(np.percentile(t, 95)),
           "max_ms": float(t.max()), "mean_ms": float(t.mean()), "bundle_load_seconds": load_s,
           "model_version": bundle["version"], "inference_threads": 1,
           "machine": {"python": platform.python_version(), "platform": platform.platform(),
                       "processor": platform.processor()},
           "not_measured": "ESP32 / Raspberry Pi / any embedded target"}
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, type=Path)
    ap.add_argument("--artifact", default=Path("artifacts/localization_model.joblib"), type=Path)
    ap.add_argument("--out", default=Path("reports/metrics/latency_benchmark.json"), type=Path)
    a = ap.parse_args()
    print(json.dumps(run(a.raw, a.artifact, a.out), indent=2))


if __name__ == "__main__":
    main()
