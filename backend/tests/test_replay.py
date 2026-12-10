import asyncio
import math

import pytest

from app.errors import ApiError
from app.model_adapter import ModelPredictionError
from app.schemas import ReplayStatus
from tests.helpers import (BadAdapter, BlockingAdapter, ScriptedAdapter, make_engine, make_records, run, wait_for)

DONE = ReplayStatus.completed


def seqs(store):
    return [a.sequence for a in store.history("demo-01", 1000)]


def test_b07_start_twice_concurrently_one_worker_no_duplicates():
    async def go():
        ad = ScriptedAdapter()
        eng, store = make_engine(make_records(6), ad, interval=0.01)
        r = await asyncio.gather(eng.start(), eng.start(), eng.start())
        workers = [t for t in asyncio.all_tasks() if t.get_name() == "replay-worker" and not t.done()]
        assert len(workers) == 1
        assert await wait_for(lambda: eng.status is DONE)
        return r, ad, store
    r, ad, store = run(go())
    assert all(s is ReplayStatus.running for s in r)
    assert seqs(store) == [1, 2, 3, 4, 5, 6]            # strictly increasing, no gaps
    assert len(ad.calls) == 6                            # each record processed exactly once
    assert [a.rssi["A1"] for a in store.history("demo-01", 10)] == [-60.0 - i for i in range(6)]


def test_b08_pause_resume_no_skip_no_duplicate():
    async def go():
        ad = ScriptedAdapter()
        interval = 0.05
        eng, store = make_engine(make_records(8), ad, interval=interval)
        await eng.start()
        assert await wait_for(lambda: len(store.history("demo-01", 100)) >= 2)
        assert (await eng.stop()) is ReplayStatus.paused
        n = len(store.history("demo-01", 100))
        cursor = eng.cursor
        await asyncio.sleep(interval * 2 + 0.05)         # two replay intervals
        assert len(store.history("demo-01", 100)) == n and eng.cursor == cursor
        assert (await eng.stop()) is ReplayStatus.paused  # idempotent
        await eng.start()
        assert await wait_for(lambda: eng.status is DONE)
        return store
    store = run(go())
    assert seqs(store) == list(range(1, 9))
    assert [a.rssi["A1"] for a in store.history("demo-01", 10)] == [-60.0 - i for i in range(8)]


def test_b09_reset_while_inference_blocked_commits_nothing_stale():
    async def go():
        ad = BlockingAdapter()
        eng, store = make_engine(make_records(4), ad, interval=0.01, restricted={"R1"})
        await eng.start()
        assert await asyncio.to_thread(ad.entered.wait, 3)   # inference is now blocked in a worker thread
        status = await asyncio.wait_for(eng.reset(), 2)      # reset must not hang on the blocked thread
        ad.release.set()                                     # let the stale inference finish
        await asyncio.sleep(0.2)
        return status, eng, store
    status, eng, store = run(go())
    assert status is ReplayStatus.idle and eng.status is ReplayStatus.idle and eng.cursor == 0
    assert store.latest() == [] and store.history("demo-01", 10) == [] and store.alerts(10) == []


def test_b10_three_records_to_eof_no_loop():
    async def go():
        eng, store = make_engine(make_records(3), ScriptedAdapter(), interval=0.01)
        await eng.start()
        assert await wait_for(lambda: eng.status is DONE)
        await asyncio.sleep(0.15)                            # would have looped by now if it did
        again = await eng.start()                            # completed stays completed until reset
        await asyncio.sleep(0.1)
        return eng, store, again
    eng, store, again = run(go())
    assert len(store.history("demo-01", 100)) == 3 and seqs(store) == [1, 2, 3]
    assert eng.status is DONE and again is DONE


def test_b11_bounded_history_and_alerts_keep_latest_chronological():
    async def go():
        rooms = ["R1", "X", "R1", "X", "R1", "X"]            # 3 entries into restricted R1
        eng, store = make_engine(make_records(6), ScriptedAdapter(rooms), interval=0.005, restricted={"R1"}, hist=3, alert=2)
        await eng.start()
        assert await wait_for(lambda: eng.status is DONE)
        return store
    store = run(go())
    h = store.history("demo-01", 1000)
    assert [a.sequence for a in h] == [4, 5, 6]               # latest 3, chronological
    al = store.alerts(1000)
    assert len(al) == 2 and [a.sequence for a in al] == [3, 5]  # latest 2 of 3 alerts kept
    assert [a.alert_id for a in al] == ["a-2", "a-3"]


@pytest.mark.parametrize("rooms,restricted,expected", [
    (["OK", "RS", "RS", "OK", "RS"], {"RS"}, 2),              # B12 exact sequence
    ([None, None, None], {"RS"}, 0),                           # unknown room never triggers
    (["RS", None, "RS"], {"RS"}, 1),                           # unknown does not change remembered room
    (["RS", "RS", "RS"], {"RS"}, 1),                           # repeated samples deduplicated
    (["R1", "R1"], set(), 0),                                  # default: no restricted rooms
])
def test_b12_alert_transitions(rooms, restricted, expected):
    async def go():
        eng, store = make_engine(make_records(len(rooms)), ScriptedAdapter(rooms), interval=0.005, restricted=restricted)
        await eng.start()
        assert await wait_for(lambda: eng.status is DONE)
        n = len(store.alerts(100))
        await eng.reset()
        return n, store.alerts(100)
    n, after_reset = run(go())
    assert n == expected and after_reset == []                 # reset clears alerts


def test_b12_alert_content():
    async def go():
        eng, store = make_engine(make_records(2), ScriptedAdapter(["OK", "RS"]), interval=0.005, restricted={"RS"})
        await eng.start()
        assert await wait_for(lambda: eng.status is DONE)
        return store.alerts(10)
    (a,) = run(go())
    assert a.type == "zone_violation" and a.asset_id == "demo-01" and a.message == "Entered restricted zone RS"
    assert a.alert_id == "a-1" and a.sequence == 2


@pytest.mark.parametrize("adapter", [
    BadAdapter({"x": math.nan, "y": 1.0}),
    BadAdapter({"x": 1.0, "y": 1.0, "confidence": 2.0, "confidence_kind": "uncalibrated_score"}),
    BadAdapter(exc=RuntimeError("boom with secret-data")),
    BadAdapter(None),
])
def test_b13_invalid_adapter_result_marks_error_and_nothing_committed(adapter):
    async def go():
        eng, store = make_engine(make_records(3), adapter, interval=0.005)
        await eng.start()
        assert await wait_for(lambda: eng.status is ReplayStatus.error)
        # engine still responsive after the error
        assert store.latest() == []
        assert (await eng.stop()) is ReplayStatus.error
        assert (await eng.reset()) is ReplayStatus.idle
        return True
    assert run(go())


def test_b13_error_log_is_safe(caplog):
    async def go():
        eng, _ = make_engine(make_records(1), BadAdapter(exc=RuntimeError("secret-payload")), interval=0.001)
        await eng.start()
        await wait_for(lambda: eng.status is ReplayStatus.error)
    with caplog.at_level("INFO"):
        run(go())
    assert "secret-payload" not in caplog.text and "RuntimeError" in caplog.text


def test_b14_shutdown_during_replay_cancels_and_awaits_worker():
    async def go():
        eng, store = make_engine(make_records(5), ScriptedAdapter(), interval=5.0)   # worker sleeping between ticks
        await eng.start()
        assert await wait_for(lambda: len(store.history("demo-01", 10)) == 1)
        task = eng._task
        await eng.shutdown()
        left = [t for t in asyncio.all_tasks() if t.get_name() == "replay-worker" and not t.done()]
        return task, left
    task, left = run(go())
    assert task.done() and task.cancelled() and left == []


def test_start_503_when_dataset_empty_or_model_unavailable():
    async def go():
        eng, _ = make_engine([], ScriptedAdapter())
        with pytest.raises(ApiError) as e1:
            await eng.start()
        class NoModel(ScriptedAdapter):
            ready = False
        eng2, _ = make_engine(make_records(2), NoModel())
        with pytest.raises(ApiError) as e2:
            await eng2.start()
        return e1.value, e2.value, eng.status, eng2.status
    e1, e2, s1, s2 = run(go())
    assert (e1.status_code, e1.code) == (503, "dataset_unavailable")
    assert (e2.status_code, e2.code) == (503, "model_unavailable")
    assert s1 is ReplayStatus.idle and s2 is ReplayStatus.idle


def test_store_returns_copies_not_references():
    async def go():
        eng, store = make_engine(make_records(1), ScriptedAdapter(), interval=0.001)
        await eng.start()
        await wait_for(lambda: eng.status is DONE)
        store.latest()[0].x = 12345.0
        store.history("demo-01", 5)[0].rssi["A1"] = 0.0
        return store
    store = run(go())
    assert store.latest()[0].x != 12345.0 and store.history("demo-01", 5)[0].rssi["A1"] == -60.0


def test_b09b_reset_then_restart_while_old_inference_in_flight_no_stale_commit():
    """The old run's blocked inference must not commit into the NEW run (needs worker cancel + generation guard)."""
    async def go():
        ad = BlockingAdapter()
        eng, store = make_engine(make_records(3), ad, interval=0.01)
        await eng.start()
        assert await asyncio.to_thread(ad.entered.wait, 3)
        await asyncio.wait_for(eng.reset(), 2)
        await eng.start()                                    # new run starts while the old inference is still blocked
        ad.release.set()
        assert await wait_for(lambda: eng.status is DONE)
        await asyncio.sleep(0.2)
        return store
    store = run(go())
    assert seqs(store) == [1, 2, 3]
    assert [a.rssi["A1"] for a in store.history("demo-01", 10)] == [-60.0, -61.0, -62.0]
