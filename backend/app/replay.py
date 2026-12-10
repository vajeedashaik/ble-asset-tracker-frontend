"""Replay engine: one asyncio worker, state machine idle -> running -> paused/completed/error.

Concurrency model: state transitions (start/stop/reset/shutdown) are serialised by an asyncio.Lock.
The worker never takes that lock; it re-checks (generation, status) in a synchronous block right before
committing, so a reset/pause that has returned can never be followed by a stale commit. The cursor only
advances on commit, so pause/resume neither skips nor duplicates records.
"""
from __future__ import annotations

import asyncio
import logging

from .alerts import AlertEngine
from .dataset import ReplayRecord
from .errors import ApiError
from .model_adapter import ModelAdapter, validate_prediction
from .schemas import Asset, ReplayStatus, utc_now_iso
from .store import Store

log = logging.getLogger("tracker.replay")


class ReplayEngine:
    def __init__(self, records: list[ReplayRecord], adapter: ModelAdapter, store: Store, alerts: AlertEngine,
                 *, asset_id: str, floor_id: str, interval_seconds: float) -> None:
        self.records = records
        self.adapter = adapter
        self.store = store
        self.alerts = alerts
        self.asset_id = asset_id
        self.floor_id = floor_id
        self.interval = interval_seconds
        self._status = ReplayStatus.idle
        self._cursor = 0
        self._gen = 0
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------ read-only views
    @property
    def status(self) -> ReplayStatus:
        return self._status

    @property
    def dataset_ready(self) -> bool:
        return len(self.records) > 0

    @property
    def cursor(self) -> int:
        return self._cursor

    def _live(self, gen: int) -> bool:
        return gen == self._gen and self._status is ReplayStatus.running

    # ------------------------------------------------------------ controls
    async def start(self) -> ReplayStatus:
        async with self._lock:
            if self._status in (ReplayStatus.running, ReplayStatus.completed, ReplayStatus.error):
                return self._status  # idempotent; completed/error need an explicit reset (no auto-loop)
            if not self.dataset_ready:
                raise ApiError(503, "dataset_unavailable", "replay dataset is missing or empty")
            if not self.adapter.ready:
                raise ApiError(503, "model_unavailable", "trained model bundle is not available (no mock fallback)")
            self._status = ReplayStatus.running
            self._task = asyncio.create_task(self._run(self._gen), name="replay-worker")
            log.info("replay -> running (cursor=%d, model_mode=%s)", self._cursor, self.adapter.mode)
            return self._status

    async def stop(self) -> ReplayStatus:
        async with self._lock:
            if self._status is ReplayStatus.running:
                self._status = ReplayStatus.paused  # flip first: any in-flight result is now stale
                await self._cancel_worker()
                log.info("replay -> paused (cursor=%d)", self._cursor)
            return self._status

    async def reset(self) -> ReplayStatus:
        async with self._lock:
            self._gen += 1
            await self._cancel_worker()
            self._cursor = 0
            self.store.clear()
            self.alerts.reset()
            self._status = ReplayStatus.idle
            log.info("replay -> idle (reset)")
            return self._status

    async def shutdown(self) -> None:
        async with self._lock:
            self._gen += 1
            await self._cancel_worker()
            log.info("replay engine shut down")

    async def _cancel_worker(self) -> None:
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    # ------------------------------------------------------------ worker
    async def _run(self, gen: int) -> None:
        loop = asyncio.get_running_loop()
        next_at = loop.time()
        try:
            while True:
                delay = next_at - loop.time()
                if delay > 0:
                    await asyncio.sleep(delay)  # cancellable
                if not self._live(gen):
                    return
                record = self.records[self._cursor]
                try:
                    # The model sees ONLY the RSSI map (a copy). Labels/coordinates never leave the record.
                    raw = await asyncio.to_thread(self.adapter.predict, dict(record.rssi))
                    pred = validate_prediction(raw)
                    asset = Asset(
                        asset_id=self.asset_id, floor_id=self.floor_id, observed_at=utc_now_iso(),
                        source_timestamp=record.source_timestamp, x=pred.x, y=pred.y, room_id=pred.room_id,
                        confidence=pred.confidence, confidence_kind=pred.confidence_kind,
                        source="dataset_replay", model_mode=self.adapter.mode,  # type: ignore[arg-type]
                        rssi=dict(record.rssi), sequence=0,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if self._live(gen):
                        self._status = ReplayStatus.error
                        log.error("replay -> error: %s at cursor=%d", type(exc).__name__, self._cursor)
                    return
                if not self._live(gen):  # reset/pause happened while inference ran: discard
                    return
                asset = asset.model_copy(update={"sequence": self.store.next_sequence()})
                self.store.commit(asset)
                alert = self.alerts.evaluate(asset, self.store.next_alert_id)
                if alert is not None:
                    self.store.add_alert(alert)
                self._cursor += 1
                if self._cursor >= len(self.records):
                    self._status = ReplayStatus.completed
                    log.info("replay -> completed (%d records)", len(self.records))
                    return
                next_at = max(next_at + self.interval, loop.time())  # monotonic cadence, no burst catch-up
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # defensive: never let the worker die silently
            if gen == self._gen and self._status is ReplayStatus.running:
                self._status = ReplayStatus.error
                log.error("replay -> error (unexpected): %s", type(exc).__name__)
