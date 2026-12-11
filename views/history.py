from __future__ import annotations

from typing import Any, Dict, List, Optional

import plotly.graph_objects as go

from formatting import is_number, sort_chronological
from views.floor import build_floor_figure
from views.replay_panel import style_chart

_COLORS = ["#257de0", "#00b894", "#6a4ce2", "#ee7fac", "#008a17", "#f2a600", "#464a52"]
# Secondary encoding so anchor identity never relies on colour alone (CVD-safe).
_SYMBOLS = ["circle", "square", "diamond", "triangle-up", "cross", "x", "star"]


def build_rssi_figure(items: List[Dict[str, Any]]) -> go.Figure:
    """One line per anchor vs replay sequence. Null RSSI stays a gap; floor changes also break the line."""
    ordered = sort_chronological(items)
    anchors = sorted({k for it in ordered for k in (it.get("rssi") or {})})
    fig = go.Figure()
    for i, anchor in enumerate(anchors):
        xs, ys, prev_floor = [], [], None
        for it in ordered:
            if prev_floor is not None and it.get("floor_id") != prev_floor:
                xs.append(None); ys.append(None)
            prev_floor = it.get("floor_id")
            v = (it.get("rssi") or {}).get(anchor)
            xs.append(it.get("sequence"))
            ys.append(v if is_number(v) else None)
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines+markers", name=anchor, connectgaps=False,
                                 line=dict(color=_COLORS[i % len(_COLORS)], width=2),
                                 marker=dict(size=8, symbol=_SYMBOLS[i % len(_SYMBOLS)])))
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=10), uirevision="rssi",
                      xaxis_title="Sequence (replay order)", yaxis_title="RSSI (dBm)",
                      legend=dict(orientation="h", yanchor="bottom", y=-0.35, xanchor="left", x=0))
    return fig


def render_history(st, floor: Optional[Dict[str, Any]], asset_id: Optional[str],
                   items: Optional[List[Dict[str, Any]]]) -> None:
    if not asset_id:
        st.info("Select an asset in the sidebar to see its history.")
        return
    if not items:
        st.info(f"No history for {asset_id} yet.")
        return
    st.caption(f"Last {len(items)} record(s) for {asset_id}, oldest to newest.")
    path_floor = floor or {"floor_id": None, "geometry_source": None}
    ff = build_floor_figure(path_floor, [], selected_id=asset_id, path_items=items, height=420)
    if ff.path_points:
        st.plotly_chart(style_chart(ff.fig), theme=None, use_container_width=True, key="history_path", config={"displaylogo": False})
        if floor:
            st.caption("The path joins successive predicted positions in replay order. It is not a measured "
                       "trajectory; mock-mode positions are illustrative only.")
        else:
            st.caption("Coordinates only: floor metadata is unavailable, so no rooms, anchors or bounds are drawn. "
                       "The path joins successive predicted positions in replay order.")
    else:
        st.info("No history records with coordinates on the displayed floor.")
    if ff.path_other_floor:
        st.caption(f"{ff.path_other_floor} record(s) on other floors are not drawn; lines never join different floors.")
    if any(it.get("rssi") for it in items):
        st.plotly_chart(style_chart(build_rssi_figure(items)), theme=None, use_container_width=True, key="rssi_chart",
                        config={"displaylogo": False})
    else:
        st.caption("No RSSI values in this history.")
