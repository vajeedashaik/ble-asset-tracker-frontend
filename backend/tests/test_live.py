"""Deterministic acceptance tests. No test clock or measurement injection routes in production."""
from datetime import datetime, timezone, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.live_estimator import BLE, CAMERA, Calibration, Decision, Rules, Sample, decide

BASE = "/api/v1/live/"


class Room:
    def __init__(self, client):
        self.client = client
        self.now = 100.0
        self.generation = 1
        self.alias = '<img src=x onerror="alert(1)">'
        self.host = self.post("create", alias=self.alias, labA="Lab A", labB="Lab B", restricted="lab-b")["credential"]

    def headers(self, user):
        return {"X-Tracker": "1", "Authorization": "Bearer "+(user or getattr(self, "host", ""))}

    def post(self, path, user=None, status=200, **body):
        if path in ("invite", "approve", "start", "tag", "configure", "end", "remove", "calibrate"):
            body.setdefault("generation", self.generation)
        res = self.client.post(BASE+path, headers=self.headers(user), json=body)
        assert res.status_code == status, (path, res.status_code)
        return res.json()

    def get(self, path="snapshot", user=None, status=200):
        res = self.client.get(BASE+path, headers=self.headers(user))
        assert res.status_code == status
        return res.json()

    def join(self, role="receiver", station=None, asset=None, device=None):
        code = self.post("invite", role=role, stationId=station, assetId=asset)["code"]
        m = self.post("join", code=code, role=role, stationId=station, device=device)
        key = m["credential"]
        assert "assets" not in self.get(user=key)
        self.post("approve", requestId=m["requestId"])
        return key

    def station(self, side, camera=False):
        key = self.join("checkpoint" if camera else "receiver", side, device=side)
        stream = self.post("start", key)
        return (key, stream)

    def send(self, station, seq, value=-52, status=200, index=0, **fields):
        key, info = station
        sample = dict(observedAt=datetime.now(timezone.utc).isoformat(), sampleAgeMs=0, sequence=seq)
        if "bindings" in info:
            sample.update(rssiDbm=value, bindingId=info["bindings"][index]["bindingId"])
        sample.update(fields)
        return self.post("observations", key, status, **info["stream"], samples=[sample])

    def asset(self, index=0):
        return self.get()["assets"][index]


@pytest.fixture
def room():
    app = create_app()
    with TestClient(app, base_url="https://testserver") as c:
        r = Room(c)
        app.state.live.clock = lambda: r.now
        # Create in the same clock domain as all subsequent calls.
        s = next(iter(app.state.live.sessions.values()))
        s.expires = r.now + 5400
        yield r


def test_roles_codes_and_identity(room):
    r = room
    assert UUID(r.get("bindings")[0]["uuid"]).version == 4
    assert "uuid" not in str(r.get())
    assert r.client.post(BASE+"create", json={}).status_code == 403
    assert r.client.post(BASE+"create", json={}, headers={"origin":"https://wrong","x-tracker":"1"}).status_code == 403
    code = r.post("invite", role="receiver", stationId="lab-a")["code"]
    r.post("join", role="receiver", code=code, stationId="lab-b", status=403)
    r.now += 121
    r.post("join", role="receiver", code=code, stationId="lab-a", status=403)
    viewer = r.join("viewer")
    assert r.get(user=viewer)["assets"][0]["alias"] == r.alias
    r.get("bindings", viewer, 403)
    r.post("end", viewer, 403)
    r.post("start", viewer, 403)
    a = r.station("lab-a")
    r.post("start", a[0], 409)
    code = r.post("invite", role="receiver", stationId="lab-a")["code"]
    r.post("join", role="receiver", code=code, stationId="lab-a", status=409)
    batch = dict(a[1]["stream"], samples=[dict(observedAt=datetime.now(timezone.utc).isoformat(), sampleAgeMs=0,
                 rssiDbm=-60, sequence=1, bindingId=a[1]["bindings"][0]["bindingId"])])
    r.post("observations", viewer, 403, **batch)
    for key in ["sessionId", "streamId", "stationId", "generation", "source"]:
        wrong = dict(batch)
        wrong[key] = dict(stationId="lab-b",generation=2,source=CAMERA).get(key,"wrong")
        r.post("observations", a[0], 403, **wrong)
    batch["samples"] *= 33
    r.post("observations", a[0], 422, **batch)
    r.post("end")
    r.get(user=viewer, status=401)
    assert not r.client.app.state.live.sessions


def test_strict_readings_expiry_and_sequences(room):
    r = room
    a = r.station("lab-a")
    for bad in (False, None, "0", -128, 21, -60.0):
        r.send(a, 1, bad, 422)
    for bad in [dict(sampleAgeMs=1501), dict(observedAt="bad"), dict(sequence=True),
                dict(observedAt=(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat()),
                dict(bindingId="wrong"), dict(deviceId="unexpected")]:
        r.send(a, 1, status=422, **bad)
    assert r.asset()["state"]=="waiting"
    for i in (2,3):
        assert r.send(a, i)["accepted"]==1
    r.now+=4
    for i in (3,1):
        assert r.send(a,i)["accepted"]==0
    assert r.asset()["age"]==4
    r.post("heartbeat", a[0], streamId=a[1]["stream"]["streamId"])
    r.now+=1
    assert r.asset()["state"]=="stale"
    r.now+=10
    assert r.asset()["state"]=="lost"
    assert r.asset()["position"] is None
    r.now+=1
    r.send(a,4)
    assert r.asset()["state"]=="signal_only"
    r.post("stop",a[0],streamId=a[1]["stream"]["streamId"])
    r.send(a,5,status=401)
    assert not r.asset()["stationCount"]


def test_two_assets_sessions_and_generations(room):
    r = room
    other = Room(r.client)
    r.post("configure",source=BLE,addAlias="Other asset")
    r.generation += 1
    a = r.station("lab-a")
    r.send(a,1)
    r.send(a,2,-79,index=1)
    assert [r.asset(i)["readings"][0]["rssiDbm"] for i in range(2)]==[-52,-79]
    assert other.asset()["state"]=="waiting"
    r.post("configure",source=CAMERA)
    r.generation += 1
    r.send(a,3,status=401)
    assert r.asset()["state"]=="waiting"
    assert "rssiDbm" not in str(r.get()) and "trace" not in str(r.get())
    r.post("configure",source=BLE,generation=1,status=409)


def test_two_stations_calibration_walk_dropout_and_recovery(room):
    r=room
    a,b=r.station("lab-a"),r.station("lab-b")
    seq=0
    def feed(x,y,count):
        nonlocal seq
        for _ in range(count):
            seq+=1
            r.send(a,seq,x)
            r.send(b,seq,y)
            r.now+=.5
    feed(-55,-60,12)
    assert r.asset()["stationCount"]==2 and r.asset()["state"]=="signal_only"
    for step, pair in enumerate([(-55,-60),(-52,-79),(-79,-52),(-52,-79),(-79,-52)]):
        r.post("calibrate",assetId=r.asset()["assetId"],step=step)
        feed(*pair,30)
        assert r.asset()["calibration"]["step"]==step+1
    assert r.asset()["calibration"]["offset"]==5
    feed(-79,-52,8)
    assert r.asset()["currentZone"]=="lab-b"
    feed(-52,-79,1)
    assert r.asset()["currentZone"]=="lab-b"
    feed(-55,-60,9)
    assert r.asset()["state"]=="uncertain"
    feed(-79,-52,12)
    r.now+=5
    assert r.asset()["currentZone"] is None and r.asset()["lastConfirmedZone"]=="lab-b"
    feed(-79,-52,1)
    assert r.asset()["currentZone"] is None
    feed(-79,-52,10)
    assert sum(e["alert"] for e in r.get()["events"])==1
    feed(-52,-79,12)
    assert r.asset()["currentZone"]=="lab-a"
    feed(-79,-52,12)
    assert sum(e["alert"] for e in r.get()["events"])==2
    r.post("stop",b[0],streamId=b[1]["stream"]["streamId"])
    assert r.asset()["currentZone"] is None and r.asset()["stationCount"]==1
    assert r.asset()["position"] is None and not r.asset()["calibration"]["ready"]


def test_no_confirmation_by_poll_or_unpaired_packets():
    def rows(v,t):
        return [Sample(t-i/4,t,"",v,"") for i in (2,1,0)]
    c=Calibration(step=5)
    d=decide(BLE,[rows(-52,0),rows(-79,0)],0,0,Decision(),c,new=True)
    assert d.candidate=="lab-a" and not d.current
    assert not decide(BLE,[rows(-52,0),rows(-79,0)],0,2,d,c).current
    assert not decide(BLE,[rows(-52,2),rows(-79,0)],2,2,d,c,new=True).current
    for i in range(10):
        d=decide(BLE,[rows(-52 if i%2 else -95,i),rows(-79,i)],i,i,d,c,new=True)
        assert not d.current


def test_reject_overlapping_calibration():
    rows=[ [Sample(i/2,i/2,"",-70,"") for i in range(30)] for _ in range(2)]
    c=Calibration(started=0,step=2)
    c.collect(rows,15,Rules())
    assert c.step==0 and not c.ready and "separate" in c.message


def test_camera_overlap_expiry_and_restarts(room):
    r=room
    r.post("configure",source=CAMERA)
    r.generation+=1
    a,b=r.station("lab-a",True),r.station("lab-b",True)
    tag=r.join("tag",asset=r.asset()["assetId"],device="phone")
    visual=r.post("tag",tag)["visualToken"]
    other=Room(r.client)
    other.post("configure",source=CAMERA)
    other.generation+=1
    foreign=other.station("lab-a",True)
    other.send(foreign,1,status=422,visualToken=visual)
    for code in ("https://invalid","",r.post("invite",role="viewer")["code"]):
        r.send(a,1,status=422,visualToken=code)
    def see(station,seq):
        assert not r.send(station,seq,visualToken=visual)["accepted"]
        r.now+=.4
        assert r.send(station,seq+1,visualToken=visual)["accepted"]
    see(a,1)
    assert r.asset()["currentZone"]=="lab-a"
    see(b,1)
    assert r.asset()["state"]=="uncertain"
    r.now+=5
    see(b,3)
    r.now+=1
    see(b,5)
    assert sum(e["alert"] for e in r.get()["events"])==1
    assert visual not in str(r.get()) and visual not in str(r.get("summary"))
    r.now+=6
    r.send(b,7,status=422,visualToken=visual)
    assert r.asset()["state"]=="stale" and r.asset()["lastConfirmedZone"]=="lab-b"
    for _ in range(10):
        r.post("stop", b[0], streamId=b[1]["stream"]["streamId"])
        old=b
        b=b[0],r.post("start",b[0])
        r.send(old,8,status=403,visualToken=visual)
