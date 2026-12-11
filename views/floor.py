"""Floor / coordinate scatter. build_floor_figure() is pure (plotly only) so tests can inspect traces."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import plotly.graph_objects as go

from formatting import (DASH, fmt_confidence, fmt_num, fmt_ts, is_number, room_label,
                        sort_chronological, split_assets)

# HUD palette (see views/theme.py). Shapes and dash styles still carry meaning without colour.
C_ASSET, C_SELECTED, C_ANCHOR, C_OOB, C_PATH = "#a68bff", "#3cf0d2", "#5aa9ff", "#ff5a6e", "#3cf0d2"
C_ROOM_LINE, C_ROOM_FILL = "rgba(60,240,210,0.55)", "rgba(60,240,210,0.035)"
C_RESTRICTED_LINE, C_RESTRICTED_FILL = "#ffb547", "rgba(255,181,71,0.08)"


@dataclass
class FloorFigure:
    fig: go.Figure
    geometry_note: str
    geometry_kind: str  # "illustrative" | "verified" | "scatter" | "unverified"
    plotted: List[str] = field(default_factory=list)
    null_coord_ids: List[str] = field(default_factory=list)
    out_of_bounds_ids: List[str] = field(default_factory=list)
    other_floor_ids: List[str] = field(default_factory=list)
    path_points: int = 0
    path_other_floor: int = 0


def _hover(a: Dict[str, Any], floor: Dict[str, Any], oob: bool) -> str:
    lines = [f"<b>{a['asset_id']}</b>",
             f"Room: {room_label(floor, a.get('room_id'))}",
             f"X: {fmt_num(a.get('x'))} m, Y: {fmt_num(a.get('y'))} m",
             f"Observed (replay time): {fmt_ts(a.get('observed_at'))}",
             f"Confidence: {fmt_confidence(a)}",
             f"Confidence kind: {a.get('confidence_kind', DASH)}",
             f"Model mode: {a.get('model_mode', DASH)} · seq {a.get('sequence', DASH)}"]
    if oob:
        lines.append("<b>OUT OF BOUNDS of declared floor</b>")
    return "<br>".join(lines)


def _padded(vals: List[float], min_pad: float = 0.5):
    if not vals:
        return [0.0, 1.0]
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.05, min_pad)
    return [lo - pad, hi + pad]


def build_floor_figure(floor: Dict[str, Any], assets: List[Dict[str, Any]],
                       selected_id: Optional[str] = None,
                       path_items: Optional[List[Dict[str, Any]]] = None,
                       height: int = 520) -> FloorFigure:
    rooms = floor.get("rooms") or []
    anchors = floor.get("anchors") or []
    bounds = floor.get("bounds")
    source = floor.get("geometry_source")
    has_polygons = any(len(r.get("polygon") or []) >= 3 for r in rooms)

    if not has_polygons:
        kind, note = "scatter", "Coordinate scatter: no room polygons supplied, so no floor plan is drawn."
    elif source == "illustrative":
        kind, note = "illustrative", "ILLUSTRATIVE geometry: not a real floor plan."
    elif source == "dataset":
        kind, note = "verified", "Geometry source: dataset (verified)."
    else:
        kind, note = "unverified", f"Geometry source '{source}' is not verified as dataset geometry."

    fig = go.Figure()
    xs_all: List[float] = []
    ys_all: List[float] = []
    if bounds:
        xs_all += [bounds["xmin"], bounds["xmax"]]
        ys_all += [bounds["ymin"], bounds["ymax"]]

    # rooms (closed polygons)
    shown = {"normal": False, "restricted": False}
    label_x, label_y, label_t = [], [], []
    for r in rooms:
        poly = r.get("polygon") or []
        if len(poly) < 3:
            continue
        restricted = r.get("restricted") is True
        grp = "restricted" if restricted else "normal"
        px = [p[0] for p in poly] + [poly[0][0]]
        py = [p[1] for p in poly] + [poly[0][1]]
        fig.add_trace(go.Scatter(
            x=px, y=py, mode="lines", fill="toself", name="Restricted room" if restricted else "Room",
            legendgroup=grp, showlegend=not shown[grp],
            line=dict(color=C_RESTRICTED_LINE if restricted else C_ROOM_LINE, width=2,
                      dash="dash" if restricted else "solid"),
            fillcolor=C_RESTRICTED_FILL if restricted else C_ROOM_FILL,
            hoverinfo="text", hovertext=r.get("name") or r["room_id"]))
        shown[grp] = True
        label_x.append(sum(p[0] for p in poly) / len(poly))
        label_y.append(sum(p[1] for p in poly) / len(poly))
        label_t.append(r.get("name") or r["room_id"])
        xs_all += px
        ys_all += py
    if label_t:
        fig.add_trace(go.Scatter(x=label_x, y=label_y, mode="text", text=label_t, showlegend=False,
                                 hoverinfo="skip", textfont=dict(size=11, color="#4d627a")))

    # anchors
    if anchors:
        fig.add_trace(go.Scatter(
            x=[a["x"] for a in anchors], y=[a["y"] for a in anchors], mode="markers+text", name="Anchor",
            text=[a["anchor_id"] for a in anchors], textposition="top center",
            marker=dict(symbol="triangle-up", size=13, color=C_ANCHOR, line=dict(color="#05080d", width=1)),
            hoverinfo="text", hovertext=[f"Anchor {a['anchor_id']}<br>X: {a['x']} m, Y: {a['y']} m" for a in anchors]))
        xs_all += [a["x"] for a in anchors]
        ys_all += [a["y"] for a in anchors]

    # history path (only points on this floor; gaps at nulls and floor changes)
    path_points = path_other = 0
    if path_items:
        px, py = [], []
        target_floor = floor.get("floor_id")
        prev_floor = None
        for it in sort_chronological(path_items):
            item_floor = it.get("floor_id")
            on_floor = True if target_floor is None else (item_floor == target_floor)
            ok = on_floor and is_number(it.get("x")) and is_number(it.get("y"))
            if not on_floor:
                path_other += 1
            if ok:
                if target_floor is None and prev_floor is not None and item_floor != prev_floor and px and px[-1] is not None:
                    px.append(None); py.append(None)
                px.append(it["x"]); py.append(it["y"]); path_points += 1
                prev_floor = item_floor
            elif px and px[-1] is not None:
                px.append(None); py.append(None)
        if path_points:
            fig.add_trace(go.Scatter(x=px, y=py, mode="lines+markers", name="History path (oldest to newest)",
                                     line=dict(color=C_PATH, width=2), marker=dict(size=6, color=C_PATH),
                                     connectgaps=False, hoverinfo="x+y"))
            xs_all += [v for v in px if v is not None]
            ys_all += [v for v in py if v is not None]

    # assets
    split = split_assets(assets, floor)
    oob_ids = {a["asset_id"] for a in split.out_of_bounds}
    groups = {"normal": [], "oob": [], "selected": []}
    for a in split.plotted:
        if a["asset_id"] == selected_id:
            groups["selected"].append(a)
        elif a["asset_id"] in oob_ids:
            groups["oob"].append(a)
        else:
            groups["normal"].append(a)
    style = {
        "normal": ("Asset", dict(symbol="circle", size=14, color=C_ASSET, line=dict(color="#05080d", width=1))),
        "oob": ("Asset (out of bounds)", dict(symbol="x", size=15, color=C_OOB, line=dict(color=C_OOB, width=3))),
        "selected": ("Selected asset", dict(symbol="diamond", size=19, color=C_SELECTED, line=dict(color="#05080d", width=2))),
    }
    for key in ("normal", "oob", "selected"):
        items = groups[key]
        if not items:
            continue
        name, marker = style[key]
        fig.add_trace(go.Scatter(
            x=[a["x"] for a in items], y=[a["y"] for a in items], mode="markers+text", name=name,
            text=[a["asset_id"] for a in items], textposition="bottom center", marker=marker,
            hoverinfo="text", hovertext=[_hover(a, floor, a["asset_id"] in oob_ids) for a in items]))
    for a in split.plotted:  # include all plotted assets (frames coordinates-only mode and expands for out-of-bounds)
        xs_all.append(a["x"]); ys_all.append(a["y"])

    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=40, b=10), uirevision=f"floor-{floor.get('floor_id')}",
        title=dict(text=note, font=dict(size=13), x=0.0, xanchor="left"),
        xaxis=dict(title="X (m)", range=_padded(xs_all), constrain="domain", zeroline=False, showgrid=True),
        yaxis=dict(title="Y (m)", range=_padded(ys_all), scaleanchor="x", scaleratio=1, zeroline=False, showgrid=True),
        legend=dict(orientation="h", yanchor="bottom", y=-0.25, xanchor="left", x=0),
    )
    return FloorFigure(fig=fig, geometry_note=note, geometry_kind=kind,
                       plotted=[a["asset_id"] for a in split.plotted],
                       null_coord_ids=[a["asset_id"] for a in split.null_coords],
                       out_of_bounds_ids=sorted(oob_ids),
                       other_floor_ids=[a["asset_id"] for a in split.other_floor],
                       path_points=path_points, path_other_floor=path_other)


COORDINATES_ONLY_NOTE = ("Coordinates only: floor metadata is unavailable, so no rooms, anchors or bounds are drawn. "
                         "Coordinate frame not verified by this view.")


def build_coordinates_figure(assets: List[Dict[str, Any]], selected_id: Optional[str] = None,
                             height: int = 520) -> FloorFigure:
    """Plain X/Y scatter of reported coordinates when /floor is unavailable (e.g. trained mode without verified
    geometry). Nothing is invented: no rooms, anchors, bounds or floor filtering; out-of-bounds cannot be judged."""
    pseudo = {"floor_id": None, "bounds": None, "rooms": [], "anchors": [], "geometry_source": None}
    ff = build_floor_figure(pseudo, assets, selected_id, height=height)
    ff.fig.update_layout(title=dict(text=COORDINATES_ONLY_NOTE), uirevision="coordinates-only")
    ff.geometry_kind, ff.geometry_note = "coordinates_only", COORDINATES_ONLY_NOTE
    return ff


def _render_figure_notes(st, ff: FloorFigure) -> None:
    if ff.null_coord_ids:
        st.caption(f"{len(ff.null_coord_ids)} asset(s) have no coordinates and are not drawn: "
                   + ", ".join(ff.null_coord_ids))
    if ff.out_of_bounds_ids:
        st.warning("Out-of-bounds prediction(s), drawn at true position and not clipped: "
                   + ", ".join(ff.out_of_bounds_ids))
    if ff.other_floor_ids:
        st.caption(f"{len(ff.other_floor_ids)} asset(s) belong to another floor and are not overlaid: "
                   + ", ".join(ff.other_floor_ids))


def render_coordinates_only(st, assets: List[Dict[str, Any]], selected_id: Optional[str]) -> None:
    ff = build_coordinates_figure(assets, selected_id)
    st.info(ff.geometry_note)
    if ff.plotted:
        st.plotly_chart(ff.fig, use_container_width=True, key="floor_chart", config={"displaylogo": False})
    _render_figure_notes(st, ff)


def render_floor(st, floor: Dict[str, Any], assets: List[Dict[str, Any]], selected_id: Optional[str]) -> None:
    ff = build_floor_figure(floor, assets, selected_id)
    if ff.geometry_kind in ("illustrative", "unverified"):
        st.warning(ff.geometry_note + " Do not read positions as real-world locations.")
    elif ff.geometry_kind == "scatter":
        st.info(ff.geometry_note)
    st.plotly_chart(ff.fig, use_container_width=True, key="floor_chart",
                    config={"displaylogo": False})
    _render_figure_notes(st, ff)
