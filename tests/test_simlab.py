"""Simulation Lab: engine tests (node), component packaging, and mode isolation in the Streamlit app."""
import shutil
import subprocess
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app.py")
FRONTEND = ROOT / "simlab" / "frontend"
NODE = shutil.which("node")


def all_text(at):
    parts = [e.value for e in at.markdown] + [e.value for e in at.warning] + [e.value for e in at.error] \
        + [e.value for e in at.info] + [e.value for e in at.caption]
    return "\n".join(str(p) for p in parts)


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed; engine tests need `node --test`")
def test_engine_suite_passes_under_node():
    proc = subprocess.run([NODE, "--test", "--test-reporter=tap", str(ROOT / "tests" / "js" / "engine.test.js")],
                          capture_output=True, text=True, timeout=600, cwd=ROOT)
    tail = (proc.stdout + proc.stderr)[-3000:]
    assert proc.returncode == 0, tail
    assert "# fail 0" in proc.stdout, tail


def test_component_bundle_is_complete_and_self_contained():
    for name in ("index.html", "engine.js", "charts.js", "app.js", "worker.js", "styles.css"):
        assert (FRONTEND / name).is_file(), name
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    for script in ("engine.js", "charts.js", "app.js"):
        assert f'src="{script}"' in html
    # visibly identified as a simulation, and not claiming real-world results
    assert "SIMULATION" in html and "Not real-world measurements" in html
    assert "not real-world experimental results" in html
    # no backend calls from the lab: simulation state stays isolated from dataset replay
    for name in ("engine.js", "app.js", "worker.js", "charts.js"):
        src = (FRONTEND / name).read_text(encoding="utf-8")
        assert "fetch(" not in src and "XMLHttpRequest" not in src and "/api/v1" not in src, name


def test_engine_never_touches_the_public_dataset_or_real_model():
    src = (FRONTEND / "engine.js").read_text(encoding="utf-8").lower()
    assert "bundle" not in src and ".joblib" not in src and ".csv" not in src
    assert "simulation-trained" in src and "not trained on real ble measurements" in src


def _app(monkeypatch, mode=None, **env):
    for k in ("API_BASE_URL", "DEMO_FIXTURES", "POLL_SECONDS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    at = AppTest.from_file(APP, default_timeout=30)
    if mode:
        at.query_params["mode"] = mode
    at.run()
    return at


def test_simulation_lab_does_not_need_the_backend(monkeypatch):
    # An unreachable backend must not matter: the lab never calls it.
    at = _app(monkeypatch, mode="sim", API_BASE_URL="http://127.0.0.1:1")
    assert not at.exception
    assert at.radio(key="mode_switch").value == "Simulation Lab"
    text = all_text(at)
    assert "connection_error" not in text and "Configuration error" not in text
    assert "MOCK MODEL" not in text  # replay banners belong to replay mode only


def test_simulation_mode_ignores_invalid_replay_config(monkeypatch):
    at = _app(monkeypatch, mode="sim", DEMO_FIXTURES="perhaps")
    assert not at.exception
    assert not any("Configuration error" in e.value for e in at.error)


def test_live_default_waits_for_physical_observations(monkeypatch):
    at = _app(monkeypatch, API_BASE_URL="http://127.0.0.1:1")
    assert not at.exception
    text = all_text(at)
    assert at.radio(key="mode_switch").value == "Live tracking"
    assert "Windows receivers" in text and "MOCK DATA" not in text
    assert "connection_error" not in text


def test_mode_switch_moves_between_simulation_and_replay(monkeypatch):
    at = _app(monkeypatch, mode="sim", DEMO_FIXTURES="true")
    assert at.radio(key="mode_switch").value == "Simulation Lab"
    at.radio(key="mode_switch").set_value("Dataset Replay").run()
    assert not at.exception
    assert any("MOCK DATA" in w.value for w in at.warning)  # fixture-mode replay banner
    at.radio(key="mode_switch").set_value("Simulation Lab").run()
    assert not any("MOCK DATA" in w.value for w in at.warning)


def test_requirements_unchanged_no_new_framework():
    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    for framework in ("react", "vue", "svelte", "angular"):
        assert framework not in reqs
