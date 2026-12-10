"""In-memory bounded state. Restarting the service loses all state (documented limitation)."""
from __future__ import annotations

from collections import deque

from .schemas import Alert, Asset


class Store:
    def __init__(self, history_limit: int, alert_limit: int) -> None:
        self._hist_limit = history_limit
        self._alert_limit = alert_limit
        self._history: dict[str, deque[Asset]] = {}
        self._latest: dict[str, Asset] = {}
        self._alerts: deque[Alert] = deque(maxlen=alert_limit)
        self._seq = 0
        self._alert_seq = 0

    # sequences are strictly increasing within a replay run; reset() restarts them
    def next_sequence(self) -> int:
        self._seq += 1
        return self._seq

    def next_alert_id(self) -> str:
        self._alert_seq += 1
        return f"a-{self._alert_seq}"

    def commit(self, asset: Asset) -> None:
        self._history.setdefault(asset.asset_id, deque(maxlen=self._hist_limit)).append(asset)
        self._latest[asset.asset_id] = asset

    def add_alert(self, alert: Alert) -> None:
        self._alerts.append(alert)

    # all readers return copies, never references to internal state
    def latest(self) -> list[Asset]:
        return [a.model_copy(deep=True) for a in self._latest.values()]

    def history(self, asset_id: str, limit: int) -> list[Asset]:
        items = list(self._history.get(asset_id, ()))
        return [a.model_copy(deep=True) for a in items[-limit:]]

    def alerts(self, limit: int) -> list[Alert]:
        return [a.model_copy(deep=True) for a in list(self._alerts)[-limit:]]

    def knows(self, asset_id: str) -> bool:
        return asset_id in self._history

    def clear(self) -> None:
        self._history.clear()
        self._latest.clear()
        self._alerts.clear()
        self._seq = 0
        self._alert_seq = 0
