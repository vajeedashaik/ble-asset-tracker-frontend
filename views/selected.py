"""Selected-asset detail card: latest values reported by the API plus the latest RSSI reading per anchor.
build_rssi_snapshot_figure() is pure (plotly only) so tests can inspect it."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

import plotly.graph_objects as go

from formatting import (DASH, MODEL_MODE_COLORS, badge, fmt_age, fmt_confidence, fmt_num, fmt_ts, room_label,
                        rssi_snapshot)

C_DOT = "#3cf0d2"


def build_rssi_snapshot_figure(asset: Dict[str, Any], height: int = 150) -> Optional[go.Figure]:
    """Dot plot of the latest RSSI per anchor (dBm). Anchors with a null reading are not drawn (never zero)."""
    readings, _missing = rssi_snapshot(asset)
    if not readings:
        return None
    anchors = [a for a, _ in readings]
    values = [v for _, v in readings]
    fig = go.Figure(go.Scatter(
        x=values, y=anchors, mode="markers+text", text=[f"{v:.0f}" for v in values], textposition="middle right",
        marker=dict(size=11, color=C_DOT, line=dict(color="#05080d", width=2)), name="RSSI",
        hovertemplate="Anchor %{y}<br>RSSI %{x:.1f} dBm<extra></extra>", cliponaxis=False))
    lo, hi = min(values), max(values)
    fig.update_layout(
        height=max(height, 40 + 26 * len(anchors)), margin=dict(l=10, r=30, t=10, b=10), showlegend=False,
        uirevision="rssi-snapshot",
        xaxis=dict(title="RSSI (dBm), stronger to the right", range=[lo - 8, hi + 8], showgrid=True,
                   gridcolor="rgba(120,170,220,0.08)", zeroline=False),
        yaxis=dict(title=None, autorange="reversed", showgrid=False),
    )
    return fig


def render_selected(st, floor: Optional[Dict[str, Any]], items: List[Dict[str, Any]], selected_id: Optional[str],
                    now: datetime) -> None:
    asset = next((a for a in items if a.get("asset_id") == selected_id), None)
    if not selected_id or asset is None:
        st.info("No asset selected yet. Assets appear here once the replay publishes a record.")
        return
    mode = asset.get("model_mode")
    st.markdown(f"**{selected_id}** &nbsp; " + badge(f"model: {mode}", MODEL_MODE_COLORS.get(mode, "gray")))
    st.metric("Room", room_label(floor, asset.get("room_id")))  # full width: room names can be long
    c1, c2, c3 = st.columns(3)
    c1.metric("X (m)", fmt_num(asset.get("x")))
    c2.metric("Y (m)", fmt_num(asset.get("y")))
    c3.metric("Sequence", asset.get("sequence", DASH))
    st.caption(
        f"Confidence: {fmt_confidence(asset)}  \n"
        f"Last seen (replay freshness): {fmt_age(asset.get('observed_at'), now)}  \n"
        f"Replay time: {fmt_ts(asset.get('observed_at'))}  \n"
        f"Original capture time: {fmt_ts(asset.get('source_timestamp'))}  \n"
        f"Source: {asset.get('source', DASH)}")
    readings, missing = rssi_snapshot(asset)
    st.markdown("**Latest RSSI per anchor**")
    fig = build_rssi_snapshot_figure(asset)
    if fig is not None:
        from views.simulation import style_chart
        st.plotly_chart(style_chart(fig), theme=None, use_container_width=True, key="rssi_snapshot",
                        config={"displaylogo": False})
    else:
        st.caption("No RSSI readings in the latest record.")
    if missing:
        st.caption("No reading (null, not zero) from: " + ", ".join(missing))
