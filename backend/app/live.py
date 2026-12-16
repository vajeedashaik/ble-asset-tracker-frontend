"""Live-only routes. No replay engine, fixture files or model state enter this module."""
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .live_estimator import BLE, CAMERA, STATIONS, Calibration, cadence
from .live_session import Asset, Member, Session, check

WEB = Path(__file__).with_name("live_web")
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32, pattern=r"^[^\x00-\x1f]+$")]
Station = Literal["lab-a", "lab-b"]
Role = Literal["receiver", "viewer", "tag", "checkpoint"]


class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_max_length=128)


class Create(Input):
    alias: Label
    labA: Label
    labB: Label
    restricted: Station | None = None
    serviceUuid: Annotated[str, StringConstraints(
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    )] | None = None


class Join(Input):
    code: str
    role: Role
    stationId: Station | None = None
    device: str | None = None


class Generation(Input):
    generation: int


class Invite(Generation):
    role: Role
    stationId: Station | None = None
    assetId: str | None = None


class RequestId(Generation):
    requestId: str


class Change(Generation):
    source: Literal["windows_ble", "camera_qr"]
    addAlias: Label | None = None


class Calibrate(Generation):
    assetId: str
    step: int


class CalibrateProximity(Generation):
    assetId: str
    stationId: Station
    point: Literal["near", "far", "cancel"]


class Status(Input):
    streamId: str | None = None
    status: Literal["scanning", "paused", "failed", "missing", "disabled", "busy", "denied"] = "paused"


class Reading(Input):
    sequence: int = Field(gt=0, le=2**53-1)
    observedAt: str
    sampleAgeMs: int = Field(ge=0, le=1500)
    rssiDbm: int | None = Field(default=None, ge=-127, le=20)
    bindingId: str | None = None
    visualToken: str | None = None

    @model_validator(mode="after")
    def validate_sample(self):
        t = datetime.fromisoformat(self.observedAt)
        if t.utcoffset() != timedelta(0) or abs((datetime.now(timezone.utc)-t).total_seconds()) > 3:
            raise ValueError("Check station UTC clock or delayed batch")
        if self.visualToken is None:
            if not self.bindingId or self.rssiDbm is None:
                raise ValueError("Expected binding and integer RSSI")
        elif self.bindingId is not None or self.rssiDbm is not None:
            raise ValueError("Mixed sources")
        return self


class Batch(Generation):
    schemaVersion: int = Field(ge=1, le=1)
    sessionId: str
    stationId: Station
    streamId: str
    source: Literal["windows_ble", "camera_qr"]
    samples: list[Reading] = Field(min_length=1, max_length=32)


class Registry:
    def __init__(self, clock=time.monotonic):
        self.sessions = {}
        self.clock = clock
        self.window = None
        self.rates = Counter()

    def prune(self):
        now = self.clock()
        self.sessions = {k: s for k, s in self.sessions.items() if s.expires > now}

    async def cleanup(self):
        while True:
            await asyncio.sleep(1)
            self.prune()
            for s in self.sessions.values():
                s.tick(self.clock())

    def limit(self, request):
        window = int(self.clock() // 60)
        if window != self.window:
            self.window = window
            self.rates.clear()
        path = request.url.path.split("/")[-1]
        key = (request.client.host if request.client else "", path)
        self.rates[key] += 1
        limit = {"create": 20, "join": 60, "invite": 60, "tag": 60}.get(path, 2400)
        check(self.rates[key] <= limit, "Too many requests. Wait a minute.", 429)

    def auth(self, request):
        token = request.headers.get("authorization", "")
        self.prune()
        if token.startswith("Bearer "):
            for s in self.sessions.values():
                m = s.members.get(token[7:])
                if m:
                    now = self.clock()
                    s.tick(now)
                    check(token[7:] in s.members, "Request or stream expired.", 401)
                    return s, m, now
        check(False, "Session ended or expired. Request a new code.", 401)


def install(app):
    registry = app.state.live = Registry()

    @app.middleware("http")
    async def guard(request, call_next):
        path = request.url.path
        if path.startswith("/api/v1/live/"):
            origin = str(request.base_url).rstrip("/")
            safe = request.url.scheme == "https" or request.url.hostname in ("localhost", "127.0.0.1", "::1")
            if (not safe or request.headers.get("origin", origin) != origin or
                    (request.method == "POST" and request.headers.get("x-tracker") != "1")):
                return JSONResponse({"error": {"message": "Use the same trusted HTTPS site."}}, 403)
            if request.method == "POST":
                size = request.headers.get("content-length", "")
                if not size.isdigit() or len(size) > 6 or int(size) > 16384:
                    return JSONResponse({"error": {"message": "Invalid batch size."}}, 413)
        response = await call_next(request)
        if path in ("/", "/live") or path.startswith(("/live/", "/api/v1/live/")):
            response.headers.update({
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            })
        return response

    @app.get("/", include_in_schema=False)
    @app.get("/live", include_in_schema=False)
    async def index():
        return FileResponse(WEB / "index.html")

    app.mount("/live/static", StaticFiles(directory=WEB), name="live-files")

    async def throttle(request: Request):
        registry.limit(request)

    async def auth(request: Request):
        return registry.auth(request)

    async def host(request: Request):
        s, m, now = registry.auth(request)
        check(m.role == "host")
        return s, now

    def current(s, body):
        check(body.generation == s.generation, "Configuration changed. Refresh first.", 409)

    api = APIRouter(prefix="/api/v1/live", tags=["live"], dependencies=[Depends(throttle)])

    @api.get("/preflight")
    async def preflight():
        return dict(schemaVersion=1, canReuseBeacon=True, experiments=os.getenv("EXPERIMENTS_URL", ""))

    @api.post("/create")
    async def create(body: Create):
        registry.prune()
        check(len(registry.sessions) < 32, "Rehearsal service full.", 429)
        check(body.labA.casefold() != body.labB.casefold(), "Give stations different names.", 422)
        now = registry.clock()
        s = Session(body, now)
        if body.serviceUuid:
            s.assets[0].uuid = body.serviceUuid.lower()
        registry.sessions[s.id] = s
        return s.admit(Member("host", now, approved=True))

    @api.post("/invite")
    async def invite(body: Invite, state=Depends(host)):
        s, now = state
        current(s, body)
        if body.role == "tag":
            check(s.source == CAMERA and body.assetId)
            s.asset(body.assetId)
        elif body.role != "viewer":
            check(body.stationId and body.role == ("receiver" if s.source == BLE else "checkpoint"))
        check(bool(body.stationId) == (body.role in ("receiver", "checkpoint")))
        check(bool(body.assetId) == (body.role == "tag"))
        check(len(s.codes) < 24, "Wait for unused codes to expire.", 429)
        while True:
            code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
            if not any(code in room.codes for room in registry.sessions.values()):
                break
        s.codes[code] = (now + 120, body)
        return dict(code=code, expiresIn=120)

    @api.post("/join")
    async def join(body: Join):
        registry.prune()
        now = registry.clock()
        for s in registry.sessions.values():
            if body.code not in s.codes:
                continue
            s.tick(now)
            check(body.code in s.codes, "Code expired. Request a new one.")
            _, ticket = s.codes[body.code]
            check(body.role == ticket.role and body.stationId == ticket.stationId, "Wrong role or station code.")
            result = s.admit(Member(body.role, now, body.stationId, ticket.assetId, body.device))
            del s.codes[body.code]
            return result
        check(False, "Invalid, expired or already used code. Request a new one.")

    @api.post("/approve")
    async def approve(body: RequestId, state=Depends(host)):
        s, now = state
        current(s, body)
        m = s.member(body.requestId)
        check(not m.approved, "Already approved.", 409)
        m.approved, m.seen = True, now
        if m.station:
            s.status[m.station] = "joined"
        s.event(f"{s.names.get(m.station, m.role.title())} joined")
        return m.public()

    @api.post("/remove")
    async def remove(body: RequestId, state=Depends(host)):
        s, now = state
        current(s, body)
        m = s.member(body.requestId)
        check(m.role != "host")
        s.close(m, now, "offline", True)
        return {}

    @api.post("/configure")
    async def configure(body: Change, state=Depends(host)):
        s, _ = state
        current(s, body)
        if body.addAlias:
            check(len(s.assets) < 6 and all(a.alias.casefold() != body.addAlias.casefold() for a in s.assets),
                  "Use a unique alias. Maximum six assets.", 409)
            s.assets.append(Asset(body.addAlias))
        s.reset(body.source)
        return dict(generation=s.generation)

    @api.get("/bindings")
    async def bindings(state=Depends(host)):
        s, _ = state
        check(s.source == BLE)
        return [a.binding_info() for a in s.assets]

    @api.post("/calibrate")
    async def calibrate(body: Calibrate, state=Depends(host)):
        s, now = state
        current(s, body)
        a = s.asset(body.assetId)
        check(s.source == BLE and a.calibration.started is None and a.calibration.step == body.step,
              "Check calibration step.", 409)
        check(all(p.started is None and p.reference is None for p in a.proximity),
              "Finish or cancel proximity calibration first.", 409)
        check(all(cadence(h, now, s.rules)["ready"] for h in a.rows), "Both stations need a recent cadence check.", 409)
        if a.calibration.ready:
            a.calibration = Calibration()
            s.evaluate(a, now)
        a.calibration.started = now
        a.calibration.message = "Collecting paired readings"
        s.revision += 1
        return {}

    @api.post("/proximity")
    async def proximity(body: CalibrateProximity, state=Depends(host)):
        s, now = state
        current(s, body)
        a = s.asset(body.assetId)
        check(s.source == BLE and a.calibration.started is None, "Check the tracking source and room calibration.", 409)
        p = a.proximity[STATIONS.index(body.stationId)]
        if body.point == "cancel":
            p.reference = p.started = None
            p.message = ""
        else:
            check(p.started is None and (body.point == "near") == (p.reference is None),
                  "Check the current proximity step.", 409)
            check(body.stationId in a.fresh, "Wait for a fresh reading from this receiver.", 409)
            p.started = now
            p.message = "Hold the phone still."
        s.revision += 1
        return {}

    @api.get("/snapshot")
    async def snapshot(history: str | None = None, state=Depends(auth)):
        s, m, now = state
        result = s.snapshot(m, now)
        if history and s.source == BLE and m.approved:
            result["movement"] = s.movement(history)
        return result

    @api.post("/start")
    async def start(body: Generation, state=Depends(auth)):
        s, m, now = state
        current(s, body)
        return s.start(m, now)

    @api.post("/heartbeat")
    async def heartbeat(body: Status, state=Depends(auth)):
        s, m, now = state
        check(m.approved and body.streamId == m.stream, "Closed stream.", 409)
        m.seen = now
        if m.stream and body.status == "scanning" and s.status[m.station] != "scanning":
            s.status[m.station] = "scanning"
            s.revision += 1
        return {}

    @api.post("/tag")
    async def tag(body: Generation, state=Depends(auth)):
        s, m, now = state
        current(s, body)
        check(s.source == CAMERA and m.role == "tag" and m.approved)
        token = "AT1." + secrets.token_urlsafe(24)
        s.tags[token] = (now + 12, m.asset, m.id)
        return dict(visualToken=token, expiresIn=12)

    @api.post("/observations")
    async def observations(body: Batch, state=Depends(auth)):
        s, m, now = state
        return s.ingest(m, body, now)

    @api.post("/stop")
    async def stop(body: Status, state=Depends(auth)):
        s, m, now = state
        check(m.stream and m.stream == body.streamId and body.status != "scanning")
        s.close(m, now, body.status, remove=m.role == "receiver")
        return {}

    @api.post("/leave")
    async def leave(state=Depends(auth)):
        s, m, now = state
        check(m.role != "host", "The host must end the session.")
        s.close(m, now, "offline", True)
        return {}

    @api.post("/end")
    async def end(body: Generation, state=Depends(host)):
        s, _ = state
        current(s, body)
        del registry.sessions[s.id]
        return {}

    @api.get("/summary")
    async def summary(state=Depends(host)):
        s, _ = state
        return dict(schemaVersion=1, totals=dict(s.totals), assets=len(s.assets))

    app.include_router(api)
