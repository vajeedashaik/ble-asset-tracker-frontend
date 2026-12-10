"""Self-contained demo: starts the service (MOCK mode) on 127.0.0.1, walks the full replay lifecycle, stops it.
Run from backend/ :   python scripts/demo.py [--port 8000]
No source edits required. Positions shown are ILLUSTRATIVE mock output, not ML inference.
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--interval", default="0.4", help="replay interval seconds for the demo")
    a = ap.parse_args()
    base = f"http://127.0.0.1:{a.port}"
    env = dict(os.environ, MODEL_MODE="mock", REPLAY_INTERVAL_SECONDS=a.interval, RESTRICTED_ROOM_IDS="R2")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                             "--port", str(a.port)], cwd=BACKEND, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=base, timeout=5) as c:
            for _ in range(60):
                try:
                    h = c.get("/health").json()
                    break
                except httpx.HTTPError:
                    if proc.poll() is not None:
                        print("service exited early (is the port already in use?)"); return 2
                    time.sleep(0.25)
            else:
                print("service did not become ready"); return 2
            print(f"== /health -> {h}")
            print("== MOCK MODE: positions are illustrative, NOT ML inference; restricted room for demo: R2\n")
            step = lambda name, r: print(f"{name:<14}-> {r.json()}")
            step("reset", c.post("/api/v1/replay/reset"))
            step("start", c.post("/api/v1/replay/start"))
            time.sleep(1.3)
            step("pause", c.post("/api/v1/replay/stop"))
            n1 = len(c.get("/api/v1/assets/demo-01/history").json()["items"])
            time.sleep(1.0)
            n2 = len(c.get("/api/v1/assets/demo-01/history").json()["items"])
            print(f"records while paused: {n1} -> {n2} (must be equal)  {'OK' if n1 == n2 else 'FAIL'}")
            step("resume", c.post("/api/v1/replay/start"))
            for _ in range(100):
                if c.get("/api/v1/assets").json()["replay_status"] == "completed":
                    break
                time.sleep(0.2)
            data = c.get("/api/v1/assets").json()
            print(f"final status  -> {data['replay_status']}")
            hist = c.get("/api/v1/assets/demo-01/history?limit=1000").json()["items"]
            print("\nseq  source_timestamp          x      y     room  model_mode  rssi")
            for i in hist:
                print(f"{i['sequence']:>3}  {i['source_timestamp']}  {i['x']:>5}  {i['y']:>5}  {str(i['room_id']):<5} {i['model_mode']:<10}  {i['rssi']}")
            alerts = c.get("/api/v1/alerts").json()["items"]
            print(f"\nalerts ({len(alerts)}):")
            for al in alerts:
                print(f"  {al['alert_id']} seq={al['sequence']} {al['message']}")
            ok = (n1 == n2 and data["replay_status"] == "completed" and [i["sequence"] for i in hist] == list(range(1, len(hist) + 1)))
            step("\nreset", c.post("/api/v1/replay/reset"))
            empty = c.get("/api/v1/assets").json()["items"] == [] and c.get("/api/v1/alerts").json()["items"] == []
            print(f"state cleared after reset: {empty}")
            print("DEMO RESULT:", "PASS" if ok and empty else "FAIL")
            return 0 if ok and empty else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
