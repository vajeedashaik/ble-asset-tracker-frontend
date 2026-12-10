"""Model families for Task A (room classification) and Task B (X/Y regression).

Scaling is inside the sklearn Pipeline for distance/gradient models (KNN, MLP); tree models are unscaled.
XGBoost is an experimental comparison only (optional dependency, imported lazily).
"""
from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.multioutput import MultiOutputRegressor
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler


class EncodedClassifier(BaseEstimator, ClassifierMixin):
    """Wraps a classifier that needs integer labels (XGBoost) so it accepts/returns string room ids."""

    def __init__(self, estimator: Any = None) -> None:
        self.estimator = estimator

    def fit(self, X, y):
        self.le_ = LabelEncoder().fit(np.asarray(y).astype(str))
        self.est_ = clone(self.estimator).fit(X, self.le_.transform(np.asarray(y).astype(str)))
        self.classes_ = self.le_.classes_
        return self

    def predict_proba(self, X):
        return self.est_.predict_proba(X)

    def predict(self, X):
        return self.le_.inverse_transform(self.est_.predict(X))


def build(family: str, params: dict, seed: int) -> tuple[Any, Any]:
    """Return unfitted (room_classifier, xy_regressor) for one hyperparameter setting."""
    p = dict(params)
    if family == "knn":
        k, w = p.get("k", 5), p.get("weights", "distance")
        return (make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=k, weights=w)),
                make_pipeline(StandardScaler(), KNeighborsRegressor(n_neighbors=k, weights=w)))
    if family == "rf":
        kw = dict(n_estimators=p.get("n_estimators", 200), max_depth=p.get("max_depth"),
                  min_samples_leaf=p.get("min_samples_leaf", 1), max_features=p.get("max_features", "sqrt"),
                  n_jobs=-1, random_state=seed)
        return (RandomForestClassifier(class_weight=p.get("class_weight"), **kw), RandomForestRegressor(**kw))
    if family == "xgb":
        from xgboost import XGBClassifier, XGBRegressor  # optional, experimental
        kw = dict(n_estimators=p.get("n_estimators", 300), max_depth=p.get("max_depth", 6),
                  learning_rate=p.get("learning_rate", 0.1), subsample=0.9, colsample_bytree=0.9,
                  tree_method="hist", random_state=seed, n_jobs=-1)
        return (EncodedClassifier(XGBClassifier(eval_metric="mlogloss", **kw)),
                MultiOutputRegressor(XGBRegressor(**kw)))
    if family == "mlp":
        kw = dict(hidden_layer_sizes=tuple(p.get("hidden", (64,))), alpha=p.get("alpha", 1e-3),
                  early_stopping=True, validation_fraction=0.15, max_iter=500, random_state=seed)
        return (make_pipeline(StandardScaler(), MLPClassifier(**kw)),
                make_pipeline(StandardScaler(), MLPRegressor(**kw)))
    raise ValueError(f"unknown family {family}")


# Hyperparameter grids searched with grouped (device) cross-validation on development devices only.
GRIDS: dict[str, list[dict]] = {
    "knn": [{"k": k, "weights": w} for k in (1, 3, 5, 7, 11, 15, 25) for w in ("uniform", "distance")],
    "rf": [{"n_estimators": 300, "max_depth": d, "min_samples_leaf": l, "max_features": f}
           for d in (None, 20) for l in (1, 3) for f in ("sqrt", 0.5)],
    "xgb": [{"n_estimators": n, "max_depth": d, "learning_rate": 0.1} for n in (200, 400) for d in (4, 6)],
    "mlp": [{"hidden": h, "alpha": a} for h in ((64,), (128, 64)) for a in (1e-4, 1e-3, 1e-2)],
}
