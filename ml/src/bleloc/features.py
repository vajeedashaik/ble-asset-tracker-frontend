"""Feature construction from per-anchor RSSI. Runtime module: numpy only.

Input is always a float matrix (n, n_anchors) in the bundle's anchor order, NaN = anchor not observed.
Learned state (median imputation values) is fitted on training data only via fit().
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np

FILL_STRATEGIES = ("fixed", "median")
FEATURE_SETS = ("base", "extended")


@dataclass
class FeatureBuilder:
    """missing: 'fixed' replaces NaN with fill_value (below the weakest observed reading) or 'median' uses the
    per-anchor training median of observed values. indicators: add one 0/1 'not observed' column per anchor.
    feature_set 'extended' adds visible-anchor count, max/mean/std of observed RSSI, and RSSI relative to the
    strongest observed anchor."""
    missing: str = "fixed"
    fill_value: float = -110.0
    indicators: bool = True
    feature_set: str = "base"
    medians_: np.ndarray | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.missing not in FILL_STRATEGIES or self.feature_set not in FEATURE_SETS:
            raise ValueError("invalid FeatureBuilder configuration")

    def fit(self, rssi: np.ndarray) -> "FeatureBuilder":
        rssi = np.asarray(rssi, dtype=float)
        if self.missing == "median":
            with warnings.catch_warnings():  # anchors never observed in training fall back to fill_value
                warnings.simplefilter("ignore", RuntimeWarning)
                med = np.nanmedian(rssi, axis=0)
            self.medians_ = np.where(np.isfinite(med), med, self.fill_value)
        return self

    def _fill(self, rssi: np.ndarray) -> np.ndarray:
        if self.missing == "median":
            if self.medians_ is None:
                raise RuntimeError("FeatureBuilder(missing='median') used before fit()")
            return np.where(np.isnan(rssi), self.medians_[None, :], rssi)
        return np.where(np.isnan(rssi), self.fill_value, rssi)

    def transform(self, rssi: np.ndarray) -> np.ndarray:
        rssi = np.atleast_2d(np.asarray(rssi, dtype=float))
        miss = np.isnan(rssi)
        parts = [self._fill(rssi)]
        if self.indicators:
            parts.append(miss.astype(float))
        if self.feature_set == "extended":
            visible = (~miss).sum(axis=1, keepdims=True).astype(float)
            with warnings.catch_warnings():  # all-missing rows are handled explicitly below
                warnings.simplefilter("ignore", RuntimeWarning)
                obs = np.where(miss, np.nan, rssi)
                mx = np.nanmax(obs, axis=1, keepdims=True)
                mean = np.nanmean(obs, axis=1, keepdims=True)
                std = np.nanstd(obs, axis=1, keepdims=True)
            mx = np.where(np.isfinite(mx), mx, self.fill_value)
            mean = np.where(np.isfinite(mean), mean, self.fill_value)
            std = np.where(np.isfinite(std), std, 0.0)
            rel = np.where(miss, self.fill_value - mx, rssi - mx)  # 0 for the strongest anchor
            parts += [visible, mx, mean, std, rel]
        return np.hstack(parts)

    def fit_transform(self, rssi: np.ndarray) -> np.ndarray:
        return self.fit(rssi).transform(rssi)

    def describe(self) -> dict:
        return {"missing": self.missing, "fill_value": self.fill_value, "indicators": self.indicators,
                "feature_set": self.feature_set,
                "medians": None if self.medians_ is None else [float(v) for v in self.medians_]}
