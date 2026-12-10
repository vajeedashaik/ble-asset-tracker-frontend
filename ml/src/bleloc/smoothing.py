"""Per-asset temporal smoothing of predicted positions. State is keyed by asset id and is cleared by reset().

The primary dataset contains only STATIONARY fingerprints with no timestamps, so smoothing can only be evaluated
on explicitly SIMULATED trajectories (see train.py: simulate_trajectories). It is not wired into the backend replay
because replaying stationary reference points is not real movement.
"""
from __future__ import annotations

from collections import deque

import numpy as np


class _Base:
    def __init__(self) -> None:
        self._state: dict[str, object] = {}

    def reset(self, asset_id: str | None = None) -> None:
        if asset_id is None:
            self._state.clear()
        else:
            self._state.pop(asset_id, None)


class MovingAverage(_Base):
    def __init__(self, window: int = 3) -> None:
        super().__init__()
        self.window = window

    def update(self, asset_id: str, xy) -> np.ndarray:
        buf = self._state.setdefault(asset_id, deque(maxlen=self.window))
        buf.append(np.asarray(xy, float))
        return np.mean(buf, axis=0)


class EMA(_Base):
    def __init__(self, alpha: float = 0.5) -> None:
        super().__init__()
        self.alpha = alpha

    def update(self, asset_id: str, xy) -> np.ndarray:
        xy = np.asarray(xy, float)
        prev = self._state.get(asset_id)
        cur = xy if prev is None else self.alpha * xy + (1 - self.alpha) * prev
        self._state[asset_id] = cur
        return cur


class Kalman(_Base):
    """2-D constant-velocity Kalman filter. q: process noise (m^2/s^3 scale), r: measurement noise std (m)."""

    def __init__(self, q: float = 0.5, r: float = 2.0, dt: float = 1.0) -> None:
        super().__init__()
        self.F = np.array([[1, 0, dt, 0], [0, 1, 0, dt], [0, 0, 1, 0], [0, 0, 0, 1]], float)
        self.H = np.array([[1, 0, 0, 0], [0, 1, 0, 0]], float)
        g = np.array([[dt ** 2 / 2, 0], [0, dt ** 2 / 2], [dt, 0], [0, dt]])
        self.Q = q * g @ g.T
        self.R = (r ** 2) * np.eye(2)

    def update(self, asset_id: str, xy) -> np.ndarray:
        z = np.asarray(xy, float)
        st = self._state.get(asset_id)
        if st is None:
            x, P = np.array([z[0], z[1], 0.0, 0.0]), np.diag([self.R[0, 0], self.R[1, 1], 1.0, 1.0])
        else:
            x, P = st
            x, P = self.F @ x, self.F @ P @ self.F.T + self.Q
            S = self.H @ P @ self.H.T + self.R
            K = P @ self.H.T @ np.linalg.inv(S)
            x = x + K @ (z - self.H @ x)
            P = (np.eye(4) - K @ self.H) @ P
        self._state[asset_id] = (x, P)
        return x[:2].copy()


def smooth_sequence(filt, xy_seq: np.ndarray, asset_id: str = "sim") -> np.ndarray:
    filt.reset(asset_id)
    return np.array([filt.update(asset_id, p) for p in xy_seq])
