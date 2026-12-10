"""Split definitions and metrics. The dataset has NO day/session/timestamp fields, so drift-aware validation is not
possible. Available scenarios (each answers a different question; never interchangeable):
  A. device holdout   - surveyed positions, unseen DEVICES (primary benchmark)
  B. position holdout - unseen reference POSITIONS (labels), devices seen in training
  C. random row split - DIAGNOSTIC ONLY (repeated fingerprints at one position leak across the split)
"""
from __future__ import annotations

import numpy as np
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix,
                             precision_recall_fscore_support)
from sklearn.model_selection import GroupKFold


# ----------------------------------------------------------------------------- splits
def device_holdout(devices: np.ndarray, n_test: int, seed: int) -> tuple[list[str], list[str]]:
    uniq = sorted(set(map(str, devices)))
    rng = np.random.default_rng(seed)
    test = sorted(rng.choice(uniq, size=n_test, replace=False).tolist())
    return [d for d in uniq if d not in test], test


def position_holdout(labels: np.ndarray, rooms: np.ndarray, frac: float, seed: int) -> list[str]:
    """Hold out ~frac of reference positions per room (at least 1, never all of a room's positions)."""
    rng = np.random.default_rng(seed)
    held: list[str] = []
    pairs = sorted({(str(r), str(l)) for r, l in zip(rooms, labels)})
    by_room: dict[str, list[str]] = {}
    for r, l in pairs:
        by_room.setdefault(r, []).append(l)
    for r in sorted(by_room):
        labs = sorted(by_room[r])
        k = min(len(labs) - 1, max(1, round(frac * len(labs))))
        held += rng.choice(labs, size=k, replace=False).tolist()
    return sorted(held)


def random_split(n: int, test_frac: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    idx = np.random.default_rng(seed).permutation(n)
    cut = int(round(n * (1 - test_frac)))
    return np.sort(idx[:cut]), np.sort(idx[cut:])


def group_folds(groups: np.ndarray, n_splits: int) -> list[tuple[np.ndarray, np.ndarray]]:
    return list(GroupKFold(n_splits=n_splits).split(np.zeros(len(groups)), groups=groups))


def assert_disjoint(train_groups, test_groups, what: str) -> None:
    overlap = set(map(str, train_groups)) & set(map(str, test_groups))
    if overlap:
        raise AssertionError(f"{what} overlap between train and test: {sorted(overlap)[:5]}")


# ----------------------------------------------------------------------------- metrics
def classification_metrics(y_true, y_pred, labels=None) -> dict:
    y_true, y_pred = np.asarray(y_true).astype(str), np.asarray(y_pred).astype(str)
    labels = sorted(set(y_true)) if labels is None else [str(l) for l in labels]
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, average=None, zero_division=0)
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "macro_precision": float(p.mean()), "macro_recall": float(r.mean()), "macro_f1": float(f.mean()),
        "per_room": {lab: {"precision": float(pi), "recall": float(ri), "f1": float(fi), "support": int(si)}
                     for lab, pi, ri, fi, si in zip(labels, p, r, f, s)},
        "labels": labels,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def euclidean_errors(xy_true, xy_pred) -> np.ndarray:
    d = np.asarray(xy_pred, float) - np.asarray(xy_true, float)
    return np.sqrt((d ** 2).sum(axis=1))


def regression_metrics(xy_true, xy_pred) -> dict:
    e = euclidean_errors(xy_true, xy_pred)
    return {
        "mean_error_m": float(e.mean()), "median_error_m": float(np.median(e)),
        "rmse_m": float(np.sqrt((e ** 2).mean())), "p90_error_m": float(np.percentile(e, 90)),
        "p95_error_m": float(np.percentile(e, 95)), "max_error_m": float(e.max()),
        **{f"within_{t}m": float((e <= t).mean()) for t in (0.5, 1, 2, 3)},
        "n": int(len(e)),
    }


def expected_calibration_error(y_true, y_pred, confidence, n_bins: int = 10) -> dict:
    """ECE / reliability for the predicted-room confidence. Brier on the top-class correctness indicator."""
    correct = (np.asarray(y_true).astype(str) == np.asarray(y_pred).astype(str)).astype(float)
    conf = np.asarray(confidence, float)
    bins = np.linspace(0, 1, n_bins + 1)
    ece, table = 0.0, []
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if m.any():
            gap = abs(correct[m].mean() - conf[m].mean())
            ece += m.mean() * gap
            table.append({"bin": [float(lo), float(hi)], "n": int(m.sum()),
                          "mean_confidence": float(conf[m].mean()), "accuracy": float(correct[m].mean())})
    return {"ece": float(ece), "brier_top_class": float(((conf - correct) ** 2).mean()), "bins": table}
