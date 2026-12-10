"""End-to-end, reproducible training + evaluation + export.

Usage (from ml/, with ml/.venv):
    python -m bleloc.train --raw ../backend/data/raw/mendeley_3v9mcsvcd2 --config configs/default.json

Protocol (details in ML_TEST_REPORT.md / MODEL_CARD.md):
  1. Scenario A split: 3 test devices held out (seeded). Never used for any selection.
  2. Feature study + per-family hyperparameter search: GroupKFold over the 8 development devices.
     Room model params chosen by CV macro-F1, X/Y model params by CV mean error.
  3. Final family chosen from CV results (+ size/latency), NOT from test results.
  4. Room-probability calibration (sigmoid) with device-grouped out-of-fold predictions on development devices.
  5. Report on test devices; also Scenario B (unseen positions) and C (random, diagnostic only).
  6. Synthetic robustness (missing anchors, noise), latency/size, simulated-trajectory smoothing.
  7. Export bundle trained on development devices only (test devices stay unseen for the replay demo).
"""
from __future__ import annotations

import argparse
import io
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV

from . import __version__
from .baselines import NearestAnchor, Trilateration
from .dataset import DATASET_DOI, DATASET_ID, DATASET_URL, LICENSE, SENTINEL, load_dataset, sha256_file
from .evaluation import (assert_disjoint, classification_metrics, device_holdout, euclidean_errors,
                         expected_calibration_error, group_folds, position_holdout, random_split,
                         regression_metrics)
from .features import FeatureBuilder
from .models import GRIDS, build
from .predictor import LocalizationPredictor
from .robustness import add_noise, drop_observed
from .smoothing import EMA, Kalman, MovingAverage, smooth_sequence

COORDINATE_FRAME = ("mendeley-3v9mcsvcd2 floor-local X/Y exactly as published (same frame as APS_Positions.txt; "
                    "x right, y up assumed). The dataset authors do not state the unit; values are treated as metres.")
FEATURE_CONFIGS = {
    "fixed_-110+indicators": dict(missing="fixed", fill_value=-110.0, indicators=True),
    "fixed_-110": dict(missing="fixed", fill_value=-110.0, indicators=False),
    "median+indicators": dict(missing="median", indicators=True),
    "fixed_-110+indicators+extended": dict(missing="fixed", fill_value=-110.0, indicators=True, feature_set="extended"),
}


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def model_size_bytes(obj) -> int:
    buf = io.BytesIO()
    joblib.dump(obj, buf, compress=3)
    return buf.tell()


def fit_family(family, room_params, xy_params, fcfg, R, room, xy, seed):
    fb = FeatureBuilder(**fcfg).fit(R)
    F = fb.transform(R)
    rm, _ = build(family, room_params, seed)
    _, xm = build(family, xy_params, seed)
    t0 = time.perf_counter()
    rm.fit(F, room)
    xm.fit(F, xy)
    return fb, rm, xm, time.perf_counter() - t0


def cv_scores(family, params, fcfg, R, room, xy, folds, seed) -> dict:
    f1s, errs = [], []
    for tr, va in folds:
        fb, rm, xm, _ = fit_family(family, params, params, fcfg, R[tr], room[tr], xy[tr], seed)
        Fv = fb.transform(R[va])
        f1s.append(classification_metrics(room[va], rm.predict(Fv))["macro_f1"])
        errs.append(float(euclidean_errors(xy[va], xm.predict(Fv)).mean()))
    return {"cv_macro_f1": float(np.mean(f1s)), "cv_macro_f1_std": float(np.std(f1s)),
            "cv_mean_error_m": float(np.mean(errs)), "cv_mean_error_std": float(np.std(errs))}


def evaluate_predictor(pred: LocalizationPredictor, R, room, xy) -> dict:
    out = pred.predict_matrix(R)
    return {"classification": classification_metrics(room, out["room"]),
            "regression": regression_metrics(xy, out["xy"]), "_out": out}


def latency_ms(pred: LocalizationPredictor, R: np.ndarray, n: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    rows = R[rng.choice(len(R), size=min(n, len(R)), replace=False)]
    dicts = [{a: (None if np.isnan(v) else float(v)) for a, v in zip(pred.anchor_ids, r)} for r in rows]
    for d in dicts[:20]:
        pred.predict(d)  # warm-up
    t = []
    for d in dicts:
        t0 = time.perf_counter()
        pred.predict(d)
        t.append((time.perf_counter() - t0) * 1000)
    return {"median_ms": float(np.median(t)), "p95_ms": float(np.percentile(t, 95)), "n": len(t),
            "scope": "model-only: LocalizationPredictor.predict(dict) single sample, in-process, after warm-up"}


def simulate_trajectories(pred, ds, test_mask, n_traj, steps, seed) -> dict:
    """SIMULATED walks over reference positions (<= 3.5 m hops, dwell allowed); at each step a REAL held-out
    fingerprint recorded at that position is predicted. Not a measured trajectory."""
    rng = np.random.default_rng(seed)
    df = ds.df[test_mask].reset_index(drop=True)
    R = ds.rssi_matrix()[test_mask]
    pos = df.groupby("LABEL")[["X", "Y"]].first()
    labels, P = pos.index.to_numpy(), pos.to_numpy(float)
    rows_by_label = {l: np.flatnonzero(df.LABEL.to_numpy() == l) for l in labels}
    D = np.linalg.norm(P[:, None] - P[None], axis=-1)
    filters = {"raw": None, "moving_average_3": MovingAverage(3), "ema_0.5": EMA(0.5), "kalman": Kalman(q=0.5, r=2.5)}
    errs = {k: [] for k in filters}
    jitter = {k: [] for k in filters}
    example = None
    for t in range(n_traj):
        i = rng.integers(len(labels))
        path = []
        for _ in range(steps):
            path.append(i)
            nbr = np.flatnonzero((D[i] <= 3.5))
            i = rng.choice(nbr)
        truth = P[path]
        fp = np.array([R[rng.choice(rows_by_label[labels[j]])] for j in path])
        raw = pred.predict_matrix(fp)["xy"]
        for k, f in filters.items():
            est = raw if f is None else smooth_sequence(f, raw, asset_id=f"sim-{t}")
            errs[k].append(euclidean_errors(truth, est))
            # jitter = mean |estimated step - true step| (motion not explained by true movement)
            jitter[k].append(np.linalg.norm(np.diff(est, axis=0) - np.diff(truth, axis=0), axis=1))
            if t == 0:
                example = example or {}
                example[k] = est.tolist()
        if t == 0:
            example["truth"] = truth.tolist()
    return {"label": "SIMULATED trajectories over real held-out fingerprints (stationary dataset)",
            "n_trajectories": n_traj, "steps": steps,
            "results": {k: {"mean_error_m": float(np.concatenate(errs[k]).mean()),
                            "p90_error_m": float(np.percentile(np.concatenate(errs[k]), 90)),
                            "mean_jitter_m": float(np.concatenate(jitter[k]).mean())} for k in filters},
            "example": example}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, type=Path)
    ap.add_argument("--config", default=Path("configs/default.json"), type=Path)
    ap.add_argument("--out", default=Path("reports"), type=Path)
    ap.add_argument("--artifacts", default=Path("artifacts"), type=Path)
    a = ap.parse_args(argv)
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    seed = cfg["seed"]
    families = cfg["families"]
    (a.out / "metrics").mkdir(parents=True, exist_ok=True)
    (a.out / "experiments").mkdir(parents=True, exist_ok=True)
    a.artifacts.mkdir(parents=True, exist_ok=True)
    np.random.seed(seed)

    ds = load_dataset(a.raw)
    log(f"dataset {DATASET_ID}: {len(ds.df)} rows, {len(ds.anchor_ids)} anchors, checksum_ok={ds.checksum_ok}")
    # Rows with no visible anchor carry no evidence; the predictor rejects them (InvalidInputError) and the
    # backend preparation drops them, so they are excluded here too (6 rows in v1 of the dataset).
    visible = ~np.isnan(ds.rssi_matrix()).all(axis=1)
    n_dropped = int((~visible).sum())
    ds.df = ds.df[visible].reset_index(drop=True)
    log(f"excluded {n_dropped} rows with no visible anchor; {len(ds.df)} rows used")
    R, room, xy, dev, lab = ds.rssi_matrix(), ds.room.astype(str), ds.xy, ds.device.astype(str), ds.label.astype(str)
    anchor_xy = np.array([ds.anchor_positions[x] for x in ds.anchor_ids])

    # ---------------------------------------------------------------- splits
    dev_devices, test_devices = device_holdout(dev, cfg["n_test_devices"], seed)
    trm, tem = np.isin(dev, dev_devices), np.isin(dev, test_devices)
    assert_disjoint(dev[trm], dev[tem], "device")
    folds = group_folds(dev[trm], cfg["cv_folds"])
    for tr, va in folds:
        assert_disjoint(dev[trm][tr], dev[trm][va], "device (CV)")
    held_pos = position_holdout(lab, room, cfg["position_holdout_frac"], seed)
    pbm = np.isin(lab, held_pos)
    assert_disjoint(lab[~pbm], lab[pbm], "position")
    rtr, rte = random_split(len(R), cfg["random_test_frac"], seed)
    splits = {"seed": seed, "scenario_A_device_holdout": {"dev_devices": dev_devices, "test_devices": test_devices,
                                                          "n_dev_rows": int(trm.sum()), "n_test_rows": int(tem.sum()),
                                                          "cv": f"GroupKFold({cfg['cv_folds']}) over dev devices"},
              "scenario_B_position_holdout": {"held_out_labels": held_pos, "n_train_rows": int((~pbm).sum()),
                                              "n_test_rows": int(pbm.sum())},
              "scenario_C_random_rows": {"test_frac": cfg["random_test_frac"], "n_test_rows": len(rte),
                                         "note": "DIAGNOSTIC ONLY: repeated fingerprints of a position leak"}}
    (a.out / "experiments" / "splits.json").write_text(json.dumps(splits, indent=2), encoding="utf-8")
    log(f"test devices {test_devices}; position holdout {len(held_pos)} labels")
    Rd, roomd, xyd = R[trm], room[trm], xy[trm]

    # ---------------------------------------------------------------- feature study (CV only)
    study = []
    for fname, fcfg in FEATURE_CONFIGS.items():
        for fam, params in (("knn", {"k": 7, "weights": "distance"}),
                            ("rf", {"n_estimators": 200, "max_depth": None, "min_samples_leaf": 1})):
            s = cv_scores(fam, params, fcfg, Rd, roomd, xyd, folds, seed)
            study.append({"features": fname, "family": fam, **s})
            log(f"feature study {fname:34s} {fam}: F1 {s['cv_macro_f1']:.3f} err {s['cv_mean_error_m']:.2f} m")
    st = pd.DataFrame(study)
    st["rank"] = st.groupby("family").cv_macro_f1.rank(ascending=False) + st.groupby("family").cv_mean_error_m.rank()
    best_fname = st.groupby("features")["rank"].sum().idxmin()
    fcfg = FEATURE_CONFIGS[best_fname]
    st.to_csv(a.out / "experiments" / "feature_study_cv.csv", index=False)
    log(f"selected feature configuration: {best_fname}")

    # ---------------------------------------------------------------- hyperparameter search (CV only)
    search, best = [], {}
    for fam in families:
        rows = []
        for params in GRIDS[fam]:
            t0 = time.perf_counter()
            s = cv_scores(fam, params, fcfg, Rd, roomd, xyd, folds, seed)
            rows.append({"family": fam, "params": json.dumps(params), **s, "cv_seconds": time.perf_counter() - t0})
            log(f"  {fam} {params}: F1 {s['cv_macro_f1']:.3f} err {s['cv_mean_error_m']:.2f} m")
        df_f = pd.DataFrame(rows)
        rbest = df_f.loc[df_f.cv_macro_f1.idxmax()]
        xbest = df_f.loc[df_f.cv_mean_error_m.idxmin()]
        best[fam] = {"room_params": json.loads(rbest.params), "xy_params": json.loads(xbest.params),
                     "cv_macro_f1": float(rbest.cv_macro_f1), "cv_mean_error_m": float(xbest.cv_mean_error_m)}
        search += rows
    pd.DataFrame(search).to_csv(a.out / "experiments" / "hyperparameter_search_cv.csv", index=False)

    # ---------------------------------------------------------------- fit on dev, measure size/latency, test eval
    results, predictors = {}, {}
    for fam in families:
        b = best[fam]
        fb, rm, xm, fit_s = fit_family(fam, b["room_params"], b["xy_params"], fcfg, Rd, roomd, xyd, seed)
        p = LocalizationPredictor(ds.anchor_ids, fb, rm, xm, "uncalibrated_score", sentinel=SENTINEL)
        ev = evaluate_predictor(p, R[tem], room[tem], xy[tem])
        results[fam] = {**b, "fit_seconds": fit_s, "size_bytes": model_size_bytes(p),
                        "latency": latency_ms(p, R[tem], cfg["latency_samples"], seed),
                        "test_A": {k: v for k, v in ev.items() if k != "_out"}}
        predictors[fam] = p
        log(f"{fam}: test acc {ev['classification']['accuracy']:.3f} F1 {ev['classification']['macro_f1']:.3f} "
            f"mean err {ev['regression']['mean_error_m']:.2f} m size {results[fam]['size_bytes']/1e6:.2f} MB")

    # baselines (fit on dev rows, evaluated on test devices)
    na = NearestAnchor(anchor_xy).fit(Rd, roomd)
    na_xy, na_room = na.predict(R[tem])
    tri = Trilateration(anchor_xy).fit(Rd, xyd, roomd)
    tri_xy, tri_room, under = tri.predict(R[tem])
    baselines = {
        "nearest_anchor": {"test_A": {"classification": classification_metrics(room[tem], na_room),
                                      "regression": regression_metrics(xy[tem], na_xy)}},
        "trilateration": {"test_A": {"classification": classification_metrics(room[tem], tri_room),
                                     "regression": regression_metrics(xy[tem], tri_xy)},
                          "path_loss": {"P0_dbm": float(tri.p0_), "n": float(tri.n_), "fit_rmse_db": tri.fit_rmse_db_},
                          "underdetermined_fraction": under / int(tem.sum())},
    }
    log(f"baselines: nearest-anchor err {baselines['nearest_anchor']['test_A']['regression']['mean_error_m']:.2f} m; "
        f"trilateration err {baselines['trilateration']['test_A']['regression']['mean_error_m']:.2f} m "
        f"(P0={tri.p0_:.1f}, n={tri.n_:.2f}, {under} under-determined)")

    # ---------------------------------------------------------------- model selection (CV + size/latency only)
    cv_tab = pd.DataFrame({f: {"f1": results[f]["cv_macro_f1"], "err": results[f]["cv_mean_error_m"],
                               "size": results[f]["size_bytes"], "lat": results[f]["latency"]["median_ms"]}
                           for f in families}).T
    tol = cfg["selection_tolerance"]
    ok = cv_tab[(cv_tab.f1 >= cv_tab.f1.max() - tol["macro_f1"]) & (cv_tab.err <= cv_tab.err.min() + tol["mean_error_m"])]
    if ok.empty:  # no family is near-best on both tasks: take the best mean CV rank
        ok = cv_tab.assign(r=cv_tab.f1.rank(ascending=False) + cv_tab.err.rank()).nsmallest(1, "r")
    preferred = [f for f in cfg["simplicity_order"] if f in ok.index]
    final_fam = preferred[0]
    selection = {"rule": f"families within {tol['macro_f1']} CV macro-F1 of the best AND within "
                         f"{tol['mean_error_m']} m CV mean error of the best; among those prefer "
                         f"{cfg['simplicity_order']} (simpler/CPU-friendlier first). Test results not used.",
                 "cv_table": cv_tab.round(4).to_dict(orient="index"), "eligible": ok.index.tolist(),
                 "selected": final_fam}
    log(f"selected family: {final_fam} (eligible {ok.index.tolist()})")

    # ---------------------------------------------------------------- calibration of room confidence
    fb, rm, xm = predictors[final_fam].features, predictors[final_fam].room_model, predictors[final_fam].xy_model
    Fd = fb.transform(Rd)
    cal = CalibratedClassifierCV(clone(rm), method="sigmoid", cv=folds, ensemble=False).fit(Fd, roomd)
    uncal_out = predictors[final_fam].predict_matrix(R[tem])
    final = LocalizationPredictor(ds.anchor_ids, fb, cal, xm, "calibrated_probability", sentinel=SENTINEL,
                                  version="", description=f"{final_fam} room classifier (sigmoid-calibrated) + "
                                                          f"{final_fam} X/Y regressor; features: {best_fname}")
    cal_out = final.predict_matrix(R[tem])
    calibration = {
        "method": "sigmoid (Platt), device-grouped out-of-fold predictions on development devices (ensemble=False)",
        "uncalibrated_test_A": expected_calibration_error(room[tem], uncal_out["room"], uncal_out["confidence"]),
        "calibrated_test_A": expected_calibration_error(room[tem], cal_out["room"], cal_out["confidence"]),
        "meaning": "probability that the PREDICTED ROOM is correct; not a coordinate uncertainty",
    }
    final_test = {"classification": classification_metrics(room[tem], cal_out["room"]),
                  "regression": regression_metrics(xy[tem], cal_out["xy"])}
    log(f"calibration ECE uncal {calibration['uncalibrated_test_A']['ece']:.3f} -> cal {calibration['calibrated_test_A']['ece']:.3f}")

    # ---------------------------------------------------------------- scenarios B and C
    scen = {}
    for name, (trm2, tem2) in {"B_unseen_positions": (~pbm, pbm),
                               "C_random_rows_DIAGNOSTIC": (np.isin(np.arange(len(R)), rtr), np.isin(np.arange(len(R)), rte))}.items():
        scen[name] = {}
        for fam in sorted({"knn", "rf", final_fam} & set(families)):
            b = best[fam]
            fb2, rm2, xm2, _ = fit_family(fam, b["room_params"], b["xy_params"], fcfg, R[trm2], room[trm2], xy[trm2], seed)
            p2 = LocalizationPredictor(ds.anchor_ids, fb2, rm2, xm2, "uncalibrated_score")
            ev = evaluate_predictor(p2, R[tem2], room[tem2], xy[tem2])
            scen[name][fam] = {"accuracy": ev["classification"]["accuracy"], "macro_f1": ev["classification"]["macro_f1"],
                               **{k: ev["regression"][k] for k in ("mean_error_m", "median_error_m", "p90_error_m")}}
            log(f"scenario {name} {fam}: acc {scen[name][fam]['accuracy']:.3f} err {scen[name][fam]['mean_error_m']:.2f} m")

    # ---------------------------------------------------------------- robustness (synthetic, scenario A test)
    rob = {"label": "SYNTHETIC perturbations of held-out-device fingerprints", "missing": {}, "noise": {}}
    for fam in sorted({"knn", "rf", final_fam} & set(families)):
        p = final if fam == final_fam else predictors[fam]
        rob["missing"][fam], rob["noise"][fam] = {}, {}
        for k in cfg["missing_levels"]:
            o = p.predict_matrix(drop_observed(R[tem], k, seed))
            rob["missing"][fam][str(k)] = {"accuracy": classification_metrics(room[tem], o["room"])["accuracy"],
                                           "mean_error_m": float(euclidean_errors(xy[tem], o["xy"]).mean())}
        for s in cfg["noise_levels_db"]:
            o = p.predict_matrix(add_noise(R[tem], s, seed))
            rob["noise"][fam][str(s)] = {"accuracy": classification_metrics(room[tem], o["room"])["accuracy"],
                                         "mean_error_m": float(euclidean_errors(xy[tem], o["xy"]).mean())}
    log("robustness done")

    # ---------------------------------------------------------------- smoothing (simulated)
    smoothing = simulate_trajectories(final, ds, tem, cfg["smoothing"]["n_trajectories"], cfg["smoothing"]["steps"], seed)
    log("smoothing: " + ", ".join(f"{k} {v['mean_error_m']:.2f} m/jitter {v['mean_jitter_m']:.2f}"
                                  for k, v in smoothing["results"].items()))

    # ---------------------------------------------------------------- export
    version = f"{__version__}+{final_fam}.{datetime.now(timezone.utc):%Y%m%d}"
    final.version = version
    preprocessing = {"owner": "predictor (applied exactly once inside LocalizationPredictor.predict)",
                     "anchor_order": ds.anchor_ids, "sentinel_dbm_treated_as_missing": SENTINEL,
                     "valid_rssi_range_dbm": [-127, 0], "features": fb.describe(),
                     "scaling": "StandardScaler inside sklearn Pipeline" if final_fam in ("knn", "mlp") else "none (tree model)"}
    bundle = {"anchor_ids": ds.anchor_ids, "preprocessing": preprocessing, "version": version,
              "coordinate_frame": COORDINATE_FRAME, "predictor": final}
    model_path = a.artifacts / "localization_model.joblib"
    joblib.dump(bundle, model_path, compress=3)
    t0 = time.perf_counter()
    joblib.load(model_path)
    load_s = time.perf_counter() - t0
    parity_rows = R[tem][:50]
    parity = final.predict_matrix(parity_rows)
    deps = {"python": platform.python_version(), "platform": platform.platform(), "processor": platform.processor()}
    for mod in ("numpy", "pandas", "sklearn", "scipy", "joblib", "matplotlib", "xgboost"):
        try:
            deps[mod] = __import__(mod).__version__
        except ImportError:
            deps[mod] = None
    final_latency = latency_ms(final, R[tem], cfg["latency_samples"], seed)
    metadata = {
        "version": version, "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "anchor_ids": ds.anchor_ids, "anchor_positions": {k: list(v) for k, v in ds.anchor_positions.items()},
        "preprocessing": preprocessing, "coordinate_frame": COORDINATE_FRAME,
        "rooms": sorted(set(room), key=int), "room_confidence_kind": "calibrated_probability",
        "training": {"family": final_fam, "room_params": best[final_fam]["room_params"],
                     "xy_params": best[final_fam]["xy_params"], "feature_config": best_fname,
                     "trained_on_devices": dev_devices, "held_out_test_devices": test_devices, "seed": seed,
                     "command": "python -m bleloc.train --raw ../backend/data/raw/mendeley_3v9mcsvcd2 --config configs/default.json"},
        "dataset": {"id": DATASET_ID, "doi": DATASET_DOI, "url": DATASET_URL, "license": LICENSE,
                    "checksum": ds.checksum(), "files_sha256": ds.files, "published_checksums_verified": ds.checksum_ok},
        "model_file": model_path.name, "model_sha256": sha256_file(model_path),
        "model_size_bytes": model_path.stat().st_size, "load_seconds": load_s,
        "evaluation": {"test_A_device_holdout": final_test, "calibration": calibration, "latency": final_latency},
        "parity": {"rows": "first 50 rows of the held-out test devices in load order",
                   "xy": parity["xy"].round(6).tolist(), "room": parity["room"].tolist(),
                   "confidence": parity["confidence"].round(6).tolist()},
        "dependencies": deps,
    }
    (a.artifacts / "model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    all_results = {"dataset_checksum": ds.checksum(), "feature_config": best_fname, "families": results,
                   "baselines": baselines, "selection": selection, "final": {"family": final_fam, "test_A": final_test,
                   "calibration": calibration, "latency": final_latency, "size_bytes": model_path.stat().st_size,
                   "load_seconds": load_s}, "scenarios": scen, "robustness": rob, "smoothing": smoothing,
                   "environment": deps}
    (a.out / "metrics" / "results.json").write_text(json.dumps(all_results, indent=2, default=float), encoding="utf-8")
    np.savez_compressed(a.out / "metrics" / "final_test_predictions.npz", xy_true=xy[tem], xy_pred=cal_out["xy"],
                        room_true=room[tem], room_pred=cal_out["room"], confidence=cal_out["confidence"],
                        na_xy=na_xy, tri_xy=tri_xy, **{f"{f}_xy": evaluate_predictor(predictors[f], R[tem], room[tem], xy[tem])["_out"]["xy"] for f in families})
    log(f"exported {model_path} ({model_path.stat().st_size/1e6:.2f} MB), version {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
