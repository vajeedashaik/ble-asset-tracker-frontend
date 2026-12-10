"""Generate backend inputs from the VERIFIED raw dataset (no invented geometry).

Writes:
  backend/data/mappings/mendeley_3v9mcsvcd2.json   source-column mapping for scripts/prepare_dataset.py
  backend/data/floors/mendeley_3v9mcsvcd2_floor.json  geometry_source "dataset": published anchor positions,
      bounds = bounding box of published anchor + reference coordinates plus a 1-unit display margin.
      rooms = [] because the dataset publishes no room boundaries (only ROOM_ID labels).
Usage (from ml/): python -m bleloc.backend_assets --raw ../backend/data/raw/mendeley_3v9mcsvcd2 --backend ../backend
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from .dataset import SENTINEL, load_dataset

MARGIN = 1.0


def build(raw: Path, backend: Path) -> tuple[Path, Path]:
    ds = load_dataset(raw)
    mapping = {
        "_comment": ("Mapping for Mendeley dataset 3v9mcsvcd2 v1 (CC BY 4.0, doi:10.17632/3v9mcsvcd2.1). "
                     "-105 is the dataset's not-detected sentinel. No timestamp or session columns exist."),
        "format": "wide",
        "anchor_columns": {a: a for a in ds.anchor_ids},
        "label_columns": {"true_x": "X", "true_y": "Y", "true_room_id": "ROOM_ID"},
        "device_column": "DEVICE",
        "missing_sentinels": [SENTINEL],
        "rssi_valid_range": [-127, -1],
    }
    xs = [p[0] for p in ds.anchor_positions.values()] + ds.xy[:, 0].tolist()
    ys = [p[1] for p in ds.anchor_positions.values()] + ds.xy[:, 1].tolist()
    floor = {
        "floor_id": "mendeley-3v9mcsvcd2",
        "coordinate_unit": "m",
        "bounds": {"xmin": math.floor(min(xs) - MARGIN), "xmax": math.ceil(max(xs) + MARGIN),
                   "ymin": math.floor(min(ys) - MARGIN), "ymax": math.ceil(max(ys) + MARGIN)},
        "geometry_source": "dataset",
        "rooms": [],
        "anchors": [{"anchor_id": a, "x": float(ds.anchor_positions[a][0]), "y": float(ds.anchor_positions[a][1])}
                    for a in ds.anchor_ids],
    }
    mp = backend / "data" / "mappings" / "mendeley_3v9mcsvcd2.json"
    fp = backend / "data" / "floors" / "mendeley_3v9mcsvcd2_floor.json"
    for p, obj in ((mp, mapping), (fp, floor)):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    return mp, fp


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, type=Path)
    ap.add_argument("--backend", required=True, type=Path)
    a = ap.parse_args()
    for p in build(a.raw, a.backend):
        print("wrote", p)


if __name__ == "__main__":
    main()
