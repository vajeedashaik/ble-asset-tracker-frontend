"""Lab paper theme: palette, global CSS and small pure HTML builders shared by every mode.

Light, warm-paper background with ink text and three semantic accents: blue = BLE / anchors, orange = estimated
(predicted) positions, violet = gateway. Builders return HTML strings (no Streamlit calls) so they can be unit-tested,
and every piece of text that can come from the backend is escaped here. Strings are emitted on one line because
Streamlit's markdown renderer would treat indented HTML lines as code blocks.
"""
from __future__ import annotations

from html import escape
from typing import Iterable, List, Optional, Sequence, Tuple

import streamlit as st

PALETTE = {
    "bg": "#f4f3ee",
    "surface": "#ffffff",
    "surface_2": "#f9f8f4",
    "line": "#e6e3db",
    "line_2": "#d5d1c6",
    "ink": "#17181b",
    "ink_2": "#464a52",
    "muted": "#7d818a",
    "blue": "#257de0",
    "orange": "#ee6a2a",
    "violet": "#6a4ce2",
    "green": "#12804a",
    "amber": "#b97800",
    "red": "#cf2e3d",
}
# Categorical series in fixed order (validated for CVD separation on the light surface; see README).
SERIES = ["#257de0", "#00b894", "#6a4ce2", "#ee7fac", "#008a17", "#f2a600"]
MONO = "'IBM Plex Mono', 'Cascadia Mono', Consolas, monospace"
SANS = "'IBM Plex Sans', 'Segoe UI', system-ui, -apple-system, sans-serif"

TONES = ("ok", "warn", "err", "info", "violet", "neutral")
# Maps the existing badge colour names (formatting.*_COLORS) onto theme tones.
COLOR_TONES = {"green": "ok", "orange": "warn", "red": "err", "blue": "info", "violet": "violet", "gray": "neutral"}


def pill(text: str, tone: str = "neutral") -> str:
    tone = tone if tone in TONES else "neutral"
    return f'<span class="ui-pill ui-pill--{tone}">{escape(str(text))}</span>'


def tile(label: str, value: str, sub: Optional[str] = None, tone: Optional[str] = None,
         progress: Optional[float] = None) -> str:
    tone_cls = f" ui-tile__value--{tone}" if tone in TONES else ""
    if len(str(value)) > 6:  # words like COMPLETED would overflow the numeric display size
        tone_cls += " ui-tile__value--long"
    parts = [f'<div class="ui-tile"><div class="ui-tile__label">{escape(str(label))}</div>',
             f'<div class="ui-tile__value{tone_cls}">{escape(str(value))}</div>']
    if sub:
        parts.append(f'<div class="ui-tile__sub">{escape(str(sub))}</div>')
    if progress is not None:
        pct = round(max(0.0, min(1.0, float(progress))) * 100)
        parts.append(f'<div class="ui-tile__bar"><i style="width:{pct}%"></i></div>')
    parts.append("</div>")
    return "".join(parts)


def tile_row(tiles: Iterable[str]) -> str:
    return '<div class="ui-tiles">' + "".join(tiles) + "</div>"


def panel_head(title: str, meta: Optional[str] = None) -> str:
    meta_html = f'<span class="ui-head__meta">{escape(str(meta))}</span>' if meta else ""
    return f'<div class="ui-head"><span class="ui-head__title">{escape(str(title))}</span>{meta_html}</div>'


def brand_bar(subtitle: str) -> str:
    """Product header shown above the mode switch in every mode."""
    return ('<div class="ui-brand"><span class="ui-mark" aria-hidden="true"><i></i><i></i><i></i></span>'
            '<span class="ui-brand__t"><b>BLE Asset Tracker</b>'
            f'<span>{escape(subtitle)}</span></span></div>')


def command_bar(status: Optional[str], clock: str, fields: Sequence[Tuple[str, str]]) -> str:
    """Replay status strip. fields: (label, already-built pill HTML) pairs."""
    live = "ui-live--on" if status == "running" else ""
    status_txt = escape(status) if status else "—"
    cells = "".join(f'<div class="ui-field"><span>{escape(label)}</span>{value}</div>' for label, value in fields)
    return ('<div class="ui-bar">'
            '<div class="ui-bar__title"><b>Dataset replay</b><span>Recorded public BLE dataset · real-data model</span></div>'
            f'<div class="ui-live {live}"><i></i><span>{status_txt}</span></div>'
            f'<div class="ui-fields">{cells}</div>'
            f'<div class="ui-clock">{escape(clock)}</div>'
            '</div>')


P = PALETTE
GLOBAL_CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');
:root {{ --ui-mono: {MONO}; --ui-sans: {SANS}; }}
html, body, [class*="css"], .stMarkdown, .stCaption, button, input, label, p, textarea {{ font-family: var(--ui-sans); }}
[data-testid="stHeader"] {{ background: transparent; height: 2.2rem; }}
[data-testid="stAppViewContainer"] {{ background: {P['bg']}; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1480px; }}
h1, h2, h3 {{ font-family: var(--ui-sans); letter-spacing: -.01em; }}
[data-testid="stDecoration"] {{ display: none; }}

/* brand + mode switch */
.ui-brand {{ display: flex; align-items: center; gap: .7rem; min-height: 2.4rem; }}
.ui-mark {{ position: relative; width: 30px; height: 30px; border-radius: 9px; background: {P['ink']}; flex: none; }}
.ui-mark i {{ position: absolute; left: 50%; top: 50%; border: 1.6px solid #fff; border-radius: 50%; transform: translate(-50%, -50%); }}
.ui-mark i:nth-child(1) {{ width: 6px; height: 6px; background: {P['orange']}; border-color: {P['orange']}; }}
.ui-mark i:nth-child(2) {{ width: 14px; height: 14px; opacity: .75; }}
.ui-mark i:nth-child(3) {{ width: 22px; height: 22px; opacity: .35; }}
.ui-brand__t {{ display: flex; flex-direction: column; line-height: 1.15; }}
.ui-brand__t b {{ font-size: 1.02rem; color: {P['ink']}; letter-spacing: -.01em; }}
.ui-brand__t span {{ font-size: .76rem; color: {P['muted']}; }}
.st-key-mode_switch {{ display: flex; justify-content: flex-end; }}
.st-key-mode_switch [role="radiogroup"] {{ display: inline-flex; flex-wrap: nowrap; gap: 2px; padding: 3px; background: {P['surface']};
  border: 1px solid {P['line']}; border-radius: 12px; overflow-x: auto; max-width: 100%; }}
.st-key-mode_switch label[data-baseweb="radio"] {{ margin: 0; padding: .38rem .85rem; border-radius: 9px; cursor: pointer; white-space: nowrap; }}
.st-key-mode_switch label[data-baseweb="radio"] > div:first-child {{ display: none; }}
.st-key-mode_switch label[data-baseweb="radio"] p {{ font-size: .85rem; font-weight: 500; color: {P['ink_2']}; }}
.st-key-mode_switch label[data-baseweb="radio"]:hover {{ background: {P['surface_2']}; }}
.st-key-mode_switch label[data-baseweb="radio"]:has(input:checked) {{ background: {P['ink']}; }}
.st-key-mode_switch label[data-baseweb="radio"]:has(input:checked) p {{ color: #fff; font-weight: 600; }}
.st-key-mode_switch label[data-baseweb="radio"]:has(input:focus-visible) {{ outline: 2px solid {P['blue']}; outline-offset: 1px; }}

/* status strip (replay) */
.ui-bar {{ display: flex; align-items: center; gap: 1.1rem 1.4rem; flex-wrap: wrap; padding: .8rem 1rem; margin: .2rem 0 .9rem;
  background: {P['surface']}; border: 1px solid {P['line']}; border-radius: 14px; box-shadow: 0 1px 2px rgba(23,24,27,.04); }}
.ui-bar__title {{ display: flex; flex-direction: column; line-height: 1.2; }}
.ui-bar__title b {{ font-size: .98rem; color: {P['ink']}; }}
.ui-bar__title span {{ font-size: .74rem; color: {P['muted']}; }}
.ui-live {{ display: flex; align-items: center; gap: .45rem; color: {P['ink_2']}; font-family: var(--ui-mono); font-size: .78rem;
  padding: .3rem .7rem; border-radius: 999px; border: 1px solid {P['line']}; background: {P['surface_2']}; }}
.ui-live i {{ width: 8px; height: 8px; border-radius: 50%; background: {P['muted']}; display: inline-block; }}
.ui-live--on i {{ background: {P['green']}; animation: ui-pulse 1.6s infinite; }}
@keyframes ui-pulse {{ 0% {{ box-shadow: 0 0 0 0 rgba(18,128,74,.45); }} 70% {{ box-shadow: 0 0 0 7px rgba(18,128,74,0); }} 100% {{ box-shadow: 0 0 0 0 rgba(18,128,74,0); }} }}
.ui-fields {{ display: flex; gap: .9rem 1.2rem; flex-wrap: wrap; flex: 1; }}
.ui-field {{ display: flex; flex-direction: column; gap: .22rem; }}
.ui-field > span {{ color: {P['muted']}; font-size: .68rem; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; }}
.ui-clock {{ color: {P['ink_2']}; font-family: var(--ui-mono); font-size: .86rem; font-variant-numeric: tabular-nums; margin-left: auto; }}

/* pills */
.ui-pill {{ display: inline-block; font-family: var(--ui-mono); font-size: .72rem; font-weight: 600; padding: .12rem .55rem; border-radius: 999px; white-space: nowrap; }}
.ui-pill--ok {{ color: {P['green']}; background: rgba(18,128,74,.10); }}
.ui-pill--warn {{ color: {P['amber']}; background: rgba(201,133,0,.13); }}
.ui-pill--err {{ color: {P['red']}; background: rgba(207,46,61,.10); }}
.ui-pill--info {{ color: {P['blue']}; background: rgba(37,125,224,.10); }}
.ui-pill--violet {{ color: {P['violet']}; background: rgba(106,76,226,.10); }}
.ui-pill--neutral {{ color: {P['ink_2']}; background: rgba(23,24,27,.06); }}

/* telemetry tiles */
.ui-tiles {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .7rem; margin: .1rem 0 .5rem; }}
.ui-tile {{ position: relative; padding: .75rem .95rem .85rem; background: {P['surface']}; border: 1px solid {P['line']}; border-radius: 13px; overflow: hidden; }}
.ui-tile__label {{ color: {P['muted']}; font-size: .74rem; font-weight: 500; }}
.ui-tile__value {{ font-family: var(--ui-mono); color: {P['ink']}; font-size: 1.75rem; font-weight: 500; line-height: 1.2; margin-top: .25rem; font-variant-numeric: tabular-nums; }}
.ui-tile__value--long {{ font-size: 1.2rem; line-height: 1.75; overflow-wrap: anywhere; }}
.ui-tile__value--ok {{ color: {P['green']}; }}
.ui-tile__value--warn {{ color: {P['amber']}; }}
.ui-tile__value--err {{ color: {P['red']}; }}
.ui-tile__value--info {{ color: {P['blue']}; }}
.ui-tile__sub {{ color: {P['muted']}; font-size: .72rem; margin-top: .15rem; }}
.ui-tile__bar {{ position: absolute; left: 0; right: 0; bottom: 0; height: 3px; background: {P['line']}; }}
.ui-tile__bar i {{ display: block; height: 100%; background: {P['ink']}; }}

/* panel headers + framed containers (any container keyed "ui_*") */
.ui-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: .75rem; white-space: nowrap; min-width: 0; margin-bottom: .35rem; }}
.ui-head__title {{ color: {P['ink']}; font-size: .92rem; font-weight: 600; }}
.ui-head__meta {{ color: {P['muted']}; font-size: .72rem; overflow: hidden; text-overflow: ellipsis; min-width: 0; }}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [class*="st-key-ui_"]) {{
  border-radius: 14px; border: 1px solid {P['line']} !important; background: {P['surface']}; box-shadow: 0 1px 2px rgba(23,24,27,.04);
}}
.ui-readout {{ font-family: var(--ui-mono); display: grid; grid-template-columns: auto 1fr; gap: .3rem 1rem; font-size: .8rem; margin: .4rem 0 .6rem; }}
.ui-readout dt {{ color: {P['muted']}; font-family: var(--ui-sans); font-size: .74rem; align-self: center; }}
.ui-readout dd {{ color: {P['ink']}; margin: 0; font-variant-numeric: tabular-nums; }}
.ui-target {{ font-family: var(--ui-mono); font-size: 1.3rem; color: {P['orange']}; font-weight: 600; }}

/* live-mode placeholder */
.ui-future {{ background: {P['surface']}; border: 1px solid {P['line']}; border-radius: 16px; padding: 1.4rem 1.5rem; max-width: 760px; }}
.ui-future h3 {{ margin: .1rem 0 .4rem; font-size: 1.2rem; }}
.ui-future p, .ui-future li {{ color: {P['ink_2']}; font-size: .92rem; line-height: 1.55; }}

/* native widgets */
[data-testid="stAlert"], [data-testid="stAlertContainer"] {{ border-radius: 12px; }}
[data-testid="stAlertContainer"] p {{ font-size: .86rem; line-height: 1.5; }}
div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {{ background: rgba(201,133,0,.10); color: #6d4700; }}
div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {{ background: rgba(207,46,61,.08); }}
div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {{ background: rgba(37,125,224,.07); }}
[data-testid="stMetric"] {{ background: {P['surface']}; border: 1px solid {P['line']}; border-radius: 12px; padding: .7rem .9rem; }}
[data-testid="stMetricLabel"] p {{ font-size: .74rem !important; color: {P['muted']}; }}
[data-testid="stMetricValue"] {{ font-family: var(--ui-mono); font-variant-numeric: tabular-nums; }}
[data-testid="stTabs"] [role="tab"] p {{ font-size: .88rem; font-weight: 600; }}
[data-testid="stTabs"] [role="tablist"] {{ border-bottom: 1px solid {P['line']}; gap: 1.2rem; }}
[data-testid="stDataFrame"] {{ border: 1px solid {P['line']}; border-radius: 10px; }}
[data-testid="stCaptionContainer"] {{ color: {P['muted']}; }}
.stButton > button {{ border-radius: 10px; font-weight: 500; border: 1px solid {P['line_2']}; background: {P['surface']}; }}
.stButton > button:hover:not(:disabled) {{ border-color: {P['ink_2']}; color: {P['ink']}; }}
.stButton > button[kind="primary"], [data-testid="stBaseButton-primary"] {{ background: {P['ink']}; color: #fff; border-color: {P['ink']}; }}
.stButton > button[kind="primary"]:hover:not(:disabled) {{ background: #000; color: #fff; }}
.stButton > button:disabled {{ opacity: .4; }}
[data-baseweb="select"] > div, [data-testid="stTextInput"] input {{ border-radius: 10px; }}
iframe[title*="sim_lab"] {{ border: 0; }}

/* sidebar */
[data-testid="stSidebar"] {{ background: {P['surface']}; border-right: 1px solid {P['line']}; }}
[data-testid="stSidebar"] .ui-side {{ color: {P['muted']}; font-size: .72rem; font-weight: 600; letter-spacing: .07em; text-transform: uppercase;
  padding-bottom: .3rem; margin: 1.1rem 0 .4rem; border-bottom: 1px solid {P['line']}; }}
[data-testid="stSidebar"] .ui-side--first {{ margin-top: 0; }}

@media (max-width: 900px) {{
  .ui-tiles {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .ui-clock {{ margin-left: 0; }}
  .st-key-simulation_layout [data-testid="stHorizontalBlock"] {{ flex-direction: column; gap: 1rem; }}
  .st-key-simulation_layout [data-testid="stColumn"] {{ width: 100% !important; flex: 0 1 auto !important; min-width: 0; }}
  .st-key-mode_switch {{ justify-content: flex-start; }}
}}
@media (max-width: 640px) {{
  .block-container {{ padding: 2.6rem .6rem 2rem; }}
  .ui-tile__value {{ font-size: 1.35rem; }}
  .st-key-mode_switch label[data-baseweb="radio"] {{ padding: .45rem .6rem; }}
  .st-key-mode_switch label[data-baseweb="radio"] p {{ font-size: .8rem; }}
  [data-testid="stSidebar"] button, [data-testid="stTabs"] [role="tab"] {{ min-height: 44px; }}
  [data-testid="stTabs"] [role="tablist"] {{ overflow-x: auto; }}
}}
"""


def inject_css() -> None:
    st.markdown(f"<style>{GLOBAL_CSS}</style>", unsafe_allow_html=True)


def side_label(text: str, first: bool = False) -> str:
    cls = "ui-side ui-side--first" if first else "ui-side"
    return f'<div class="{cls}">{escape(text)}</div>'


def readout(rows: List[Tuple[str, str]]) -> str:
    body = "".join(f"<dt>{escape(k)}</dt><dd>{escape(str(v))}</dd>" for k, v in rows)
    return f'<dl class="ui-readout">{body}</dl>'


def live_ble_placeholder() -> str:
    return ('<div class="ui-future"><span class="ui-pill ui-pill--neutral">FUTURE EXTENSION · NOT OPERATIONAL</span>'
            '<h3>Live BLE mode</h3>'
            '<p>Reserved for physical Bluetooth integration with real smartphones, laptops, ESP32 anchors and IoT gateways. '
            'No device communication is implemented or verified in this build, so this mode shows no data.</p>'
            '<ul><li><b>Dataset Replay</b> replays the recorded public BLE dataset through the real-data model.</li>'
            '<li><b>Simulation Lab</b> runs virtual devices with synthetic RSSI and simulation-trained models.</li></ul></div>')
