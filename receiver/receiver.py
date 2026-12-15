"""Foreground Windows receiver. No radio identifiers or measurements are written to disk."""
import argparse
import asyncio
from collections import deque
from datetime import datetime, timezone
from getpass import getpass
import ssl
import statistics
import sys
import time
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from bleak import BleakScanner


class ReceiverError(Exception):
    pass


PROBLEMS = {
    "disabled": "Bluetooth off. Turn on the Windows Bluetooth radio and restart.",
    "denied": "Check Windows Bluetooth privacy permissions and organisation policy.",
    "missing": "No BLE adapter available. Check Device Manager and the driver.",
    "busy": "Adapter busy. Close other scanners and retry.",
    "failed": "Scanner failed. Check Bluetooth, driver and policy, then restart.",
}


def problem(exc):
    detail = (str(getattr(exc, "reason", "")) + str(exc)).lower()
    for reason, words in {
        "denied": ("denied", "permission", "policy", "access", "not authorized"),
        "disabled": ("off", "powered", "disabled", "radio is not on"),
        "missing": ("adapter", "no bluetooth", "not supported", "no_ble", "not_available"),
        "busy": ("busy", "in use", "in_use"),
    }.items():
        if any(w in detail for w in words):
            return reason
    return "failed"


class Receiver:
    def __init__(self, bindings):
        self.targets = {str(UUID(b["uuid"])): b["bindingId"] for b in bindings}
        self.queues = deque(maxlen=32)
        self.history = {key: deque(maxlen=512) for key in self.targets.values()}
        self.seq = 0
        self.scanner = None

    def observe(self, _, data):
        value = getattr(data, "rssi", None)
        if type(value) is not int or not -127 <= value <= 20:
            return
        matches = {u.lower() for u in getattr(data, "service_uuids", None) or []
                   if isinstance(u, str)} & self.targets.keys()
        if len(matches) != 1:
            return
        binding = self.targets[matches.pop()]
        now = time.monotonic()
        self.seq += 1
        self.history[binding].append((now, value))
        self.queues.append((now, dict(sequence=self.seq, bindingId=binding, rssiDbm=value,
                                      observedAt=datetime.now(timezone.utc).isoformat())))

    def batch(self):
        now = time.monotonic()
        samples = [dict(item, sampleAgeMs=int((now - t) * 1000)) for t, item in self.queues if now - t < 1.5]
        self.queues.clear()
        return samples

    def report(self):
        now = time.monotonic()
        for n, history in enumerate(self.history.values(), 1):
            rows = [(t, r) for t, r in history if now - t <= 15]
            if not rows:
                print(f"Asset {n} | Waiting for matching beacon. Check UUID in advertising data, power and permissions.")
                continue
            t, value = rows[-1]
            ready = (len(rows) >= 5 and t - rows[0][0] >= 5 and now - t < 2
                     and sum(now - x < 3 for x, _ in rows) >= 3)
            gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
            cadence = f"{statistics.median(gaps):.2f}s" if gaps else "-"
            print(f"Asset {n} | last {value} dBm | age {now-t:.1f}s | {len(rows)} in 15s | "
                  f"median interval {cadence} | {'cadence OK' if ready else 'check pending'}")

    async def start(self):
        # WinRT combines scan responses with advertisements in active mode.
        scanner = BleakScanner(detection_callback=self.observe, service_uuids=list(self.targets),
                               scanning_mode="passive")
        await scanner.start()
        self.scanner = scanner

    async def stop(self):
        if self.scanner is not None:
            await self.scanner.stop()
            self.scanner = None
        self.queues.clear()

    async def check_radio(self):
        """WinRT may abort a watcher after a radio toggle without throwing in the callback."""
        from winrt.windows.devices.bluetooth import BluetoothAdapter
        from winrt.windows.devices.radios import RadioState
        adapter = await BluetoothAdapter.get_default_async()
        if adapter is None:
            return "missing"
        radio = await adapter.get_radio_async()
        return None if radio.state == RadioState.ON else "disabled"


def origin(url):
    parsed = urlsplit(url)
    if (not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment
            or parsed.path not in ("", "/") or not (
                parsed.scheme == "https" or
                (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")))):
        raise ReceiverError("Use the trusted HTTPS site origin, or HTTP loopback for this PC only.")
    return url.rstrip("/")


async def call(client, action, body=None):
    res = await client.request("GET" if body is None else "POST", action, json=body)
    if res.status_code >= 500 or res.status_code == 429:
        raise httpx.TransportError("Service unavailable")
    if not res.is_success:
        raise ReceiverError(res.json()["error"]["message"])
    return res.json()


async def transmit(receiver, client, stream):
    last_beat = last_report = -float("inf")
    backoff = 1
    while True:
        await asyncio.sleep(.35)
        now = time.monotonic()
        if now - last_report >= 2:
            receiver.report()
            last_report = now
        try:
            if now - last_beat >= 5:
                issue = await asyncio.wait_for(receiver.check_radio(), timeout=4)
                if issue:
                    return issue
                if client:
                    await call(client, "heartbeat", {"status": "scanning", "streamId": stream["streamId"]})
                last_beat = now
            samples = receiver.batch()
            if samples and client:
                await call(client, "observations", dict(stream, samples=samples))
            backoff = 1
        except httpx.TransportError:
            print("Network unavailable. Discarding queued samples. Check HTTPS and Wi-Fi.")
            await asyncio.sleep(backoff)
            receiver.queues.clear()
            backoff = min(5, backoff * 2)
            last_beat = 0


async def scan(receiver, client=None, stream=None):
    error = None
    try:
        try:
            await receiver.start()
        except Exception as exc:
            error = problem(exc)
            raise ReceiverError(PROBLEMS[error]) from None
        print("Bluetooth available. Waiting for matching beacon. Ctrl+C stops this receiver.")
        error = await transmit(receiver, client, stream)
        if error:
            raise ReceiverError(PROBLEMS[error])
    finally:
        try:
            await receiver.stop()
        finally:
            if client:
                try:
                    await call(client, "stop", {"streamId": stream["streamId"], "status": error or "paused"})
                except (ReceiverError, httpx.HTTPError):
                    pass  # expired or offline, the server independently withdraws the lease


async def run(args):
    if args.diagnostic:
        uuid = str(UUID(input("Expected Service UUID: ").strip()))
        await scan(Receiver([{"uuid": uuid, "bindingId": "local"}]))
        return
    base = origin(args.site or input("Shared site origin: ").strip())
    async with httpx.AsyncClient(base_url=base + "/api/v1/live/", timeout=4,
                                 verify=ssl.create_default_context(), headers={"X-Tracker": "1"}) as client:
        if (await call(client, "preflight")).get("schemaVersion") != 1:
            raise ReceiverError("Wrong tracker service.")
        print(f"Service reachable. Requesting {args.station}.")
        join = await call(client, "join", {"code": getpass("One-time receiver code: ").strip().upper(),
                                           "stationId": args.station, "role": "receiver"})
        client.headers["Authorization"] = "Bearer " + join["credential"]
        print("Waiting for host approval. Verify request", join["requestId"])
        while not (await call(client, "snapshot"))["approved"]:
            await asyncio.sleep(1)
        response = await call(client, "start", {"generation": join["generation"]})
        print("Approved.", response["name"], "| Asset order:", ", ".join(b["alias"] for b in response["bindings"]))
        await scan(Receiver(response["bindings"]), client, response["stream"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    role = parser.add_mutually_exclusive_group(required=True)
    role.add_argument("--diagnostic", action="store_true")
    role.add_argument("--station", choices=("lab-a", "lab-b"))
    parser.add_argument("--site", help="Trusted HTTPS origin without a path")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise ReceiverError("Use a Windows laptop with a BLE adapter.")
    # Keep one foreground scanner per Windows desktop, including diagnostics.
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    lock = kernel.CreateMutexW(None, False, "Local\\AssetTrackerBleScanner")
    if not lock or ctypes.get_last_error() == 183:
        raise ReceiverError("A receiver is already running here. Use a separate physical laptop.")
    try:
        asyncio.run(run(args))
    finally:
        kernel.CloseHandle(ctypes.c_void_p(lock))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
    except ReceiverError as e:
        sys.exit(str(e))
    except httpx.HTTPError:
        sys.exit("Cannot reach the tracker. Verify trusted HTTPS, port, local network and site origin.")
    except (ValueError, KeyError):
        sys.exit("Invalid UUID or unexpected tracker response. Verify the site and UUID.")
    except Exception as e:
        sys.exit(PROBLEMS[problem(e)])
