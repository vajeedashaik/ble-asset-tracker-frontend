"""Floor + target panels of the Dataset Replay mode (lab paper theme)."""
from html import escape

import plotly.graph_objects as go
import streamlit as st

from formatting import fmt_num, fmt_ts, is_number, room_label, sort_chronological, split_assets
from views.floor import build_floor_figure
from views.theme import MONO, PALETTE as P, panel_head, readout

INK = "rgba(0,0,0,0)"
MUTED = P["muted"]
ACCENT = P["orange"]  # predicted positions are orange in every mode
RED = P["red"]
CHART_CONFIG = {"displaylogo": False, "scrollZoom": False}


def style_chart(fig):
    fig.update_layout(
        template="plotly_white", paper_bgcolor=INK, plot_bgcolor=INK,
        font=dict(color=P["ink_2"], size=11, family=MONO),
        hoverlabel=dict(bgcolor=P["ink"], bordercolor=P["ink"], font_color="#ffffff",
                        font_family=MONO),
    )
    fig.update_xaxes(gridcolor="rgba(23,24,27,.06)", zerolinecolor=P["line"], linecolor=P["line"],
                     tickfont=dict(color=P["muted"]), automargin=True)
    fig.update_yaxes(gridcolor="rgba(23,24,27,.06)", zerolinecolor=P["line"], linecolor=P["line"],
                     tickfont=dict(color=P["muted"]), automargin=True)
    return fig


def add_signal_links(fig, floor, observation):
    if not observation or not split_assets([observation], floor).plotted:
        return
    signals = observation.get("rssi") or {}
    links = [(anchor, signals.get(anchor["anchor_id"])) for anchor in (floor.get("anchors") or [])]
    for anchor, dbm in links:
        if not is_number(dbm):
            continue
        fig.add_trace(go.Scatter(
            x=[observation["x"], anchor["x"]], y=[observation["y"], anchor["y"]],
            mode="lines", showlegend=False,
            line=dict(color=P["blue"], width=1, dash="dot"), opacity=.55,
            hoverinfo="text", text=f"{escape(anchor['anchor_id'])} · {dbm:g} dBm",
        ))
    # Links sit below markers so the target remains easy to hover.
    fig.data = tuple(sorted(fig.data, key=lambda trace: trace.showlegend is not False or trace.mode != "lines"))


def add_selection_halo(fig):
    """Soft glow rings behind the selected asset (decorative, no hover, not in legend)."""
    sel = next((t for t in fig.data if t.name == "Selected asset"), None)
    if sel is None:
        return
    for size, alpha in ((46, .06), (32, .12)):
        fig.add_trace(go.Scatter(x=sel.x, y=sel.y, mode="markers", showlegend=False, hoverinfo="skip",
                                 name="_halo", marker=dict(size=size, color=f"rgba(238,106,42,{alpha})",
                                                           line=dict(width=0))))
    # Plotly only allows reordering existing traces: move the halos just below the selected marker.
    traces = list(fig.data)
    halos = [t for t in traces if t.name == "_halo"]
    rest = [t for t in traces if t.name != "_halo"]
    idx = rest.index(sel)
    fig.data = tuple(rest[:idx] + halos + rest[idx:])


def perspective_view(plan, revision):
    """Project the same floor and observations onto a flat, rotatable 3D scene."""
    fig = go.Figure()
    for trace in plan.data:
        xs = trace.x or ()
        ys = trace.y or ()
        marker = trace.marker.to_plotly_json()
        if marker.get("symbol") in ("triangle-up", "square-open"):
            marker["symbol"] = "square"
        if marker:
            marker["size"] = min(marker.get("size", 6), 10)
        fig.add_trace(go.Scatter3d(
            x=xs, y=ys, z=[0 if x is not None else None for x in xs],
            mode=trace.mode, name=trace.name, text=trace.text, textposition=trace.textposition,
            textfont=trace.textfont.to_plotly_json(), line=trace.line.to_plotly_json(), marker=marker,
            hoverinfo=trace.hoverinfo, hovertext=trace.hovertext,
            showlegend=trace.showlegend, legendgroup=trace.legendgroup, opacity=trace.opacity,
        ))
    xr = plan.layout.xaxis.range or [0.0, 1.0]
    yr = plan.layout.yaxis.range or [0.0, 1.0]
    dx = (xr[1] - xr[0]) or 1.0
    dy = (yr[1] - yr[0]) or 1.0
    y_ratio = max(0.2, min(5.0, dy / dx))
    axis = dict(showbackground=True, backgroundcolor=P["surface_2"], gridcolor=P["line_2"], zeroline=False)
    fig.update_layout(
        height=470, margin=dict(l=0, r=0, t=0, b=54), uirevision=revision,
        legend=dict(orientation="h", y=-.10, yanchor="top", font_size=10),
        scene=dict(
            xaxis=dict(axis, title="X (m)"), yaxis=dict(axis, title="Y (m)"),
            zaxis=dict(visible=False, range=[-.1, .1]),
            aspectmode="manual", aspectratio=dict(x=1, y=y_ratio, z=.08),
            camera=dict(eye=dict(x=1.35, y=-1.55, z=1.65)),
        ),
    )
    return style_chart(fig)


def _strength_color(dbm):
    if dbm >= -65:
        return P["green"]
    if dbm >= -80:
        return P["blue"]
    return P["amber"]


def render_signal_levels(observation):
    signals = (observation or {}).get("rssi") or {}
    all_readings = sorted(((name, dbm) for name, dbm in signals.items() if is_number(dbm)),
                          key=lambda reading: (-reading[1], reading[0]))
    missing = sorted(name for name, dbm in signals.items() if not is_number(dbm))
    readings = all_readings[:8]
    if not readings:
        st.caption("No RSSI readings for this observation.")
        if missing:
            st.caption("No reading (null, not zero): " + ", ".join(missing))
        return
    labels, values = zip(*readings)
    baseline = min(-100, min(values) - 5)
    fig = go.Figure(go.Bar(
        x=[value - baseline for value in values], base=baseline,
        y=labels, orientation="h", marker=dict(color=[_strength_color(v) for v in values], line=dict(width=0)),
        marker_pattern=dict(shape="|", fgcolor=P["surface"], size=7, solidity=.18),
        text=[f"{value:g} dBm" for value in values], textposition="outside", cliponaxis=False,
        textfont=dict(color=P["ink"], family=MONO, size=11), width=.55,
        customdata=values, hovertemplate="%{y} · %{customdata:g} dBm<extra></extra>",
    ))
    fig.update_layout(
        height=max(130, 34 * len(readings) + 40), margin=dict(l=8, r=56, t=6, b=6),
        xaxis=dict(range=[baseline, max(-25, max(values) + 10)], showticklabels=False, nticks=4),
        yaxis=dict(autorange="reversed", showgrid=False),
        bargap=.35,
    )
    st.plotly_chart(style_chart(fig), theme=None, use_container_width=True, config=CHART_CONFIG)
    if len(all_readings) > len(readings):
        st.caption(f"Showing {len(readings)} strongest of {len(all_readings)} reported readings.")
    if missing:
        st.caption("No reading (null, not zero): " + ", ".join(missing))


def _recolor_floor(fig):
    for trace in fig.data:
        if trace.fill == "toself":
            restricted = trace.legendgroup == "restricted"
            trace.line.color = RED if restricted else "rgba(23,24,27,.45)"
            trace.line.width = 1.4
            trace.fillcolor = "rgba(207,46,61,.06)" if restricted else "rgba(255,255,255,.9)"
        elif trace.mode == "text":
            trace.textfont.color = P["ink_2"]
            trace.textfont.family = MONO
            trace.textfont.size = 11
        elif trace.name == "Selected asset":
            trace.marker.color = ACCENT
            trace.marker.size = 15
            trace.marker.line.color = "#ffffff"
            trace.marker.line.width = 2
            trace.textfont.color = ACCENT
            trace.textfont.family = MONO
        elif trace.name == "Asset (out of bounds)":
            trace.marker.color = P["red"]
            trace.marker.line.color = P["red"]
        elif trace.name == "Anchor":
            trace.marker.symbol = "square-open"
            trace.marker.size = 12
            trace.marker.color = P["blue"]
            trace.marker.line.width = 2
            trace.textfont.color = P["blue"]
            trace.textfont.family = MONO
        elif trace.name == "Asset":
            trace.marker.color = P["ink_2"]
            trace.marker.line.color = "#ffffff"
        elif trace.name and trace.name.startswith("History path"):
            trace.line.color = "rgba(238,106,42,.6)"
            trace.line.width = 1.5
            trace.marker.color = ACCENT
            trace.marker.size = 4
            trace.name = "Position trail"


def render_replay_panel(floor, assets, selected_id, history):
    ordered = sort_chronological(history or [])
    selected = next((asset for asset in assets if asset["asset_id"] == selected_id), None)
    floor_data = floor or {"geometry_source": None}
    left, right = st.container(key="simulation_layout").columns([2.5, 1.15], gap="medium")

    with right, st.container(border=True, key="ui_target"):
        st.markdown(panel_head("Target", meta="replay inspector"), unsafe_allow_html=True)
        inspect = st.toggle("Inspect recorded frames", disabled=not ordered, key="inspect_frames")
        observation = selected
        trail = ordered
        displayed_assets = assets
        if inspect and ordered:
            frame_key = f"frame:{selected_id}"
            if len(ordered) > 1:
                cur = st.session_state.get(frame_key)
                if cur is not None and (not isinstance(cur, int) or isinstance(cur, bool) or not 1 <= cur <= len(ordered)):
                    st.session_state[frame_key] = len(ordered)
                index = st.slider("Frame", 1, len(ordered), len(ordered), key=frame_key)
            else:
                index = 1
            trail = ordered[:index]
            observation = trail[-1]
            # The history endpoint has a single asset. Current positions would mix replay times.
            displayed_assets = [observation]
            st.caption(f"Frame {index} / {len(ordered)} · Selected asset only")
        has_anchors = bool((floor or {}).get("anchors"))
        c1, c2 = st.columns(2)
        show_trail = c1.checkbox("Trail", value=True, key="simulation_trail")
        show_links = c2.checkbox("Links", value=True, disabled=not has_anchors, key="simulation_links")
        if observation:
            st.markdown(f'<div class="ui-target">{escape(observation["asset_id"])}</div>', unsafe_allow_html=True)
            st.markdown(readout([
                ("Room", room_label(floor, observation.get("room_id"))),
                ("X / Y", f"{fmt_num(observation.get('x'))} m / {fmt_num(observation.get('y'))} m"),
                ("Seq", observation.get("sequence", "—")),
                ("Time", fmt_ts(observation.get("observed_at"))),
            ]), unsafe_allow_html=True)
        else:
            st.caption("Select a tracked asset to inspect its observation.")
        st.markdown(panel_head("Anchor signal", meta="dBm"), unsafe_allow_html=True)
        render_signal_levels(observation)

    with left, st.container(border=True, key="ui_floor"):
        head_l, head_r = st.columns([3, 2], vertical_alignment="center")
        floor_name = (floor or {}).get("floor_id") or "coordinates"
        head_l.markdown(panel_head(f"Floor · {floor_name}", meta="metres"), unsafe_allow_html=True)
        view = head_r.radio("Map view", ["Floor plan", "Perspective"], horizontal=True,
                            label_visibility="collapsed", key="simulation_view")
        ff = build_floor_figure(floor_data, displayed_assets, selected_id,
                                path_items=trail if show_trail else None, height=470)
        if floor:
            if ff.geometry_kind in ("illustrative", "unverified"):
                st.warning(f"{floor['floor_id']} · {ff.geometry_note}")
            else:
                st.caption(f"{floor['floor_id']} · {ff.geometry_note}")
        else:
            st.caption("Coordinates only · Floor metadata is unavailable, so no rooms, anchors or bounds are drawn.")
        if show_links and has_anchors:
            add_signal_links(ff.fig, floor_data, observation)
        _recolor_floor(ff.fig)
        add_selection_halo(ff.fig)
        fig = style_chart(ff.fig)
        revision = f"simulation:{floor_data.get('floor_id')}:{selected_id}:{bool(inspect and ordered)}:{view}"
        fig.update_layout(title=None, margin=dict(l=10, r=10, t=10, b=60),
                          legend=dict(y=-.14, yanchor="top", font_size=10, bgcolor=INK),
                          uirevision=revision)
        if ff.plotted or floor:
            if view == "Perspective":
                fig = perspective_view(fig, revision)
                st.caption("Drag to orbit the floor. Observations share the same elevation.")
            st.plotly_chart(fig, theme=None, use_container_width=True, key="floor_chart", config=CHART_CONFIG)
        else:
            st.info("No positions to display yet.")
        if ff.null_coord_ids:
            st.caption("Missing coordinates · " + ", ".join(ff.null_coord_ids))
        if ff.other_floor_ids:
            st.caption("On another floor · " + ", ".join(ff.other_floor_ids))
        if ff.out_of_bounds_ids:
            st.warning("Outside floor bounds · " + ", ".join(ff.out_of_bounds_ids))
