"""ML11-ML15, ML19-ML22, ML25, ML30 against the REAL exported bundle (skipped until it exists)."""
import json
import math
import subprocess
import sys

import joblib
import numpy as np
from conftest import ARTIFACT, ML, needs_artifact, needs_raw

from bleloc.dataset import sha256_file

REQUIRED = ("anchor_ids", "preprocessing", "version", "coordinate_frame", "predictor")


@needs_artifact
def test_ml19_bundle_layout_and_checksum(metadata):
    b = joblib.load(ARTIFACT)
    assert all(k in b for k in REQUIRED)
    assert b["anchor_ids"] == [f"WAP{i}" for i in range(1, 16)] == b["predictor"].anchor_ids
    assert b["version"] == metadata["version"]
    assert sha256_file(ARTIFACT) == metadata["model_sha256"]
    assert b["preprocessing"]["owner"].startswith("predictor")


@needs_artifact
@needs_raw
def test_ml20_ml21_fresh_process_load_matches_training_predictions(metadata, ds):
    """Load in a NEW interpreter (no training modules imported) and compare with predictions saved at export."""
    test_devices = metadata["training"]["held_out_test_devices"]
    rows = ds.rssi_matrix()[np.isin(ds.device.astype(str), test_devices)][:50]
    code = ("import joblib,json,sys,numpy as np;b=joblib.load(sys.argv[1]);R=np.array(json.loads(sys.stdin.read()));"
            "o=b['predictor'].predict_matrix(R);print(json.dumps({'xy':o['xy'].round(6).tolist(),"
            "'room':[str(r) for r in o['room']],'confidence':o['confidence'].round(6).tolist()}))")
    res = subprocess.run([sys.executable, "-c", code, str(ARTIFACT)], input=json.dumps(np.where(np.isnan(rows), None, rows).tolist()).replace("null", "NaN"),
                         capture_output=True, text=True, cwd=str(ML), timeout=300)
    assert res.returncode == 0, res.stderr
    fresh = json.loads(res.stdout)
    assert np.allclose(fresh["xy"], metadata["parity"]["xy"], atol=1e-6)
    assert fresh["room"] == metadata["parity"]["room"]
    assert np.allclose(fresh["confidence"], metadata["parity"]["confidence"], atol=1e-6)


@needs_artifact
@needs_raw
def test_ml22_ml25_ml30_real_bundle_dict_api(ds):
    p = joblib.load(ARTIFACT)["predictor"]
    R = ds.rssi_matrix()[:200]
    for r in R:
        d = {a: (None if np.isnan(v) else float(v)) for a, v in zip(p.anchor_ids, r)}
        if all(v is None for v in d.values()):
            continue
        out = p.predict(d)
        rev = p.predict(dict(reversed(list(d.items()))))
        assert out == rev
        assert set(out) == {"x", "y", "room_id", "confidence", "confidence_kind"}  # no labels/ground truth
        assert math.isfinite(out["x"]) and math.isfinite(out["y"]) and isinstance(out["room_id"], str)
        assert out["confidence_kind"] == "calibrated_probability" and 0 <= out["confidence"] <= 1
        assert out["room_id"] in set(ds.room.astype(str))


@needs_artifact
def test_ml11_ml12_reproducible_results_recorded(metadata):
    m = metadata["evaluation"]["test_A_device_holdout"]
    assert 0 <= m["classification"]["accuracy"] <= 1 and m["regression"]["mean_error_m"] >= 0
    assert metadata["dataset"]["published_checksums_verified"] is True
    assert set(metadata["training"]["trained_on_devices"]).isdisjoint(metadata["training"]["held_out_test_devices"])


@needs_artifact
def test_ml21_repeated_predictions_are_bit_identical():
    """Parallel tree reduction made identical calls differ in the last bit; the predictor forces n_jobs=1."""
    p = joblib.load(ARTIFACT)["predictor"]
    d = {"WAP1": -85.0, "WAP11": -76.0, "WAP12": -93.0, "WAP13": -87.0}
    outs = {repr(p.predict(d)) for _ in range(30)}
    assert len(outs) == 1
