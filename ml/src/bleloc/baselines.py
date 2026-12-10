"""Traditional baselines. All parameters are fitted on TRAINING rows only (never test ground truth).

NearestAnchor : position = published position of the strongest observed anchor; room = majority training room
                among training samples whose strongest anchor is that anchor.
Trilateration : log-distance path loss RSSI = P0 - 10 n log10(d), (P0, n) fitted by least squares on training
                (sample, anchor) pairs using true training positions; position by nonlinear least squares over
                observed anchors (>= 3), initialised at the RSSI-weighted anchor centroid. With < 3 observed
                anchors trilateration is under-determined: the weighted centroid is returned and counted.
                Room = room of the nearest training reference position.
KNN fingerprinting is provided by models.py (sklearn KNeighbors*).
"""
from __future__ import annotations

from collections import Counter

import numpy as np
from scipy.optimize import least_squares


def _strongest(rssi: np.ndarray) -> np.ndarray:
    filled = np.where(np.isnan(rssi), -np.inf, rssi)
    return filled.argmax(axis=1)


class NearestAnchor:
    def __init__(self, anchor_xy: np.ndarray) -> None:
        self.anchor_xy = np.asarray(anchor_xy, float)

    def fit(self, rssi: np.ndarray, rooms: np.ndarray) -> "NearestAnchor":
        idx = _strongest(rssi)
        overall = Counter(map(str, rooms)).most_common(1)[0][0]
        self.anchor_room_ = {}
        for a in range(len(self.anchor_xy)):
            r = [str(x) for x, i in zip(rooms, idx) if i == a]
            self.anchor_room_[a] = Counter(r).most_common(1)[0][0] if r else overall
        return self

    def predict(self, rssi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        idx = _strongest(rssi)
        return self.anchor_xy[idx], np.array([self.anchor_room_[i] for i in idx])


class Trilateration:
    def __init__(self, anchor_xy: np.ndarray, min_distance: float = 0.5) -> None:
        self.anchor_xy = np.asarray(anchor_xy, float)
        self.min_distance = min_distance

    def fit(self, rssi: np.ndarray, xy: np.ndarray, rooms: np.ndarray) -> "Trilateration":
        rows, cols = np.nonzero(~np.isnan(rssi))
        d = np.linalg.norm(xy[rows] - self.anchor_xy[cols], axis=1).clip(self.min_distance)
        A = np.column_stack([np.ones_like(d), -10 * np.log10(d)])
        (self.p0_, self.n_), *_ = np.linalg.lstsq(A, rssi[rows, cols], rcond=None)
        resid = rssi[rows, cols] - A @ np.array([self.p0_, self.n_])
        self.fit_rmse_db_ = float(np.sqrt((resid ** 2).mean()))
        pos = {}
        for p, r in zip(map(tuple, xy), map(str, rooms)):
            pos.setdefault(p, r)
        self.ref_xy_ = np.array(list(pos.keys()))
        self.ref_room_ = np.array(list(pos.values()))
        return self

    def _distance(self, r: np.ndarray) -> np.ndarray:
        n = self.n_ if self.n_ > 0.1 else 0.1
        return 10 ** ((self.p0_ - r) / (10 * n))

    def predict(self, rssi: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
        out = np.zeros((len(rssi), 2))
        underdetermined = 0
        for i, row in enumerate(rssi):
            m = ~np.isnan(row)
            anchors = self.anchor_xy[m]
            w = 10 ** (row[m] / 10.0)  # linear power weights
            centroid = (anchors * w[:, None]).sum(0) / w.sum()
            if m.sum() < 3:
                out[i] = centroid
                underdetermined += 1
                continue
            dist = self._distance(row[m])
            res = least_squares(lambda p: np.linalg.norm(anchors - p, axis=1) - dist, centroid, method="lm")
            out[i] = res.x if np.all(np.isfinite(res.x)) else centroid
        nearest = np.argmin(((out[:, None, :] - self.ref_xy_[None, :, :]) ** 2).sum(-1), axis=1)
        return out, self.ref_room_[nearest], underdetermined
