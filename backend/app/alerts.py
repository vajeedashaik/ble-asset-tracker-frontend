"""Zone-violation alerts. Fires only on a transition INTO a configured restricted room."""
from __future__ import annotations

from typing import Callable

from .schemas import Alert, Asset


class AlertEngine:
    def __init__(self, restricted_room_ids: frozenset[str]) -> None:
        self._restricted = restricted_room_ids
        self._last_room: dict[str, str] = {}

    def reset(self) -> None:
        self._last_room.clear()

    def evaluate(self, asset: Asset, next_id: Callable[[], str]) -> Alert | None:
        """Unknown room (None) neither triggers nor changes the remembered room."""
        room = asset.room_id
        if room is None:
            return None
        prev = self._last_room.get(asset.asset_id)
        self._last_room[asset.asset_id] = room
        if room in self._restricted and prev != room:
            return Alert(alert_id=next_id(), asset_id=asset.asset_id, type="zone_violation",
                         observed_at=asset.observed_at, message=f"Entered restricted zone {room}",
                         sequence=asset.sequence)
        return None
