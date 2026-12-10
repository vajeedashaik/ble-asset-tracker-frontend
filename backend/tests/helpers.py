import asyncio
import math
import threading
import time
from pathlib import Path

from app.alerts import AlertEngine
from app.config import BACKEND_DIR, Settings
from app.dataset import ReplayRecord
from app.model_adapter import Prediction
from app.replay import ReplayEngine
from app.schemas import ReplayStatus
from app.store import Store

FIXTURES = BACKEND_DIR / "data" / "fixtures"


def make_records(n: int) -> list[ReplayRecord]:
    """Records whose A1 value identifies them (-60 - i); true_* labels are deliberate LEAK CANARIES."""
    return [ReplayRecord(sample_id=f"s{i}", rssi={"A1": -60.0 - i, "A2": None}, true_x=999.0, true_y=999.0,
                         true_room_id="TRUTH-LEAK", source_row=[i + 1], source_timestamp=None) for i in range(n)]


def make_settings(**kw) -> Settings:
    base = dict(dataset_path=FIXTURES / "replay_fixture.jsonl", floor_path=FIXTURES / "floor_illustrative.json",
                replay_interval_seconds=0.02)
    base.update(kw)
    return Settings(**base)


class ScriptedAdapter:
    """Returns rooms from a list (one per call). Records every input it receives."""
    mode, ready, version = "mock", True, "test"

    def __init__(self, rooms=None):
        self.rooms = rooms
        self.calls: list[dict] = []

    def predict(self, rssi):
        i = len(self.calls)
        self.calls.append(rssi)
        room = self.rooms[i] if self.rooms else "R1"
        return Prediction(float(i), 1.0, room, None, "unavailable")


class BlockingAdapter(ScriptedAdapter):
    def __init__(self):
        super().__init__()
        self.entered, self.release = threading.Event(), threading.Event()

    def predict(self, rssi):
        self.entered.set()
        self.release.wait(5)
        return super().predict(rssi)


class BadAdapter:
    mode, ready, version = "mock", True, "bad"

    def __init__(self, result=None, exc=None):
        self.result, self.exc = result, exc

    def predict(self, rssi):
        if self.exc:
            raise self.exc
        return self.result


def make_engine(records, adapter, interval=0.01, restricted=(), hist=1000, alert=200):
    store = Store(hist, alert)
    eng = ReplayEngine(records, adapter, store, AlertEngine(frozenset(restricted)), asset_id="demo-01",
                       floor_id="floor-1", interval_seconds=interval)
    return eng, store


async def wait_for(pred, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        await asyncio.sleep(0.005)
    return False


def run(coro):
    return asyncio.run(coro)


def nan():
    return math.nan
