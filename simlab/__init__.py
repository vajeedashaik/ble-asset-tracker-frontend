"""Interactive BLE Simulation Lab: a bidirectional Streamlit component served from ``simlab/frontend``.

The whole simulation (virtual devices, synthetic RSSI, localisation, simulation-trained models) runs client-side
in the component, so its state is fully isolated from the backend's dataset-replay state and no backend endpoint is
added or changed. The engine is tested with ``node --test tests/js`` (wrapped by tests/test_simlab.py).
"""
from __future__ import annotations

from pathlib import Path

import streamlit.components.v1 as components

FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"
_component = components.declare_component("sim_lab", path=str(FRONTEND_DIR))


def render_sim_lab(key: str = "sim_lab"):
    """Render the Simulation Lab. Returns None: the component does not send data back to Python."""
    return _component(key=key, default=None)
