"""Deterministic evidence rules. All times used for decisions are server monotonic seconds."""
from dataclasses import dataclass, replace
from statistics import median
from typing import NamedTuple

STATIONS = ("lab-a", "lab-b")
BLE = "windows_ble"
CAMERA = "camera_qr"
STEPS = ("reference", "near A", "near B", "holdout A", "holdout B")


class Sample(NamedTuple):
    time: float
    receipt: float
    utc: str
    value: int | None
    observed: str


@dataclass(frozen=True)
class Rules:
    window: float = 3
    alignment: float = 2
    minimum: int = 3
    lead: float = 6
    exit: float = 3
    dwell: float = 2
    stale: float = 5
    lost: float = 15


def cadence(rows, now, rules):
    times = sorted(r.time for r in rows if now - r.time <= 15)
    intervals = [b - a for a, b in zip(times, times[1:])]
    ok = (len(times) >= 5 and times[-1] - times[0] >= 5 and now - times[-1] < 2
          and sum(now - t < rules.window for t in times) >= rules.minimum)
    return dict(count=len(times), cadenceMs=round(1000 * median(intervals)) if intervals else None, ready=ok)


def paired_deltas(histories, start, seconds=15):
    # Each second votes once regardless of how many packets one adapter supplies.
    bins = [[[] for _ in range(seconds)] for _ in STATIONS]
    for side, rows in enumerate(histories):
        for r in rows:
            if start <= r.time < start + seconds:
                bins[side][int(r.time - start)].append(r.value)
    return [median(a) - median(b) for a, b in zip(*bins) if a and b]


@dataclass
class Calibration:
    started: float | None = None
    step: int = 0
    offset: float = 0
    message: str = ""
    margin: float = 6

    @property
    def ready(self):
        return self.step == len(STEPS)

    def collect(self, rows, now, rules):
        if self.started is None or now - self.started < 15:
            return
        values = paired_deltas(rows, self.started)
        self.started = None
        if len(values) < 12 or not all(cadence(h, now, rules)["ready"] for h in rows):
            self.message = "Too few paired seconds. Check reception and repeat this step."
            return
        if not self.step:
            self.offset = median(values)
            self.margin = rules.lead
        else:
            direction = 1 if self.step % 2 else -1
            leads = sorted(direction * (v - self.offset) for v in values)
            # At least 80% of paired seconds must separate, including both unseen walks.
            if leads[len(leads) // 5] < self.margin:
                self.step = 0
                self.message = "Zones did not separate reliably. Use signal only or recalibrate."
                return
            if self.step == 1:
                self._near_a = median(leads)
            if self.step == 2:
                self.margin = max(rules.lead, min(self._near_a, median(leads)) / 2)
        self.step += 1
        self.message = "Calibration complete" if self.ready else "Step passed"


@dataclass(frozen=True)
class Decision:
    state: str = "waiting"
    reason: str = "Waiting for a matching observation"
    current: str | None = None
    candidate: str | None = None
    since: float = 0
    pair: tuple = ()
    delta: float | None = None


def decide(source, histories, latest, now, previous, cal, rules=Rules(), *, new=False):
    """A poll can withdraw an assertion. Only a new observation can confirm one."""
    if latest is None:
        return Decision()
    if now - latest >= rules.lost:
        return Decision("lost", "Signal lost" if source == BLE else "Checkpoint out of view")
    if now - latest >= rules.stale:
        return Decision("stale", "No recent observations")
    if source == CAMERA:
        fresh = [s for s, h in zip(STATIONS, histories) if h and now - h[-1].time < rules.stale]
        if len(fresh) == 1 and (new or previous.current == fresh[0]):
            return Decision("zone", "Confirmed visual sighting", fresh[0])
        return Decision("uncertain", "Overlapping sightings" if len(fresh) == 2 else "Awaiting another sighting")

    windows = [[r for r in rows if now - r.time < rules.window] for rows in histories]
    if any(len(w) < rules.minimum for w in windows):
        return Decision("signal_only", "Need recent readings from both stations")
    pair = tuple(w[-1].time for w in windows)
    if abs(pair[0] - pair[1]) > rules.alignment:
        return Decision("signal_only", "Readings too far apart in time")
    if not cal.ready:
        return Decision("signal_only", "Calibration required")
    a, b = (median(r.value for r in w) for w in windows)
    delta = a - b - cal.offset
    side = STATIONS[0 if delta > 0 else 1]
    if previous.current == side and abs(delta) >= rules.exit:
        return Decision("zone", "Sustained corrected signal lead", side, delta=delta)
    if abs(delta) < cal.margin:
        return Decision("uncertain", "Between zones", delta=delta)
    if previous.candidate != side:
        return Decision("uncertain", "Checking sustained lead", candidate=side if new else None,
                        since=min(pair), pair=pair, delta=delta)
    if new and all(x > y for x, y in zip(pair, previous.pair)) and min(pair) - previous.since >= rules.dwell:
        return Decision("zone", "Sustained corrected signal lead", side, delta=delta)
    return replace(previous, delta=delta)
