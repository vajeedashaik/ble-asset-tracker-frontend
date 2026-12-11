"""Single place that knows endpoint strings. Views receive ApiResult values, never exceptions."""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import requests

from formatting import is_number, parse_ts

TIMEOUT_SECONDS = 3.0
MODEL_MODES = {"mock", "trained"}
CONFIDENCE_KINDS = {"unavailable", "uncalibrated_score", "calibrated_probability"}
REPLAY_STATUSES = {"idle", "running", "paused", "completed", "error"}
_TRANSIENT_STATUS = {502, 503, 504}
_DEFAULT_CODES = {404: "not_found", 422: "invalid_input", 503: "unavailable"}


@dataclass
class ApiResult:
    ok: bool
    data: Any = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    status_code: Optional[int] = None

    @staticmethod
    def success(data: Any, status: Optional[int] = None) -> "ApiResult":
        return ApiResult(True, data=data, status_code=status)

    @staticmethod
    def failure(code: str, message: str, status: Optional[int] = None) -> "ApiResult":
        return ApiResult(False, error_code=code, error_message=message, status_code=status)


class ValidationError(ValueError):
    pass


# ----------------------------------------------------------------------------- validators
def _req(d: Any, key: str, where: str) -> Any:
    if not isinstance(d, dict):
        raise ValidationError(f"{where} must be an object")
    if key not in d:
        raise ValidationError(f"{where} is missing required key '{key}'")
    return d[key]


def _str(d: Any, key: str, where: str) -> str:
    v = _req(d, key, where)
    if not isinstance(v, str):
        raise ValidationError(f"{where}.{key} must be a string")
    return v


def _num_or_null(d: Any, key: str, where: str) -> Optional[float]:
    v = _req(d, key, where)
    if v is not None and not is_number(v):
        raise ValidationError(f"{where}.{key} must be a finite number or null")
    return v


def _enum(d: Any, key: str, allowed: set, where: str) -> str:
    v = _req(d, key, where)
    if v not in allowed:
        raise ValidationError(f"{where}.{key} must be one of {sorted(allowed)}, got {v!r}")
    return v


def _list(d: Any, key: str, where: str) -> list:
    v = _req(d, key, where)
    if not isinstance(v, list):
        raise ValidationError(f"{where}.{key} must be a list")
    return v


def validate_asset(a: Any, where: str = "asset") -> None:
    for k in ("asset_id", "floor_id", "source", "observed_at"):
        _str(a, k, where)
    if parse_ts(a["observed_at"]) is None:
        raise ValidationError(f"{where}.observed_at is not an ISO-8601 timestamp")
    src_ts = a.get("source_timestamp")
    if src_ts is not None:
        if not isinstance(src_ts, str) or parse_ts(src_ts) is None:
            raise ValidationError(f"{where}.source_timestamp must be an ISO-8601 timestamp or null")
    _num_or_null(a, "x", where)
    _num_or_null(a, "y", where)
    room = _req(a, "room_id", where)
    if room is not None and not isinstance(room, str):
        raise ValidationError(f"{where}.room_id must be a string or null")
    conf = _num_or_null(a, "confidence", where)
    if conf is not None and not (0 <= conf <= 1):
        raise ValidationError(f"{where}.confidence must be within [0, 1]")
    kind = _enum(a, "confidence_kind", CONFIDENCE_KINDS, where)
    if conf is None and kind != "unavailable":
        raise ValidationError(f"{where}.confidence_kind must be 'unavailable' when confidence is null")
    if conf is not None and kind == "unavailable":
        raise ValidationError(f"{where}.confidence_kind cannot be 'unavailable' when confidence is provided")
    _enum(a, "model_mode", MODEL_MODES, where)
    seq = _req(a, "sequence", where)
    if not isinstance(seq, int) or isinstance(seq, bool):
        raise ValidationError(f"{where}.sequence must be an integer")
    rssi = a.get("rssi")
    if rssi is not None:
        if not isinstance(rssi, dict):
            raise ValidationError(f"{where}.rssi must be an object or null")
        for anchor, val in rssi.items():
            if val is not None and not is_number(val):
                raise ValidationError(f"{where}.rssi.{anchor} must be a number or null")


def validate_assets_response(d: Any) -> None:
    for i, a in enumerate(_list(d, "items", "assets response")):
        validate_asset(a, f"assets.items[{i}]")
    _enum(d, "replay_status", REPLAY_STATUSES, "assets response")


def validate_history_response(d: Any) -> None:
    for i, a in enumerate(_list(d, "items", "history response")):
        validate_asset(a, f"history.items[{i}]")


def validate_alerts_response(d: Any) -> None:
    for i, al in enumerate(_list(d, "items", "alerts response")):
        w = f"alerts.items[{i}]"
        for k in ("alert_id", "asset_id", "type", "observed_at", "message"):
            _str(al, k, w)
        if parse_ts(al["observed_at"]) is None:
            raise ValidationError(f"{w}.observed_at is not an ISO-8601 timestamp")
        if "sequence" in al and (not isinstance(al["sequence"], int) or isinstance(al["sequence"], bool)):
            raise ValidationError(f"{w}.sequence must be an integer")


def validate_floor(f: Any) -> None:
    _str(f, "floor_id", "floor")
    if _str(f, "coordinate_unit", "floor") != "m":
        raise ValidationError("floor.coordinate_unit must be 'm' (contract v1)")
    _str(f, "geometry_source", "floor")
    b = _req(f, "bounds", "floor")
    vals = {k: _req(b, k, "floor.bounds") for k in ("xmin", "xmax", "ymin", "ymax")}
    if not all(is_number(v) for v in vals.values()) or vals["xmin"] >= vals["xmax"] or vals["ymin"] >= vals["ymax"]:
        raise ValidationError("floor.bounds must be finite numbers with min < max")
    for i, r in enumerate(_list(f, "rooms", "floor")):
        w = f"floor.rooms[{i}]"
        _str(r, "room_id", w)
        _str(r, "name", w)
        for j, p in enumerate(_list(r, "polygon", w)):
            if not (isinstance(p, list) and len(p) == 2 and all(is_number(c) for c in p)):
                raise ValidationError(f"{w}.polygon[{j}] must be [x, y] numbers")
    for i, an in enumerate(_list(f, "anchors", "floor")):
        w = f"floor.anchors[{i}]"
        _str(an, "anchor_id", w)
        if not (is_number(_req(an, "x", w)) and is_number(_req(an, "y", w))):
            raise ValidationError(f"{w}.x/y must be numbers")


def validate_health(h: Any) -> None:
    _str(h, "status", "health")
    _enum(h, "model_mode", MODEL_MODES, "health")
    if not isinstance(_req(h, "dataset_ready", "health"), bool):
        raise ValidationError("health.dataset_ready must be a boolean")


def validate_replay(d: Any) -> None:
    _enum(d, "replay_status", REPLAY_STATUSES, "replay response")


def _reject_constant(name: str):
    raise ValueError(f"non-standard JSON constant {name}")


def parse_json_strict(text: str) -> Any:
    """json.loads that rejects NaN / Infinity (contract: JSON must not contain NaN)."""
    return json.loads(text, parse_constant=_reject_constant)


# ----------------------------------------------------------------------------- real client
_UNREACHABLE_CODES = {"connection_error", "timeout"}
# After a GET finds the backend unreachable, other GETs within this window fail fast instead of each waiting for
# their own connect timeout (a refused localhost connect takes ~2 s on Windows). Shorter than the poll interval,
# so the next refresh always tries the network again.
FAIL_FAST_SECONDS = 1.5


class ApiClient:
    def __init__(self, base_url: str, timeout: float = TIMEOUT_SECONDS, session: Any = None,
                 clock: Callable[[], float] = time.monotonic):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.is_fixture = False
        self._clock = clock
        self._down: Optional[tuple] = None  # (until, ApiResult) after the backend was found unreachable

    def _request(self, method: str, path: str, params: Optional[dict] = None,
                 validator: Optional[Callable[[Any], None]] = None) -> ApiResult:
        if method == "GET" and self._down is not None:
            until, last = self._down
            if self._clock() < until:
                return ApiResult.failure(last.error_code, last.error_message + " (not retried within this refresh)")
            self._down = None
        attempts = 2 if method == "GET" else 1  # retry GET once; never retry POST
        result = ApiResult.failure("unknown", "request not attempted")
        for _ in range(attempts):
            result, transient = self._once(method, path, params, validator)
            if result.ok or not transient:
                break
        if result.ok:
            self._down = None
        elif result.error_code in _UNREACHABLE_CODES:
            self._down = (self._clock() + FAIL_FAST_SECONDS, result)
        return result

    def _once(self, method, path, params, validator):
        url = self.base_url + path
        try:
            resp = self.session.request(method, url, params=params, timeout=self.timeout)
        except requests.exceptions.Timeout:
            return ApiResult.failure("timeout", f"No response within {self.timeout:g} s"), True
        except requests.exceptions.ConnectionError:
            return ApiResult.failure("connection_error", f"Cannot connect to {self.base_url}"), True
        except requests.exceptions.RequestException as exc:
            return ApiResult.failure("request_error", str(exc)), False

        status = resp.status_code
        transient = status in _TRANSIENT_STATUS
        try:
            body = parse_json_strict(resp.text)
        except ValueError as exc:
            code = "invalid_json" if status < 400 else _DEFAULT_CODES.get(status, f"http_{status}")
            msg = f"Response was not valid JSON ({exc})" if status < 400 else f"HTTP {status} with non-JSON body"
            return ApiResult.failure(code, msg, status), transient

        if status >= 400:
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict) and isinstance(err.get("message"), str):
                code = err.get("code") if isinstance(err.get("code"), str) else _DEFAULT_CODES.get(status, f"http_{status}")
                return ApiResult.failure(code, err["message"], status), transient
            return ApiResult.failure(_DEFAULT_CODES.get(status, f"http_{status}"), f"HTTP {status}", status), transient

        try:
            if validator:
                validator(body)
        except ValidationError as exc:
            return ApiResult.failure("invalid_response", str(exc), status), False
        return ApiResult.success(body, status), False

    # endpoint methods (the only place paths appear)
    def health(self): return self._request("GET", "/health", validator=validate_health)
    def floor(self): return self._request("GET", "/api/v1/floor", validator=validate_floor)
    def assets(self): return self._request("GET", "/api/v1/assets", validator=validate_assets_response)

    def history(self, asset_id: str, limit: int = 100):
        from urllib.parse import quote
        return self._request("GET", f"/api/v1/assets/{quote(asset_id, safe='')}/history",
                             params={"limit": limit}, validator=validate_history_response)

    def alerts(self, limit: int = 50):
        return self._request("GET", "/api/v1/alerts", params={"limit": limit}, validator=validate_alerts_response)

    def replay_start(self): return self._request("POST", "/api/v1/replay/start", validator=validate_replay)
    def replay_stop(self): return self._request("POST", "/api/v1/replay/stop", validator=validate_replay)
    def replay_reset(self): return self._request("POST", "/api/v1/replay/reset", validator=validate_replay)


# ----------------------------------------------------------------------------- fixture adapter
class FixtureClient:
    """Same interface as ApiClient, reading frontend/fixtures/*.json. Only used when DEMO_FIXTURES=true."""

    def __init__(self, directory: Optional[Path] = None):
        self.dir = Path(directory) if directory else Path(__file__).resolve().parent / "fixtures"
        self.is_fixture = True

    def _load(self, name: str, validator: Optional[Callable[[Any], None]] = None) -> ApiResult:
        try:
            data = parse_json_strict((self.dir / name).read_text(encoding="utf-8"))
            if validator:
                validator(data)
        except (OSError, ValueError) as exc:  # ValidationError is a ValueError
            return ApiResult.failure("fixture_error", f"{name}: {exc}")
        return ApiResult.success(data)

    def health(self):
        return ApiResult.success({"status": "fixtures", "model_mode": "mock", "dataset_ready": False})

    def floor(self): return self._load("floor.json", validate_floor)
    def assets(self): return self._load("assets.json", validate_assets_response)

    def history(self, asset_id: str, limit: int = 100):
        res = self._load("history.json")
        if not res.ok:
            return res
        items = (res.data or {}).get(asset_id)
        if items is None:
            return ApiResult.failure("not_found", f"No fixture history for asset '{asset_id}'", 404)
        payload = {"items": items[-limit:]}
        try:
            validate_history_response(payload)
        except ValidationError as exc:
            return ApiResult.failure("fixture_error", str(exc))
        return ApiResult.success(payload)

    def alerts(self, limit: int = 50):
        res = self._load("alerts.json", validate_alerts_response)
        if res.ok:
            res = ApiResult.success({"items": res.data["items"][-limit:]})
        return res

    def _disabled(self):
        return ApiResult.failure("fixture_mode", "Replay controls are disabled in fixture mode")

    replay_start = replay_stop = replay_reset = lambda self: self._disabled()


def make_client(cfg) -> Any:
    return FixtureClient() if cfg.demo_fixtures else ApiClient(cfg.api_base_url)
