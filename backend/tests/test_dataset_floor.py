"""ML32: the committed dataset floor is valid contract geometry and agrees with the raw dataset frame.
The raw-data cross-check is skipped (NOT RUN) when the gitignored raw files are absent."""
import json
import re

import pytest

from app.config import BACKEND_DIR
from app.schemas import Floor

FLOOR = BACKEND_DIR / "data" / "floors" / "mendeley_3v9mcsvcd2_floor.json"
RAW = BACKEND_DIR / "data" / "raw" / "mendeley_3v9mcsvcd2"


def test_dataset_floor_validates_and_invents_no_rooms():
    f = Floor.model_validate_json(FLOOR.read_text(encoding="utf-8"))
    assert f.geometry_source == "dataset" and f.rooms == [] and len(f.anchors) == 15
    for a in f.anchors:
        assert f.bounds.xmin <= a.x <= f.bounds.xmax and f.bounds.ymin <= a.y <= f.bounds.ymax


@pytest.mark.skipif(not (RAW / "APS_Positions.txt").is_file(), reason="raw dataset not present")
def test_dataset_floor_matches_published_anchor_positions_and_reference_points():
    import pandas as pd
    f = json.loads(FLOOR.read_text(encoding="utf-8"))
    text = (RAW / "APS_Positions.txt").read_text(encoding="utf-8")
    published = {m[0]: (float(m[1]), float(m[2]))
                 for m in re.findall(r"'(WAP\d+)'\s*:\s*\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]", text)}
    assert {a["anchor_id"]: (a["x"], a["y"]) for a in f["anchors"]} == published
    b = f["bounds"]
    for csv in RAW.glob("*.csv"):
        df = pd.read_csv(csv, usecols=["X", "Y"])
        assert df.X.between(b["xmin"], b["xmax"]).all() and df.Y.between(b["ymin"], b["ymax"]).all()
