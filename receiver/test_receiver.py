"""Run in the receiver environment with python -m unittest discover -s receiver."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import receiver as rx


class FakeScanner:
    active = 0
    count = 0

    def __init__(self, detection_callback, service_uuids, scanning_mode):
        assert scanning_mode == "passive"
        self.receive = detection_callback
        self.targets = service_uuids

    async def start(self):
        FakeScanner.active += 1
        FakeScanner.count += 1

    async def stop(self):
        FakeScanner.active -= 1


class ReceiverTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.target = str(uuid4())
        self.r = rx.Receiver([dict(uuid=self.target,bindingId="one")])
        self.r.check_radio = AsyncMock(return_value=None)

    def inject(self, value, uuids):
        self.r.observe(None, SimpleNamespace(rssi=value,service_uuids=uuids))

    def test_filter(self):
        self.r.observe(None, SimpleNamespace())
        for invalid in [None, [], ["wrong"], [str(uuid4())]]:
            self.inject(-55, invalid)
        for invalid in [None, "0", 21, -128, -55.5, False]:
            self.inject(invalid, [self.target])
        self.assertEqual(self.r.batch(), [])
        for _ in range(2):
            self.inject(-55, ["different", self.target.upper()])
        samples = self.r.batch()
        self.assertEqual([s["sequence"] for s in samples],[1,2])
        self.assertNotIn(self.target, str(samples))
        self.assertFalse(self.r.batch())

    def test_expiry_and_capacity(self):
        for _ in range(1000):
            self.inject(-50,[self.target])
        self.assertEqual(len(self.r.batch()),32)
        self.assertEqual(len(self.r.history["one"]),512)
        with patch.object(rx.time, "monotonic", return_value=0):
            self.inject(-70,[self.target])
        self.assertEqual(self.r.batch(),[])

    def test_problems_and_origin(self):
        for label, reason in [("adapter missing","missing"), ("Bluetooth off","disabled"),
                              ("permission denied","denied"),("busy","busy"),("unknown","failed")]:
            self.assertEqual(rx.problem(Exception(label)),reason)
        for url in ("http://192.168.0.1","https://user:code@host","https://host/?code=123"):
            with self.assertRaises(rx.ReceiverError):
                rx.origin(url)
        self.assertEqual(rx.origin("https://lab.test/"),"https://lab.test")

    @patch.object(rx,"BleakScanner",FakeScanner)
    async def test_cancel(self):
        for _ in range(10):
            task=asyncio.create_task(rx.scan(self.r))
            await asyncio.sleep(.01)
            self.assertEqual(FakeScanner.active,1)
            self.assertEqual(self.r.scanner.targets,[self.target])
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(FakeScanner.active,0)

    @patch.object(rx,"BleakScanner",FakeScanner)
    async def test_network_drops_queued_data_and_revocation_closes(self):
        previous = FakeScanner.count
        client = object()
        stream = dict(streamId="sid")
        async def handle(_,action,body):
            if action=="heartbeat":
                if not handle.failed:
                    handle.failed=True
                    self.inject(-44,[self.target])
                    raise httpx.ConnectError("offline")
                self.assertFalse(self.r.queues)
                raise rx.ReceiverError("session expired")
            self.assertEqual(action,"stop")
        handle.failed=False
        with patch.object(rx,"call",side_effect=handle), patch.object(rx.asyncio,"sleep",new=AsyncMock()):
            with self.assertRaisesRegex(rx.ReceiverError,"expired"):
                await rx.scan(self.r,client,stream)
        self.assertEqual(FakeScanner.count,previous+1)
        self.assertEqual(FakeScanner.active,0)

    async def test_failed_start_preserves_diagnosis(self):
        with patch.object(rx,"BleakScanner",FakeScanner), patch.object(FakeScanner,"start",side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(rx.ReceiverError,"privacy"):
                await rx.scan(self.r)
        self.assertIsNone(self.r.scanner)
