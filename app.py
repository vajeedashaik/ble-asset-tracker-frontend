"""BLE asset tracker dashboard. Run from this directory: python -m streamlit run app.py

Live tracking opens as a top-level FastAPI page. Simulation Lab and Dataset Replay stay here.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

from api_client import ApiResult, make_client  # noqa: E402
from config import ConfigError, load_config  # noqa: E402
from formatting import (CONFIDENCE_KIND_LABELS, DASH, HEALTH_STATUS_COLORS, MODEL_MODE_COLORS,  # noqa: E402
                        REPLAY_STATUS_COLORS, effective_model_modes, mean_confidence, replay_hint)
from views.alerts import render_alerts  # noqa: E402
from views.assets import render_assets  # noqa: E402
from views.history import render_history  # noqa: E402
from views.selected import render_selected  # noqa: E402

from simlab import render_sim_lab  # noqa: E402
from views.replay_panel import render_replay_panel  # noqa: E402
from views.theme import (COLOR_TONES, brand_bar, command_bar, inject_css, live_intro, pill,  # noqa: E402
                         side_label, tile, tile_row)

st.set_page_config(page_title="BLE Asset Tracker", page_icon="📡", layout="wide", initial_sidebar_state="auto")

MODES = {"live": "Live tracking", "sim": "Simulation Lab", "replay": "Dataset Replay"}
MODE_KEYS = {label: key for key, label in MODES.items()}
MODE_SUBTITLES = {
    "sim": "Interactive simulation · virtual devices, synthetic RSSI",
    "replay": "Dataset replay · recorded public BLE dataset",
    "live": "Live tracking · physical observations",
}

# Replay states in which the backend treats Start as a no-op (completed/error need an explicit reset).
START_BLOCKED = ("running", "completed", "error")


@dataclass
class Snap:
    data: Any
    stale: bool
    error: Optional[ApiResult]
    at: Optional[datetime]


def fetch(key: str, result: ApiResult) -> Snap:
    """Keep the last good snapshot; on failure return it flagged stale together with the error."""
    snaps = st.session_state.setdefault("snaps", {})
    if result.ok:
        snaps[key] = {"data": result.data, "at": datetime.now(timezone.utc)}
        return Snap(result.data, False, None, snaps[key]["at"])
    prev = snaps.get(key)
    return Snap(prev["data"] if prev else None, prev is not None, result, prev["at"] if prev else None)


def cached(key: str) -> Any:
    return (st.session_state.get("snaps", {}).get(key) or {}).get("data")


def asset_ids(assets_data: Any) -> List[str]:
    return [a["asset_id"] for a in (assets_data or {}).get("items", [])]


def effective_selection(ids: List[str]) -> Optional[str]:
    sel = st.session_state.get("sel")
    if sel in ids:
        return sel
    return ids[0] if ids else sel  # keep remembered selection while data is temporarily missing


def sidebar_signature(assets_data: Any) -> tuple:
    """What the sidebar depends on. When the auto-refresh fragment sees it change, the whole app reruns so the
    asset selector and the replay buttons never show stale state."""
    return tuple(asset_ids(assets_data)), (assets_data or {}).get("replay_status")


def _clear_replay_state() -> None:
    st.session_state.get("snaps", {}).clear()
    st.session_state.pop("sel", None)
    st.session_state.pop("inspect_frames", None)
    for k in [k for k in st.session_state if isinstance(k, str) and k.startswith("frame:")]:
        st.session_state.pop(k, None)


def run_action(name: str, client) -> None:
    fn = {"start": client.replay_start, "stop": client.replay_stop, "reset": client.replay_reset}[name]
    res = fn()
    if res.ok:
        st.session_state["flash"] = ("success", f"Replay {name}: status is now '{res.data['replay_status']}'.")
        if name == "reset":
            _clear_replay_state()
            st.session_state["confirm_reset"] = False
    else:
        st.session_state["flash"] = ("error", f"Replay {name} failed ({res.error_code}): {res.error_message}")


def sidebar(cfg, client) -> None:
    sb = st.sidebar
    sb.markdown(side_label("Control", first=True), unsafe_allow_html=True)
    assets_data = cached("assets")
    st.session_state["_sb_sig"] = sidebar_signature(assets_data)
    ids = asset_ids(assets_data)
    if ids:
        sel = effective_selection(ids)
        sb.selectbox("Asset", ids, index=ids.index(sel) if sel in ids else 0, key="_sel_widget",
                     on_change=lambda: st.session_state.__setitem__("sel", st.session_state["_sel_widget"]))
    else:
        sb.caption("Asset selector: no assets known yet.")

    status = (assets_data or {}).get("replay_status")
    off = cfg.demo_fixtures
    sb.markdown(side_label("Replay"), unsafe_allow_html=True)
    if off:
        sb.caption("Replay controls are disabled in fixture mode (no backend).")
    else:
        sb.markdown("Status&nbsp; " + (pill(status, COLOR_TONES[REPLAY_STATUS_COLORS.get(status, "gray")]) if status else DASH),
                    unsafe_allow_html=True)
    sb.button("Start / resume", disabled=off or status in START_BLOCKED, on_click=run_action,
              args=("start", client), use_container_width=True, type="primary")
    sb.button("Pause", disabled=off or status not in (None, "running"), on_click=run_action,
              args=("stop", client), use_container_width=True)
    sb.checkbox("Confirm reset (clears histories and alerts)", key="confirm_reset", disabled=off)
    sb.button("Reset", disabled=off or not st.session_state.get("confirm_reset", False),
              on_click=run_action, args=("reset", client), use_container_width=True)
    if not off and status in ("completed", "error"):
        sb.caption(replay_hint(status))
    flash = st.session_state.pop("flash", None)
    if flash:
        (sb.success if flash[0] == "success" else sb.error)(flash[1])

    sb.markdown(side_label("Refresh"), unsafe_allow_html=True)
    sb.toggle("Auto-refresh", value=True, key="auto_refresh")
    sb.slider("Refresh interval (s)", 1.0, 30.0, float(max(1.0, min(30.0, cfg.poll_seconds))), 0.5,
              key="interval")
    sb.button("Refresh now", use_container_width=True)
    sb.divider()
    sb.caption(f"Mode: {'fixtures (MOCK DATA)' if off else 'backend'}  \nAPI: {cfg.api_base_url if not off else 'not used'}")
    sb.caption("Software PoC: replays recorded BLE RSSI. No live hardware, no 6G connectivity, "
               "no measured accuracy claims.")


FAIL_FAST_SUFFIX = " (not retried within this refresh)"


def show_errors(snaps: dict) -> None:
    """One error box per distinct failure; identical failures (e.g. backend unreachable) are grouped."""
    groups: dict = {}
    for label, s in snaps.items():
        if s is None or s.error is None:
            continue
        stale_at = s.at if s.stale and s.at else None
        key = (s.error.error_code, (s.error.error_message or "").replace(FAIL_FAST_SUFFIX, ""),
               stale_at.strftime("%H:%M:%S") if stale_at else None)
        groups.setdefault(key, []).append(label)
    for (code, message, stale_at), labels in groups.items():
        msg = f"{', '.join(labels)}: {code}: {message}"
        if stale_at:
            st.error(f"{msg}. Showing the last successful snapshot from {stale_at} UTC (STALE).")
        else:
            st.error(f"{msg}. No earlier snapshot is available.")


def status_strip(client, health: Snap, modes: List[str], status: Optional[str], now: datetime) -> None:
    """Command bar: data source, backend health, model mode, dataset readiness, replay status, last refresh."""
    hd = health.data if isinstance(health.data, dict) else {}
    if health.error and not health.stale:
        backend = pill("unreachable / error", "err")
    elif health.error:
        backend = pill("error (stale data)", "err")
    else:
        hs = hd.get("status", DASH)
        backend = pill(hs, COLOR_TONES[HEALTH_STATUS_COLORS.get(hs, "gray")])
    model = " ".join(pill(m + (" (illustrative)" if m == "mock" else ""), COLOR_TONES[MODEL_MODE_COLORS.get(m, "gray")])
                     for m in modes) or DASH
    if client.is_fixture:
        dataset = pill("fixtures", "violet")
    elif "dataset_ready" in hd:
        dataset = pill("ready", "ok") if hd["dataset_ready"] else pill("not ready", "err")
    else:
        dataset = DASH
    source = pill("fixtures (MOCK DATA)", "violet") if client.is_fixture else pill("backend API", "info")
    fields = [("Source", source), ("Backend", backend), ("Model", model), ("Dataset", dataset)]
    st.markdown(command_bar(status, f"{now:%H:%M:%S} UTC", fields), unsafe_allow_html=True)


def dashboard(client, cfg) -> None:
    health = fetch("health", client.health())
    floor = fetch("floor", client.floor())
    assets = fetch("assets", client.assets())
    alerts = fetch("alerts", client.alerts(50))

    # Keep the sidebar (selector, button states) consistent with what the fragment just observed.
    sig = sidebar_signature(assets.data)
    if not client.is_fixture and st.session_state.get("_sb_sig") is not None and sig != st.session_state["_sb_sig"]:
        st.session_state["_sb_sig"] = sig
        st.rerun(scope="app")

    ids = asset_ids(assets.data)
    sel = effective_selection(ids)
    history = fetch(f"history:{sel}", client.history(sel, 100)) if sel else None
    now = datetime.now(timezone.utc)

    items = (assets.data or {}).get("items", [])
    status = (assets.data or {}).get("replay_status")
    alert_items = (alerts.data or {}).get("items", [])
    modes = effective_model_modes(health.data, items)
    item_modes = {a["model_mode"] for a in items}

    status_strip(client, health, modes, status, now)

    show_errors({"Health": health, "Floor": floor, "Assets": assets, "Alerts": alerts, "History": history})

    if "mock" in item_modes or (not items and modes == ["mock"]):
        st.warning("MOCK MODEL: positions come from a mock model and are illustrative only. "
                   "They are not ML inference and no accuracy is implied.")
    if "trained" in item_modes:
        st.info("Trained-model output shown from a replay of recorded RSSI. "
                "This dashboard makes no accuracy or latency claims.")

    # Telemetry tiles
    mc = mean_confidence(items)
    sel_item = next((a for a in items if a.get("asset_id") == sel), None)
    seq = sel_item.get("sequence") if sel_item else None
    tiles = [
        tile("Assets observed", f"{len(items):02d}" if assets.data is not None else DASH,
             sub="from /assets", tone="ok" if items else None),
        tile("Alerts · recent 50", f"{len(alert_items):02d}" if alerts.data is not None else DASH,
             sub="backend generated", tone="err" if alert_items else None),
        tile("Mean confidence" + (f" ({CONFIDENCE_KIND_LABELS[mc.kind]})" if mc.kind else ""),
             f"{mc.value:.2f}" if mc.value is not None else DASH, sub=mc.note),
        tile("Replay status", status or DASH,
             sub=f"{sel} · seq {seq}" if sel and seq is not None else None,
             tone=COLOR_TONES.get(REPLAY_STATUS_COLORS.get(status, "gray")) if status else None),
    ]
    st.markdown(tile_row(tiles), unsafe_allow_html=True)
    hint = replay_hint(status)
    if hint and not client.is_fixture:
        st.caption(hint)

    history_items = (history.data or {}).get("items") if history else None
    render_replay_panel(floor.data, items, sel, history_items)

    tab_assets, tab_history, tab_alerts = st.tabs(["Assets", "Signal history", f"Alerts ({len(alert_items)})"])
    with tab_assets:
        render_assets(st, floor.data, items, now)
        render_selected(st, floor.data, items, sel, now)
    with tab_history:
        render_history(st, floor.data, sel, history_items)
    with tab_alerts:
        st.caption("Newest first. Alerts are produced by the backend; none are generated in the browser.")
        render_alerts(st, alert_items)


def current_mode() -> str:
    if "mode_switch" not in st.session_state:
        requested = st.query_params.get("mode")
        st.session_state["mode_switch"] = MODES.get(requested, MODES["live"])
    return MODE_KEYS.get(st.session_state.get("mode_switch"), "live")


def header() -> str:
    mode = current_mode()
    left, right = st.columns([1, 1.3], vertical_alignment="center")
    left.markdown(brand_bar(MODE_SUBTITLES[mode]), unsafe_allow_html=True)
    with right:
        # A horizontal radio styled as a segmented control (see theme.py): one mode is always selected.
        st.radio("Mode", list(MODES.values()), key="mode_switch", horizontal=True, label_visibility="collapsed")
    mode = current_mode()
    if st.query_params.get("mode") != mode:
        st.query_params["mode"] = mode
    return mode


def replay_mode() -> None:
    try:
        cfg = load_config()
    except ConfigError as exc:
        st.error(f"Configuration error: {exc}")
        st.stop()
    if cfg.demo_fixtures:
        st.warning("MOCK DATA: fixtures mode. Nothing on this page comes from a backend or from real BLE hardware.")

    key = (cfg.demo_fixtures, cfg.api_base_url)
    if st.session_state.get("_client_key") != key:
        _clear_replay_state()
        st.session_state["_client"], st.session_state["_client_key"] = make_client(cfg), key
    client = st.session_state["_client"]

    # prime the cache so the sidebar selector and status-aware buttons have data on a full rerun
    fetch("assets", client.assets())
    sidebar(cfg, client)

    every = float(st.session_state.get("interval", cfg.poll_seconds)) if st.session_state.get("auto_refresh", True) else None
    st.fragment(run_every=every)(dashboard)(client, cfg)


def main() -> None:
    inject_css()
    mode = header()
    if mode == "sim":
        # Fully client-side and isolated from the replay state; nothing here calls the backend.
        render_sim_lab()
    elif mode == "replay":
        replay_mode()
    else:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).with_name(".env"))
        st.markdown(live_intro(), unsafe_allow_html=True)
        st.link_button("Open live tracking", os.getenv("LIVE_SITE_URL", "http://127.0.0.1:8000/live"), type="primary")


main()
