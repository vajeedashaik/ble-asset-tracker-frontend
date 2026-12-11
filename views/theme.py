"""Mission-control HUD theme: palette, global CSS and small pure HTML builders.

Builders return HTML strings (no Streamlit calls) so they can be unit-tested. Every piece of text that can come
from the backend is escaped here. Strings are emitted on one line because Streamlit's markdown renderer would
treat indented HTML lines as code blocks.
"""
from __future__ import annotations

from html import escape
from typing import Iterable, List, Optional, Sequence, Tuple

import streamlit as st

PALETTE = {
    "bg": "#05080d",
    "panel": "#0a111b",
    "panel_hi": "#0e1826",
    "line": "#1a2a3c",
    "line_hi": "#26405a",
    "text": "#dde8f5",
    "muted": "#7f93ab",
    "dim": "#4d627a",
    "cyan": "#3cf0d2",
    "cyan_dim": "#1f8c7d",
    "amber": "#ffb547",
    "red": "#ff5a6e",
    "blue": "#5aa9ff",
    "violet": "#a68bff",
}
MONO = "'JetBrains Mono', 'Cascadia Mono', Consolas, 'Courier New', monospace"
SANS = "Inter, 'Segoe UI', system-ui, -apple-system, sans-serif"

TONES = ("ok", "warn", "err", "info", "violet", "neutral")
# Maps the existing Streamlit badge colour names (formatting.*_COLORS) onto HUD tones.
COLOR_TONES = {"green": "ok", "orange": "warn", "red": "err", "blue": "info", "violet": "violet", "gray": "neutral"}


def pill(text: str, tone: str = "neutral") -> str:
    tone = tone if tone in TONES else "neutral"
    return f'<span class="hud-pill hud-pill--{tone}">{escape(str(text))}</span>'


def tile(label: str, value: str, sub: Optional[str] = None, tone: Optional[str] = None,
         progress: Optional[float] = None) -> str:
    tone_cls = f" hud-tile__value--{tone}" if tone in TONES else ""
    if len(str(value)) > 6:  # words like COMPLETED would overflow the numeric display size
        tone_cls += " hud-tile__value--long"
    parts = [f'<div class="hud-tile"><div class="hud-tile__label">{escape(str(label))}</div>',
             f'<div class="hud-tile__value{tone_cls}">{escape(str(value))}</div>']
    if sub:
        parts.append(f'<div class="hud-tile__sub">{escape(str(sub))}</div>')
    if progress is not None:
        pct = round(max(0.0, min(1.0, float(progress))) * 100)
        parts.append(f'<div class="hud-tile__bar"><i style="width:{pct}%"></i></div>')
    parts.append("</div>")
    return "".join(parts)


def tile_row(tiles: Iterable[str]) -> str:
    return '<div class="hud-tiles">' + "".join(tiles) + "</div>"


def panel_head(title: str, meta: Optional[str] = None) -> str:
    meta_html = f'<span class="hud-head__meta">{escape(str(meta))}</span>' if meta else ""
    return f'<div class="hud-head"><span class="hud-head__title">// {escape(str(title))}</span>{meta_html}</div>'


def command_bar(status: Optional[str], clock: str, fields: Sequence[Tuple[str, str]]) -> str:
    """fields: (label, already-built pill HTML) pairs."""
    live = "hud-live--on" if status == "running" else ""
    status_txt = escape(status) if status else "—"
    cells = "".join(f'<div class="hud-field"><span>{escape(label)}</span>{value}</div>' for label, value in fields)
    return ('<div class="hud-bar">'
            '<div class="hud-brand"><span class="hud-logo">BLE<b>//</b>TRACK</span>'
            '<span class="hud-tag">RSSI replay console</span></div>'
            f'<div class="hud-live {live}"><i></i><span>{status_txt}</span></div>'
            f'<div class="hud-fields">{cells}</div>'
            f'<div class="hud-clock">{escape(clock)}</div>'
            '</div>')


def _corners(color: str, size: int = 12) -> str:
    g = f"linear-gradient({color},{color})"
    return ", ".join([
        f"{g} top left / {size}px 1px no-repeat", f"{g} top left / 1px {size}px no-repeat",
        f"{g} top right / {size}px 1px no-repeat", f"{g} top right / 1px {size}px no-repeat",
        f"{g} bottom left / {size}px 1px no-repeat", f"{g} bottom left / 1px {size}px no-repeat",
        f"{g} bottom right / {size}px 1px no-repeat", f"{g} bottom right / 1px {size}px no-repeat",
    ])


P = PALETTE
GLOBAL_CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500;700&display=swap');
:root {{ --hud-mono: {MONO}; --hud-sans: {SANS}; }}
html, body, [class*="css"], .stMarkdown, .stCaption, button, input, label, p {{ font-family: var(--hud-sans); }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stAppViewContainer"] {{
  background-color: {P['bg']};
  background-image:
    radial-gradient(ellipse 70% 45% at 50% -10%, rgba(60,240,210,.07), transparent 70%),
    linear-gradient(rgba(120,170,220,.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(120,170,220,.035) 1px, transparent 1px);
  background-size: auto, 32px 32px, 32px 32px;
}}
.block-container {{ padding-top: 2.6rem; max-width: 1600px; }}
h1, h2, h3 {{ font-family: var(--hud-mono); letter-spacing: .02em; }}

/* command bar */
.hud-bar {{
  display: flex; align-items: center; gap: 1.4rem; flex-wrap: wrap;
  padding: .85rem 1.1rem; margin-bottom: .9rem;
  background: linear-gradient(180deg, {P['panel_hi']}, {P['panel']});
  border: 1px solid {P['line']}; border-top: 1px solid {P['cyan_dim']};
  font-family: var(--hud-mono);
}}
.hud-brand {{ display: flex; flex-direction: column; line-height: 1.1; }}
.hud-logo {{ color: {P['text']}; font-weight: 700; font-size: 1.25rem; letter-spacing: .12em; }}
.hud-logo b {{ color: {P['cyan']}; font-weight: 700; }}
.hud-tag {{ color: {P['dim']}; font-size: .62rem; letter-spacing: .22em; text-transform: uppercase; margin-top: .2rem; }}
.hud-live {{ display: flex; align-items: center; gap: .5rem; color: {P['muted']};
  font-size: .78rem; letter-spacing: .18em; text-transform: uppercase;
  padding: .3rem .65rem; border: 1px solid {P['line_hi']}; }}
.hud-live i {{ width: 8px; height: 8px; border-radius: 50%; background: {P['dim']}; display: inline-block; }}
.hud-live--on {{ color: {P['cyan']}; border-color: {P['cyan_dim']}; }}
.hud-live--on i {{ background: {P['cyan']}; box-shadow: 0 0 0 0 rgba(60,240,210,.7); animation: hud-pulse 1.6s infinite; }}
@keyframes hud-pulse {{ 0% {{ box-shadow: 0 0 0 0 rgba(60,240,210,.65); }} 70% {{ box-shadow: 0 0 0 9px rgba(60,240,210,0); }} 100% {{ box-shadow: 0 0 0 0 rgba(60,240,210,0); }} }}
.hud-fields {{ display: flex; gap: 1.1rem; flex-wrap: wrap; flex: 1; }}
.hud-field {{ display: flex; flex-direction: column; gap: .25rem; }}
.hud-field > span {{ color: {P['dim']}; font-size: .6rem; letter-spacing: .2em; text-transform: uppercase; }}
.hud-clock {{ color: {P['text']}; font-size: .95rem; font-variant-numeric: tabular-nums; letter-spacing: .08em; margin-left: auto; }}

/* pills */
.hud-pill {{ display: inline-block; font-family: var(--hud-mono); font-size: .74rem; font-weight: 500; letter-spacing: .04em;
  padding: .12rem .5rem; border: 1px solid; white-space: nowrap; }}
.hud-pill--ok {{ color: {P['cyan']}; border-color: rgba(60,240,210,.6); background: rgba(60,240,210,.12); }}
.hud-pill--warn {{ color: {P['amber']}; border-color: rgba(255,181,71,.65); background: rgba(255,181,71,.12); }}
.hud-pill--err {{ color: {P['red']}; border-color: rgba(255,90,110,.55); background: rgba(255,90,110,.08); }}
.hud-pill--info {{ color: {P['blue']}; border-color: rgba(90,169,255,.6); background: rgba(90,169,255,.12); }}
.hud-pill--violet {{ color: {P['violet']}; border-color: rgba(166,139,255,.45); background: rgba(166,139,255,.08); }}
.hud-pill--neutral {{ color: {P['muted']}; border-color: {P['line_hi']}; }}

/* telemetry tiles */
.hud-tiles {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .75rem; margin: .2rem 0 .4rem; }}
.hud-tile {{ position: relative; padding: .8rem 1rem .9rem; background: {P['panel']};
  border: 1px solid {P['line']}; background-image: {_corners(P['cyan_dim'], 9)}; }}
.hud-tile__label {{ font-family: var(--hud-mono); color: {P['muted']}; font-size: .64rem; letter-spacing: .2em; text-transform: uppercase; }}
.hud-tile__value {{ font-family: var(--hud-mono); color: {P['text']}; font-size: 2rem; font-weight: 500;
  line-height: 1.15; margin-top: .35rem; font-variant-numeric: tabular-nums; text-transform: uppercase; }}
.hud-tile__value--long {{ font-size: 1.35rem; line-height: 1.75; overflow-wrap: anywhere; }}
.hud-tile__value--ok {{ color: {P['cyan']}; text-shadow: 0 0 18px rgba(60,240,210,.35); }}
.hud-tile__value--warn {{ color: {P['amber']}; }}
.hud-tile__value--err {{ color: {P['red']}; }}
.hud-tile__value--info {{ color: {P['blue']}; }}
.hud-tile__sub {{ color: {P['dim']}; font-size: .7rem; margin-top: .25rem; font-family: var(--hud-mono); }}
.hud-tile__bar {{ position: absolute; left: 0; right: 0; bottom: 0; height: 2px; background: {P['line']}; }}
.hud-tile__bar i {{ display: block; height: 100%; background: {P['cyan']}; box-shadow: 0 0 8px {P['cyan']}; }}

/* panel headers + framed containers (any container keyed "hud_*") */
.hud-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: .75rem; white-space: nowrap; min-width: 0;
  font-family: var(--hud-mono); border-bottom: 1px solid {P['line']}; padding-bottom: .45rem; margin-bottom: .35rem; }}
.hud-head__title {{ color: {P['cyan']}; font-size: .76rem; letter-spacing: .16em; text-transform: uppercase; }}
.hud-head__meta {{ color: {P['dim']}; font-size: .64rem; letter-spacing: .12em; text-transform: uppercase; overflow: hidden; text-overflow: ellipsis; min-width: 0; }}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [class*="st-key-hud_"]) {{
  border-radius: 0; border: 1px solid {P['line']} !important; background-color: {P['panel']};
  background-image: {_corners(P['cyan'], 14)};
}}

/* readout lines in target panel */
.hud-readout {{ font-family: var(--hud-mono); display: grid; grid-template-columns: auto 1fr; gap: .3rem 1rem;
  font-size: .8rem; margin: .4rem 0 .6rem; }}
.hud-readout dt {{ color: {P['dim']}; letter-spacing: .16em; text-transform: uppercase; font-size: .66rem; align-self: center; }}
.hud-readout dd {{ color: {P['text']}; margin: 0; font-variant-numeric: tabular-nums; }}
.hud-target {{ font-family: var(--hud-mono); font-size: 1.45rem; color: {P['cyan']}; letter-spacing: .06em;
  text-shadow: 0 0 16px rgba(60,240,210,.3); }}

/* native widgets */
[data-testid="stAlert"], [data-testid="stAlertContainer"] {{ border-radius: 0; }}
[data-testid="stAlertContainer"] p {{ font-family: var(--hud-mono); font-size: .8rem; letter-spacing: .02em; line-height: 1.55; }}
div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {{
  background: repeating-linear-gradient(135deg, rgba(255,181,71,.10) 0 12px, rgba(255,181,71,.04) 12px 24px);
  border-left: 3px solid {P['amber']}; color: {P['amber']};
}}
div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {{
  background: rgba(255,90,110,.08); border-left: 3px solid {P['red']};
}}
div[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {{
  background: rgba(90,169,255,.06); border-left: 3px solid {P['blue']};
}}
[data-testid="stMetric"] {{ background: {P['panel']}; border: 1px solid {P['line']}; border-radius: 0; padding: .7rem .9rem; }}
[data-testid="stMetricLabel"] p {{ font-family: var(--hud-mono); font-size: .64rem !important; letter-spacing: .2em; text-transform: uppercase; color: {P['muted']}; }}
[data-testid="stMetricValue"] {{ font-family: var(--hud-mono); font-variant-numeric: tabular-nums; }}
[data-testid="stTabs"] [role="tab"] p {{ font-family: var(--hud-mono); font-size: .74rem; letter-spacing: .18em; text-transform: uppercase; }}
[data-testid="stTabs"] [role="tablist"] {{ border-bottom: 1px solid {P['line']}; gap: 1.4rem; }}
[data-testid="stDataFrame"] {{ border: 1px solid {P['line']}; }}
[data-testid="stCaptionContainer"] {{ color: {P['dim']}; }}
[data-testid="stPlotlyChart"] {{ background: transparent; }}
.stButton > button {{ border-radius: 0; font-family: var(--hud-mono); letter-spacing: .18em; text-transform: uppercase;
  font-size: .74rem; border: 1px solid {P['line_hi']}; background: transparent; transition: all .15s ease; }}
.stButton > button:hover:not(:disabled) {{ border-color: {P['cyan']}; color: {P['cyan']}; box-shadow: 0 0 14px rgba(60,240,210,.18); }}
.stButton > button[kind="primary"], [data-testid="stBaseButton-primary"] {{ background: {P['cyan']}; color: {P['bg']}; border-color: {P['cyan']}; font-weight: 700; }}
.stButton > button[kind="primary"]:hover:not(:disabled) {{ color: {P['bg']}; box-shadow: 0 0 22px rgba(60,240,210,.45); }}
.stButton > button:disabled, .stButton > button[kind="primary"]:disabled {{ opacity: .3; background: transparent; color: {P['muted']}; border-color: {P['line_hi']}; box-shadow: none; }}
[data-baseweb="select"] > div, [data-testid="stTextInput"] input {{ border-radius: 0; font-family: var(--hud-mono); }}

/* sidebar */
[data-testid="stSidebar"] {{ background: {P['panel']}; border-right: 1px solid {P['line']}; }}
[data-testid="stSidebar"] .hud-side {{ font-family: var(--hud-mono); color: {P['cyan']}; font-size: .7rem; letter-spacing: .24em;
  text-transform: uppercase; border-bottom: 1px solid {P['line']}; padding-bottom: .35rem; margin: 1.1rem 0 .4rem; }}
[data-testid="stSidebar"] .hud-side--first {{ margin-top: 0; }}

@media (max-width: 900px) {{
  .hud-tiles {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .hud-clock {{ margin-left: 0; }}
  .st-key-simulation_layout [data-testid="stHorizontalBlock"] {{ flex-direction: column; gap: 1rem; }}
  .st-key-simulation_layout [data-testid="stColumn"] {{ width: 100% !important; flex: 0 1 auto !important; min-width: 0; }}
}}
@media (max-width: 640px) {{
  .block-container {{ padding: 3.4rem .75rem 2rem; }}
  .hud-tile__value {{ font-size: 1.5rem; }}
  [data-testid="stSidebar"] button, [data-testid="stTabs"] [role="tab"] {{ min-height: 44px; }}
  [data-testid="stTabs"] [role="tablist"] {{ overflow-x: auto; }}
}}
"""


def inject_css() -> None:
    st.markdown(f"<style>{GLOBAL_CSS}</style>", unsafe_allow_html=True)


def side_label(text: str, first: bool = False) -> str:
    cls = "hud-side hud-side--first" if first else "hud-side"
    return f'<div class="{cls}">{escape(text)}</div>'


def readout(rows: List[Tuple[str, str]]) -> str:
    body = "".join(f"<dt>{escape(k)}</dt><dd>{escape(str(v))}</dd>" for k, v in rows)
    return f'<dl class="hud-readout">{body}</dl>'
