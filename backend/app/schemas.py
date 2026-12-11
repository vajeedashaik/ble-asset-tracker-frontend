"""Pydantic models for integration contract v1. Field names/types follow the frozen contract."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def validate_utc_iso(value: str) -> str:
    """Accept ISO-8601 with an explicit UTC designator (Z or +00:00)."""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"not an ISO-8601 timestamp: {value!r}") from exc
    if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError(f"timestamp must be UTC: {value!r}")
    return value


def _finite(v: float, name: str) -> float:
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite")
    return v


def validate_rssi_map(v: dict[str, float | None]) -> dict[str, float | None]:
    for k, val in v.items():
        if not isinstance(k, str) or not k:
            raise ValueError("anchor ids must be non-empty strings")
        if val is not None:
            _finite(val, f"rssi[{k}]")
    return v


class ReplayStatus(str, Enum):
    idle = "idle"
    running = "running"
    paused = "paused"
    completed = "completed"
    error = "error"


class Asset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str
    floor_id: str
    observed_at: str
    source_timestamp: str | None = None
    x: float
    y: float
    room_id: str | None = None
    confidence: float | None = None
    confidence_kind: Literal["unavailable", "uncalibrated_score", "calibrated_probability"] = "unavailable"
    source: str = "dataset_replay"
    model_mode: Literal["mock", "trained"]
    rssi: dict[str, float | None]
    sequence: int

    @field_validator("x", "y")
    @classmethod
    def _xy(cls, v: float) -> float:
        return _finite(v, "coordinate")

    @field_validator("observed_at")
    @classmethod
    def _obs(cls, v: str) -> str:
        return validate_utc_iso(v)

    @field_validator("source_timestamp")
    @classmethod
    def _src(cls, v: str | None) -> str | None:
        return None if v is None else validate_utc_iso(v)

    @field_validator("rssi")
    @classmethod
    def _rssi(cls, v):
        return validate_rssi_map(v)

    @model_validator(mode="after")
    def _conf(self):
        if self.confidence is not None:
            if not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
                raise ValueError("confidence must be null or within [0, 1]")
            if self.confidence_kind == "unavailable":
                raise ValueError("confidence given but confidence_kind is 'unavailable'")
        elif self.confidence_kind != "unavailable":
            raise ValueError("confidence_kind must be 'unavailable' when confidence is null")
        return self


class Alert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alert_id: str
    asset_id: str
    type: Literal["zone_violation"] = "zone_violation"
    observed_at: str
    message: str
    sequence: int

    @field_validator("observed_at")
    @classmethod
    def _obs(cls, v: str) -> str:
        return validate_utc_iso(v)


class Bounds(BaseModel):
    xmin: float
    xmax: float
    ymin: float
    ymax: float

    @model_validator(mode="after")
    def _ok(self):
        vals = (self.xmin, self.xmax, self.ymin, self.ymax)
        if not all(math.isfinite(v) for v in vals) or self.xmin >= self.xmax or self.ymin >= self.ymax:
            raise ValueError("invalid bounds")
        return self


class Room(BaseModel):
    room_id: str
    name: str
    polygon: list[list[float]]

    @field_validator("polygon")
    @classmethod
    def _poly(cls, v):
        if len(v) < 3 or any(len(p) != 2 or not all(math.isfinite(c) for c in p) for p in v):
            raise ValueError("polygon needs >= 3 finite [x, y] points")
        return v


class Anchor(BaseModel):
    anchor_id: str
    x: float
    y: float

    @field_validator("x", "y")
    @classmethod
    def _xy(cls, v: float) -> float:
        return _finite(v, "anchor coordinate")


class Floor(BaseModel):
    floor_id: str
    coordinate_unit: Literal["m"] = "m"
    bounds: Bounds
    geometry_source: Literal["illustrative", "dataset"]
    rooms: list[Room] = []
    anchors: list[Anchor] = []


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    model_mode: Literal["mock", "trained"]
    dataset_ready: bool


class AssetsResponse(BaseModel):
    items: list[Asset]
    replay_status: ReplayStatus


class HistoryResponse(BaseModel):
    items: list[Asset]


class AlertsResponse(BaseModel):
    items: list[Alert]


class ReplayResponse(BaseModel):
    replay_status: ReplayStatus


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
