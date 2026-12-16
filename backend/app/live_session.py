"""Short-lived single-process rehearsal state. Mutations run synchronously on the ASGI event loop."""
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from secrets import token_urlsafe
from statistics import median
from uuid import uuid4

from .errors import ApiError
from .live_estimator import BLE, CAMERA, STATIONS, STEPS, Calibration, Decision, Proximity, Rules, Sample, cadence, decide


def check(ok, message="Not permitted for this role.", status=403):
    if not ok:
        raise ApiError(status, "live_request", message)


def uid():
    return token_urlsafe(12)


def stamp(ago=0):
    return (datetime.now(timezone.utc) - timedelta(seconds=ago)).isoformat()


@dataclass
class Member:
    role: str
    seen: float
    station: str | None = None
    asset: str | None = None
    device: str | None = None
    approved: bool = False
    id: str = field(default_factory=uid)
    stream: str | None = None
    sequence: int = 0
    pending: dict = field(default_factory=dict)

    def public(self):
        return dict(requestId=self.id, role=self.role, stationId=self.station, assetId=self.asset)


@dataclass
class Visit:
    station: str
    entered: float
    seen: float
    active: bool = True


@dataclass
class Asset:
    alias: str
    id: str = field(default_factory=uid)
    uuid: str = field(default_factory=lambda: str(uuid4()))
    binding: str = field(default_factory=uid)
    calibration: Calibration = field(default_factory=Calibration)
    rows: list = field(default_factory=lambda: [deque(maxlen=1200) for _ in STATIONS])
    decision: Decision = field(default_factory=Decision)
    last: Sample | None = None
    confirmed: str | None = None
    confirmed_at: float | None = None
    confirmed_utc: str | None = None
    fresh: set = field(default_factory=set)
    proximity: list = field(default_factory=lambda: [Proximity() for _ in STATIONS])
    filtered: list = field(default_factory=lambda: [None for _ in STATIONS])
    visits: list[Visit] = field(default_factory=list)
    last_ble_seen: float | None = None

    def binding_info(self):
        return dict(assetId=self.id, alias=self.alias, uuid=self.uuid, bindingId=self.binding)

    def record_room(self, room, new):
        # Only time supported by both receivers counts. Polls, dropouts and
        # uncertain intervals never extend a stay or bridge two visits.
        visit = self.visits[-1] if self.visits else None
        if visit and visit.active and room != visit.station:
            visit.active = False
        if not room or not new:
            return
        paired_at = min(rows[-1].time for rows in self.rows)
        if visit and visit.active:
            visit.seen = max(visit.seen, paired_at)
        else:
            self.visits.append(Visit(room, paired_at, paired_at))


class Session:
    def __init__(self, body, now, rules=Rules()):
        self.id = uid()
        self.generation = self.revision = 1
        self.expires = now + 5400
        self.source = BLE
        self.names = dict(zip(STATIONS, (body.labA, body.labB)))
        self.restricted = body.restricted
        self.rules = rules
        self.assets = [Asset(body.alias)]
        self.members = {}
        self.status = {s: "offline" for s in STATIONS}
        self.codes = {}
        self.tags = {}
        self.events = deque(maxlen=100)
        self.totals = Counter()
        self.time_origin = None

    def timestamp(self, instant):
        return (self.time_origin + timedelta(seconds=instant)).isoformat()

    def movement(self, asset_id):
        asset = self.asset(asset_id)
        totals = dict.fromkeys(STATIONS, 0.0)
        visits = []
        for visit in reversed(asset.visits):
            seconds = visit.seen - visit.entered
            totals[visit.station] += seconds
            visits.append(dict(stationId=visit.station, enteredAt=self.timestamp(visit.entered),
                               lastSeenAt=self.timestamp(visit.seen), durationSeconds=round(seconds, 2),
                               active=visit.active))
        return dict(assetId=asset.id, visits=visits,
                    lastSeenAt=self.timestamp(asset.last_ble_seen) if asset.last_ble_seen is not None else None,
                    secondsByRoom={key:round(value, 2) for key, value in totals.items()})

    def event(self, text, asset=None, alert=False):
        self.events.appendleft(dict(time=stamp(), text=text, source=self.source, generation=self.generation,
                                    assetId=asset.id if asset else None, alias=asset.alias if asset else None,
                                    alert=alert))
        self.revision += 1

    def asset(self, key):
        result = next((a for a in self.assets if a.id == key), None)
        check(result, "Unknown asset.", 404)
        return result

    def member(self, key):
        m = next((m for m in self.members.values() if m.id == key), None)
        check(m, "Request expired.", 404)
        return m

    def admit(self, m):
        check(len(self.members) < 24, "Session full.", 409)
        if m.station:
            check(not any(other.station == m.station for other in self.members.values()),
                  "Station already assigned. Ask the host to release it.", 409)
        if m.role in ("checkpoint", "tag"):
            check(m.device and not any(x.device == m.device and x.role in ("checkpoint", "tag")
                                        for x in self.members.values()),
                  "Use separate devices for each checkpoint and moving tag.", 409)
        token = token_urlsafe(32)
        self.members[token] = m
        self.revision += 1
        return dict(credential=token, sessionId=self.id, generation=self.generation, **m.public())

    def close(self, m, now, status="paused", remove=False):
        if m.station and m.approved:
            self.status[m.station] = status
            for a in self.assets:
                a.rows[STATIONS.index(m.station)].clear()
                if self.source == BLE:
                    a.calibration = Calibration()
                    a.proximity[STATIONS.index(m.station)] = Proximity()
                self.evaluate(a, now)
            self.event(f"{self.names[m.station]} · {status}")
        m.stream = None
        m.pending.clear()
        if m.role == "tag":
            self.tags = {t: data for t, data in self.tags.items() if data[2] != m.id}
        if remove:
            self.members = {k: v for k, v in self.members.items() if v is not m}
        self.revision += 1

    def reset(self, source):
        self.generation += 1
        self.members = {k: m for k, m in self.members.items() if m.role in ("host", "viewer") and m.approved}
        self.codes.clear()
        self.tags.clear()
        self.source = source
        self.status = {s: "offline" for s in STATIONS}
        for asset in self.assets:
            asset.record_room(None, False)
        self.assets = [Asset(a.alias, a.id, a.uuid, visits=a.visits, last_ble_seen=a.last_ble_seen)
                       for a in self.assets]
        self.event("Configuration changed. Join stations again.")

    def tick(self, now):
        self.codes = {k: v for k, v in self.codes.items() if v[0] > now}
        self.tags = {k: v for k, v in self.tags.items() if v[0] > now}
        for m in list(self.members.values()):
            if ((not m.approved or (m.role == "receiver" and not m.stream)) and now - m.seen > 120
                    or m.stream and now - m.seen > 15):
                self.close(m, now, "offline", True)
        for a in self.assets:
            for rows in a.rows:
                while rows and now - rows[0].time > 60:
                    rows.popleft()
            if a.calibration.started is not None and now - a.calibration.started >= 15:
                a.calibration.collect(a.rows, now, self.rules)
                if a.calibration.ready:
                    levels = a.calibration.room_levels
                    for i, proximity in enumerate(a.proximity):
                        if not proximity.manual:
                            proximity.near = proximity.far = None
                            proximity.fit(levels[i][i], levels[1-i][i])
                self.event(a.calibration.message, a)
            for proximity, rows in zip(a.proximity, a.rows):
                if proximity.started is not None and now - proximity.started >= 8:
                    proximity.collect(rows)
                    self.revision += 1
            self.evaluate(a, now)

    def evaluate(self, a, now, new=False):
        active = {s for s, rows in zip(STATIONS, a.rows) if rows and now - rows[-1].time < self.rules.stale}
        for s in active ^ a.fresh:
            self.event(self.names[s] + (" · receiving" if s in active else " · observation expired"), a)
        a.fresh = active
        d = decide(self.source, a.rows, a.last.time if a.last else None, now, a.decision,
                   a.calibration, self.rules, new=new)
        if d != a.decision:
            self.revision += 1
        a.decision = d
        if self.source == BLE:
            for i, rows in enumerate(a.rows):
                values = [r.value for r in rows if now - r.time < self.rules.window]
                a.filtered[i] = median(values) if values and STATIONS[i] in active else None
                a.proximity[i].update(a.filtered[i])
            a.record_room(d.current, new)
        if new and d.current:
            if d.current != a.confirmed:
                alert = d.current == self.restricted
                text = ("Estimated near " if self.source == BLE else "Seen at checkpoint ") + self.names[d.current]
                self.event(("Restricted · " if alert else "") + text, a, alert)
                self.totals[self.source + "_transitions"] += 1
                self.totals[self.source + "_alerts"] += int(alert)
            confirmed_at = min(h[-1].time for h in a.rows) if self.source == BLE else a.last.time
            a.confirmed, a.confirmed_at, a.confirmed_utc = d.current, confirmed_at, self.timestamp(confirmed_at)

    def start(self, m, now):
        check(m.station and m.approved)
        check(not m.stream, "Already observing. Stop the original stream first.", 409)
        m.stream, m.sequence, m.seen = uid(), 0, now
        self.status[m.station] = "starting"
        self.revision += 1
        stream = dict(schemaVersion=1, generation=self.generation, sessionId=self.id,
                      streamId=m.stream, stationId=m.station, source=self.source)
        result = dict(stream=stream, name=self.names[m.station])
        if self.source == BLE:
            result["bindings"] = [a.binding_info() for a in self.assets]
        return result

    def ingest(self, m, body, now):
        check(m.stream and m.stream == body.streamId and m.station == body.stationId
              and body.sessionId == self.id and body.generation == self.generation and body.source == self.source,
              "Closed or mismatched stream. Request a new station code.")
        targets = {}
        if self.source == BLE:
            targets = {a.binding: a for a in self.assets}
        else:
            targets = {t: self.asset(data[1]) for t, data in self.tags.items()}
        # Validate the entire envelope before consuming a sequence number.
        valid = []
        for sample in body.samples:
            key = sample.bindingId if self.source == BLE else sample.visualToken
            check(key in targets, "Unknown binding or expired visual tag.", 422)
            valid.append((sample, targets[key]))
        accepted = 0
        for sample, a in valid:
            if sample.sequence <= m.sequence:
                continue
            m.sequence = sample.sequence
            lag = sample.sampleAgeMs / 1000
            t = now - lag
            rows = a.rows[STATIONS.index(m.station)]
            if rows and t < rows[-1].time:
                continue
            if self.source == CAMERA:
                previous = m.pending.get(a.id)
                if not previous or previous[0] != sample.visualToken or t - previous[1] > 1.5:
                    m.pending[a.id] = (sample.visualToken, t)
                    continue
                if t - previous[1] < .15 or (rows and t - rows[-1].time < .6):
                    continue
                del m.pending[a.id]
            if self.time_origin is None:
                self.time_origin = datetime.now(timezone.utc) - timedelta(seconds=now)
            r = Sample(t, now, self.timestamp(t), sample.rssiDbm, sample.observedAt)
            rows.append(r)
            if a.last is None or r.time >= a.last.time:
                a.last = r
                if self.source == BLE:
                    a.last_ble_seen = t
            accepted += 1
            self.totals[self.source + "_observations"] += 1
            self.revision += 1
            self.evaluate(a, now, new=True)
        m.seen = now
        return dict(accepted=accepted, revision=self.revision)

    def snapshot(self, m, now):
        result = dict(**m.public(), sessionId=self.id, approved=m.approved, generation=self.generation,
                      revision=self.revision, source=self.source)
        if not m.approved:
            return result
        result.update(stations=[dict(id=s, name=self.names[s], status=self.status[s],
                                     restricted=self.restricted == s) for s in STATIONS],
                      assets=[self.describe(a, now) for a in self.assets], events=list(self.events),
                      expiresIn=int(self.expires - now), observing=bool(m.stream))
        if m.role == "host":
            result["members"] = [dict(**other.public(), approved=other.approved, online=now-other.seen < 15)
                                 for other in self.members.values() if other is not m]
        return result

    def describe(self, a, now):
        d = a.decision
        data = dict(assetId=a.id, alias=a.alias, state=d.state, reason=d.reason, currentZone=d.current,
                    lastConfirmedZone=a.confirmed, lastConfirmedAt=a.confirmed_utc, position=None,
                    confirmedAge=None if a.confirmed_at is None else now - a.confirmed_at,
                    lastObservedAt=a.last.utc if a.last else None, age=now-a.last.time if a.last else None,
                    stationCount=len(a.fresh), readings=[])
        for i, (s, h) in enumerate(zip(STATIONS, a.rows)):
            reading = dict(stationId=s, age=now-h[-1].time if h else None,
                           receiptAge=now-h[-1].receipt if h else None, fresh=s in a.fresh)
            if self.source == BLE:
                p = a.proximity[i]
                level = "Signal Lost" if h and now - h[-1].time >= self.rules.lost else p.level
                reading.update(cadence(h, now, self.rules), rssiDbm=h[-1].value if h else None,
                               filteredDbm=a.filtered[i], proximity=level, thresholds=p.describe(now),
                               trace=[[round(now-r.time, 3), r.value] for r in h if now-r.time <= 30])
            data["readings"].append(reading)
        if self.source == BLE:
            c = a.calibration
            data.update(delta=d.delta, calibration=dict(ready=c.ready, step=c.step, message=c.message,
                        next=None if c.ready else STEPS[c.step], margin=c.margin, offset=c.offset,
                        remaining=None if c.started is None else max(0, 15 - (now - c.started))))
        return data
