"""Controlled SYNTHETIC perturbations of held-out RSSI (not measured environmental change).

drop_observed: per sample, mark k randomly chosen OBSERVED anchors as not observed (at least one stays observed),
               where k is an integer or a fraction of that sample's observed anchors (rounded, min 1 when > 0).
add_noise:     Gaussian noise (std in dB) added to observed values only; missing stays missing; clipped to the
               predictor's valid range [-127, 0] dBm.
"""
from __future__ import annotations

import numpy as np


def drop_observed(rssi: np.ndarray, k: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = rssi.copy()
    for i, row in enumerate(out):
        obs = np.flatnonzero(~np.isnan(row))
        if len(obs) <= 1 or k == 0:
            continue
        n = int(k) if float(k).is_integer() and k >= 1 else max(1, int(round(k * len(obs))))
        n = min(n, len(obs) - 1)
        out[i, rng.choice(obs, size=n, replace=False)] = np.nan
    return out


def add_noise(rssi: np.ndarray, std_db: float, seed: int) -> np.ndarray:
    if std_db == 0:
        return rssi.copy()
    rng = np.random.default_rng(seed)
    noisy = rssi + rng.normal(0, std_db, size=rssi.shape)
    return np.where(np.isnan(rssi), np.nan, np.clip(noisy, -127, 0))
