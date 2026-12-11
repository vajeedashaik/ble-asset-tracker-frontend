"""HUD theme HTML builders: pure functions, must escape user/back-end supplied text."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from views.theme import command_bar, panel_head, pill, tile, tile_row  # noqa: E402


def test_pill_escapes_and_maps_tone():
    html = pill("<b>x</b>", "warn")
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "<b>" not in html
    assert "hud-pill--warn" in html


def test_pill_unknown_tone_falls_back_to_neutral():
    assert "hud-pill--neutral" in pill("idle", "nope")


def test_tile_renders_label_value_sub_and_escapes():
    html = tile("Assets", "<1>", sub="note & more")
    assert "Assets" in html and "&lt;1&gt;" in html and "note &amp; more" in html


def test_tile_progress_is_clamped():
    assert "width:100%" in tile("Replay", "x", progress=3.0)
    assert "width:0%" in tile("Replay", "x", progress=-1)
    assert "hud-tile__bar" not in tile("Replay", "x")


def test_tile_row_wraps_tiles():
    html = tile_row([tile("A", "1"), tile("B", "2")])
    assert html.count("hud-tile\"") == 2 and "hud-tiles" in html


def test_command_bar_contains_status_clock_and_pills():
    html = command_bar("running", "09:06:07 UTC", [("Model", pill("mock (illustrative)", "warn"))])
    assert "BLE<b>//</b>TRACK" in html and "running" in html and "09:06:07 UTC" in html
    assert "mock (illustrative)" in html and "Model" in html
    assert "hud-live--on" in html
    assert "hud-live--on" not in command_bar("paused", "x", [])


def test_panel_head_escapes():
    html = panel_head("Floor <1>", meta="a&b")
    assert "Floor &lt;1&gt;" in html and "a&amp;b" in html
