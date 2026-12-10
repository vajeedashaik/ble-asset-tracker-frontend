"""Pure helpers (no streamlit / plotly imports) so they can be unit-tested directly."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

DASH = "—"
CONFIDENCE_KIND_LABELS = {
    "uncalibrated_score": "uncalibrated score",
    "calibrated_probability": "calibrated probability",
}


def is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def parse_ts(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def fmt_num(v: Any, digits: int = 2) -> str:
    return f"{v:.{digits}f}" if is_number(v) else DASH


def fmt_ts(value: Any) -> str:
    dt = parse_ts(value)
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC") if dt else DASH


def fmt_age(value: Any, now: datetime) -> str:
    dt = parse_ts(value)
    if dt is None:
        return DASH
    secs = (now - dt).total_seconds()
    if secs < -2:
        return "timestamp in future"
    secs = max(0, int(secs))
    if secs < 60:
        return f"{secs} s ago"
    if secs < 3600:
        return f"{secs // 60} min ago"
    if secs < 86400:
        return f"{secs // 3600} h ago"
    return f"{secs // 86400} d ago"


def fmt_confidence(asset: Dict[str, Any]) -> str:
    """Dash when unavailable; otherwise the value labelled with its kind. Never implies uncertainty in metres."""
    kind = asset.get("confidence_kind")
    c = asset.get("confidence")
    if kind not in CONFIDENCE_KIND_LABELS or not is_number(c):
        return DASH
    return f"{c:.2f} ({CONFIDENCE_KIND_LABELS[kind]})"


@dataclass
class MeanConfidence:
    value: Optional[float]
    kind: Optional[str]
    count: int
    note: str


def mean_confidence(assets: Iterable[Dict[str, Any]]) -> MeanConfidence:
    """Mean only over scores that are comparable (same kind AND same model mode)."""
    groups: Dict[tuple, List[float]] = {}
    for a in assets:
        kind, c = a.get("confidence_kind"), a.get("confidence")
        if kind in CONFIDENCE_KIND_LABELS and is_number(c):
            groups.setdefault((kind, a.get("model_mode")), []).append(float(c))
    if not groups:
        return MeanConfidence(None, None, 0, "No confidence values available")
    if len(groups) > 1:
        return MeanConfidence(None, None, sum(len(v) for v in groups.values()),
                              "Mixed confidence kinds or model modes are not comparable")
    (kind, _mode), vals = next(iter(groups.items()))
    return MeanConfidence(sum(vals) / len(vals), kind, len(vals),
                          f"Mean of {len(vals)} {CONFIDENCE_KIND_LABELS[kind]}(s); not a coordinate uncertainty")


def _sort_key(a: Dict[str, Any]):
    dt = parse_ts(a.get("observed_at")) or datetime.min.replace(tzinfo=timezone.utc)
    seq = a.get("sequence") if isinstance(a.get("sequence"), int) else -1
    return (dt, seq)


def sort_assets_recent_first(assets: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(assets, key=_sort_key, reverse=True)


def sort_chronological(items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(items, key=_sort_key)


def room_label(floor: Optional[Dict[str, Any]], room_id: Any) -> str:
    if room_id is None:
        return DASH
    for r in (floor or {}).get("rooms") or []:
        if r.get("room_id") == room_id and r.get("name"):
            return str(r["name"])
    return str(room_id)  # unknown room: show raw id


@dataclass
class SplitAssets:
    plotted: List[Dict[str, Any]] = field(default_factory=list)       # drawable on this floor
    null_coords: List[Dict[str, Any]] = field(default_factory=list)   # x or y unavailable -> omitted
    other_floor: List[Dict[str, Any]] = field(default_factory=list)   # floor_id differs -> not overlaid
    out_of_bounds: List[Dict[str, Any]] = field(default_factory=list) # subset of plotted, flagged not clipped


def outside_bounds(x: float, y: float, bounds: Optional[Dict[str, Any]]) -> bool:
    if not bounds:
        return False
    return not (bounds["xmin"] <= x <= bounds["xmax"] and bounds["ymin"] <= y <= bounds["ymax"])


def split_assets(assets: Iterable[Dict[str, Any]], floor: Optional[Dict[str, Any]]) -> SplitAssets:
    out = SplitAssets()
    floor_id = (floor or {}).get("floor_id")
    bounds = (floor or {}).get("bounds")
    for a in assets:
        if floor_id is not None and a.get("floor_id") != floor_id:
            out.other_floor.append(a)
        elif not (is_number(a.get("x")) and is_number(a.get("y"))):
            out.null_coords.append(a)
        else:
            out.plotted.append(a)
            if outside_bounds(a["x"], a["y"], bounds):
                out.out_of_bounds.append(a)
    return out


# ----------------------------------------------------------------------------- status badges
# Streamlit markdown colour names. Status colours carry a text label too (never colour alone).
REPLAY_STATUS_COLORS = {"running": "green", "paused": "orange", "completed": "blue", "idle": "gray", "error": "red"}
HEALTH_STATUS_COLORS = {"ok": "green", "degraded": "orange", "fixtures": "violet"}
MODEL_MODE_COLORS = {"mock": "orange", "trained": "blue"}


def badge(text: str, color: str) -> str:
    """Streamlit markdown background badge, e.g. ':green-background[running]'."""
    safe = str(text).replace("[", "(").replace("]", ")")
    return f":{color}-background[{safe}]"


def effective_model_modes(health: Optional[Dict[str, Any]], items: Iterable[Dict[str, Any]]) -> List[str]:
    """Model modes from the asset items; falls back to the backend's /health model_mode when no items exist."""
    modes = sorted({a.get("model_mode") for a in items if a.get("model_mode")})
    if not modes and isinstance(health, dict) and health.get("model_mode"):
        modes = [health["model_mode"]]
    return modes


def replay_hint(status: Optional[str]) -> Optional[str]:
    """Plain-language explanation of a replay state (backend: completed/error need an explicit reset)."""
    return {
        "idle": "Replay is idle. Press Start to replay recorded RSSI records.",
        "paused": "Replay is paused; markers will not change until it is resumed.",
        "completed": "Replay completed (end of dataset). Reset to replay again; there is no automatic loop.",
        "error": "Replay stopped with an error. Reset to clear it and start again.",
    }.get(status or "")


def rssi_snapshot(asset: Optional[Dict[str, Any]]) -> Tuple[List[Tuple[str, float]], List[str]]:
    """Split one RSSI map into (anchor, dBm) readings sorted by anchor id, and anchors with no reading (null)."""
    readings, missing = [], []
    for anchor, val in sorted(((asset or {}).get("rssi") or {}).items()):
        if is_number(val):
            readings.append((anchor, float(val)))
        else:
            missing.append(anchor)
    return readings, missing


def asset_rows(assets: Iterable[Dict[str, Any]], floor: Optional[Dict[str, Any]], now: datetime) -> List[Dict[str, str]]:
    rows = []
    for a in sort_assets_recent_first(assets):
        rows.append({
            "ID": str(a.get("asset_id")),
            "Room": room_label(floor, a.get("room_id")),
            "X (m)": fmt_num(a.get("x")),
            "Y (m)": fmt_num(a.get("y")),
            "Last seen (replay freshness)": fmt_age(a.get("observed_at"), now),
            "Confidence": fmt_confidence(a),
            "Source": str(a.get("source", DASH)),
            "Model mode": str(a.get("model_mode", DASH)),
            "Seq": str(a.get("sequence", DASH)),
        })
    return rows
