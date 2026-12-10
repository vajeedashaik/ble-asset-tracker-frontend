"""Exported predictor: the ONLY object the backend calls. Runtime module (numpy + scikit-learn).

Backend contract (backend/app/model_adapter.py):
    predictor.predict(rssi: dict[str, float | None]) -> {x, y, room_id, confidence, confidence_kind}
The backend already orders keys by bundle["anchor_ids"] and fills absent anchors with None; this class re-orders
again internally so dictionary insertion order can never change a prediction, and it owns ALL preprocessing
(feature building, imputation, scaling inside sklearn pipelines). Nothing is applied twice: the bundle's
"preprocessing" entry is a description, not an object the backend executes.

Input policy (documented in MODEL_CARD.md):
  - None / missing key / the dataset sentinel -105 -> anchor not observed
  - unknown anchor id -> ValueError
  - non-numeric, bool, NaN/inf, or outside [-127, 0] dBm -> ValueError
  - no anchor observed at all -> ValueError (no location can be inferred; never a fabricated position)
"""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .features import FeatureBuilder

RSSI_MIN, RSSI_MAX = -127.0, 0.0
VALID_KINDS = ("unavailable", "uncalibrated_score", "calibrated_probability")


class InvalidInputError(ValueError):
    pass


def single_threaded(obj: Any, _seen: set[int] | None = None) -> None:
    """Set n_jobs=1 on every fitted estimator reachable from obj (pipelines, calibration folds, multi-output
    wrappers, label-encoding wrappers). Parallel tree reduction (n_jobs=-1) sums in a varying order, which makes
    repeated predictions differ in the last float bit; single-threaded inference is deterministic and cheaper
    for one sample at a time."""
    seen = _seen if _seen is not None else set()
    if obj is None or id(obj) in seen or isinstance(obj, (str, bytes, int, float, np.ndarray)):
        return
    seen.add(id(obj))
    if hasattr(obj, "n_jobs"):
        try:
            obj.n_jobs = 1
        except AttributeError:
            pass
    for name in ("estimator", "est_", "steps", "estimators_", "calibrated_classifiers_", "base_estimator"):
        child = getattr(obj, name, None)
        if isinstance(child, (list, tuple)):
            for c in child:
                single_threaded(c[1] if isinstance(c, tuple) else c, seen)
        elif child is not None and not isinstance(child, np.ndarray):
            single_threaded(child, seen)


class LocalizationPredictor:
    def __init__(self, anchor_ids: list[str], features: FeatureBuilder, room_model: Any, xy_model: Any,
                 room_confidence_kind: str = "unavailable", sentinel: float | None = -105.0,
                 version: str = "0", description: str = "") -> None:
        if room_confidence_kind not in VALID_KINDS:
            raise ValueError("invalid confidence kind")
        self.anchor_ids = list(anchor_ids)
        self.features = features
        self.room_model = room_model
        self.xy_model = xy_model
        self.room_confidence_kind = room_confidence_kind
        self.sentinel = sentinel
        self.version = version
        self.description = description
        single_threaded(self.room_model)
        single_threaded(self.xy_model)

    # ------------------------------------------------------------------ input handling
    def __setstate__(self, state: dict) -> None:  # bundles saved before this change are fixed on load too
        self.__dict__.update(state)
        single_threaded(self.room_model)
        single_threaded(self.xy_model)

    def to_vector(self, rssi: Mapping[str, Any]) -> np.ndarray:
        if not isinstance(rssi, Mapping):
            raise InvalidInputError("rssi must be a mapping of anchor id -> dBm or None")
        unknown = sorted(set(rssi) - set(self.anchor_ids))
        if unknown:
            raise InvalidInputError(f"unknown anchor ids: {unknown}")
        vec = np.full(len(self.anchor_ids), np.nan)
        for i, a in enumerate(self.anchor_ids):
            v = rssi.get(a)
            if v is None:
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float, np.integer, np.floating)):
                raise InvalidInputError(f"{a}: RSSI must be a number or None")
            v = float(v)
            if not math.isfinite(v):
                raise InvalidInputError(f"{a}: RSSI must be finite")
            if self.sentinel is not None and v == self.sentinel:
                continue
            if not RSSI_MIN <= v <= RSSI_MAX:
                raise InvalidInputError(f"{a}: RSSI {v} outside [{RSSI_MIN}, {RSSI_MAX}] dBm")
            vec[i] = v
        if np.isnan(vec).all():
            raise InvalidInputError("no anchor observed; location cannot be inferred")
        return vec

    # ------------------------------------------------------------------ inference
    def predict_matrix(self, rssi: np.ndarray) -> dict[str, np.ndarray]:
        """Batch prediction on an (n, n_anchors) NaN-for-missing matrix in self.anchor_ids order."""
        feats = self.features.transform(rssi)
        xy = np.asarray(self.xy_model.predict(feats), dtype=float).reshape(-1, 2)
        out: dict[str, np.ndarray] = {"xy": xy}
        if hasattr(self.room_model, "predict_proba"):
            proba = self.room_model.predict_proba(feats)
            classes = np.asarray(self.room_model.classes_)
            idx = proba.argmax(axis=1)
            out["room"] = classes[idx]
            out["confidence"] = proba[np.arange(len(idx)), idx]
        else:
            out["room"] = np.asarray(self.room_model.predict(feats))
            out["confidence"] = np.full(len(out["room"]), np.nan)
        return out

    def predict(self, rssi: Mapping[str, Any]) -> dict[str, Any]:
        r = self.predict_matrix(self.to_vector(rssi)[None, :])
        x, y = float(r["xy"][0, 0]), float(r["xy"][0, 1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise RuntimeError("model produced a non-finite coordinate")
        conf = float(r["confidence"][0])
        kind = self.room_confidence_kind
        if kind == "unavailable" or not math.isfinite(conf):
            conf, kind = None, "unavailable"
        else:
            conf = min(1.0, max(0.0, conf))
        return {"x": x, "y": y, "room_id": str(r["room"][0]), "confidence": conf, "confidence_kind": kind}
