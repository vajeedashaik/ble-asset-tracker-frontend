"""Load and verify the primary dataset: Mendeley Data 3v9mcsvcd2 v1 (CC BY 4.0).

Everything here is derived from the files as published. Verified schema (see ML_DATASET_AUDIT.md):
  - 11 CSV files, one per mobile device, identical headers:
    WAP11,WAP5,WAP3,WAP1,WAP9,WAP12,WAP8,WAP10,WAP6,WAP7,WAP4,WAP2,WAP14,WAP15,WAP13,LABEL,X,Y,DEVICE,ROOM_ID
  - APS_Positions.txt: 'WAP_ID': [x, y] for the 15 anchors (same coordinate frame as X/Y)
  - RSSI integers in dBm; -105 is the "not detected" sentinel (no observed value between -101 and -105)
  - No timestamp, session or day columns.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DATASET_ID = "mendeley-3v9mcsvcd2-v1"
DATASET_DOI = "10.17632/3v9mcsvcd2.1"
DATASET_URL = "https://data.mendeley.com/datasets/3v9mcsvcd2/1"
LICENSE = "CC BY 4.0"
SENTINEL = -105
TARGET_COLUMNS = ("LABEL", "X", "Y", "ROOM_ID")  # never model inputs
META_COLUMNS = ("DEVICE",)                        # grouping only, never a model input
ANCHOR_PATTERN = re.compile(r"^WAP\d+$")
# Published SHA256 values (Mendeley public API, retrieved 2026-12-10). Used to verify local copies.
PUBLISHED_SHA256 = {
    "104D.csv": "d0db81521fdb0a48443cfb4321e2e1462438634d8318a8eb11229391e1444d06",
    "10B2.csv": "c217d6301a9fc589f8ead3fe2ebd37c5551377c13749c7c21648b06e46222d7b",
    "10CE.csv": "276f0a7c7c794e367cf3aa40e9ec7ec6a5c8b25f5f0fc094f7b66fe1a6bb553f",
    "1210.csv": "d3b3f5ac0f791aea7d229d93a2b0fce68fddefe695d50aabf036084ae81ccf20",
    "1211.csv": "074efbb2a3d0f26866cd62b88d259a6662851111548b1e6bed5a92534376e48d",
    "1212.csv": "c51b6ffb6fc178d2457a1b311fd62c23e49eca8dc747cf1733b29ca5a78daab1",
    "121B.csv": "df41dc2a8918a7122b00849c9d392bbfb5b39370fe3ec68bcbcc67023d72b72f",
    "121D.csv": "0be7670e8002327449c8058b0d614130501413ed22f444ec2d4ca4cde3fa3404",
    "1F61.csv": "3253bb1a5fbe92c8d840cd8fceb1ffad9fe7c88e162630355da2bf916b0b7268",
    "2055.csv": "083eead2b229ecab0196662a2ccb3ef2c52fc0d1ae3675709a8fd076de1abdd5",
    "20B5.csv": "429349512a7299a9c7e3c8b5536b585d48dac542c2d754403f2c6299bf5005c5",
    "APS_Positions.txt": "087871be13a9f2312c70e91fa919163b456fb00c7df5a7c5e098228461721eb6",
}


class DatasetError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def anchor_sort_key(anchor_id: str) -> int:
    return int(anchor_id[3:])


def canonical_anchor_order(columns) -> list[str]:
    """Stable, verified ordering: numeric WAP index ascending (WAP1..WAP15). Independent of CSV column order."""
    anchors = [c for c in columns if ANCHOR_PATTERN.match(c)]
    return sorted(anchors, key=anchor_sort_key)


def parse_anchor_positions(path: Path) -> dict[str, tuple[float, float]]:
    """Parse APS_Positions.txt with a regex (never eval/exec on downloaded text)."""
    text = Path(path).read_text(encoding="utf-8")
    pos = {m.group(1): (float(m.group(2)), float(m.group(3)))
           for m in re.finditer(r"'(WAP\d+)'\s*:\s*\[\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\]", text)}
    if not pos:
        raise DatasetError(f"no anchor positions found in {path}")
    return pos


@dataclass
class Dataset:
    df: pd.DataFrame                      # all rows; RSSI sentinel kept as raw ints in *_raw, NaN in anchor columns
    anchor_ids: list[str]                 # canonical order
    anchor_positions: dict[str, tuple[float, float]]
    files: dict[str, str]                 # filename -> sha256 (local)
    checksum_ok: bool

    def rssi_matrix(self) -> np.ndarray:
        """float array (n, n_anchors), NaN = not detected, in canonical anchor order."""
        return self.df[self.anchor_ids].to_numpy(dtype=float)

    @property
    def room(self) -> np.ndarray:
        return self.df["ROOM_ID"].to_numpy()

    @property
    def xy(self) -> np.ndarray:
        return self.df[["X", "Y"]].to_numpy(dtype=float)

    @property
    def device(self) -> np.ndarray:
        return self.df["DEVICE"].to_numpy()

    @property
    def label(self) -> np.ndarray:
        return self.df["LABEL"].to_numpy()

    def checksum(self) -> str:
        """One digest over the per-file digests (sorted by name), identifying this exact dataset copy."""
        return hashlib.sha256(json.dumps(sorted(self.files.items())).encode()).hexdigest()


def load_dataset(raw_dir: Path, require_published_checksums: bool = True) -> Dataset:
    raw_dir = Path(raw_dir)
    csvs = sorted(raw_dir.glob("*.csv"))
    if not csvs:
        raise DatasetError(f"no CSV files in {raw_dir}; see ml/README.md for download instructions")
    files = {p.name: sha256_file(p) for p in [*csvs, raw_dir / "APS_Positions.txt"] if p.exists()}
    checksum_ok = all(PUBLISHED_SHA256.get(n) == h for n, h in files.items()) and set(files) == set(PUBLISHED_SHA256)
    if require_published_checksums and not checksum_ok:
        bad = sorted(n for n in PUBLISHED_SHA256 if files.get(n) != PUBLISHED_SHA256[n])
        raise DatasetError(f"files missing or not matching the published SHA256: {bad}")

    frames, header = [], None
    for p in csvs:
        # DEVICE/ROOM_ID/LABEL as strings: device ids like 1210 would otherwise become integers.
        f = pd.read_csv(p, dtype={"DEVICE": str, "ROOM_ID": str, "LABEL": str})
        if header is None:
            header = list(f.columns)
        elif list(f.columns) != header:
            raise DatasetError(f"{p.name}: header differs from {csvs[0].name}")
        f["source_file"] = p.name
        f["source_row"] = np.arange(1, len(f) + 1)  # 1-based data row, header excluded
        frames.append(f)
    df = pd.concat(frames, ignore_index=True)
    anchors = canonical_anchor_order(header)
    missing_cols = [c for c in TARGET_COLUMNS + META_COLUMNS if c not in df.columns]
    if missing_cols or len(anchors) == 0:
        raise DatasetError(f"schema mismatch: missing {missing_cols}, anchors={anchors}")
    for a in anchors:
        if not pd.api.types.is_integer_dtype(df[a]):
            raise DatasetError(f"{a} is not integer dBm")
        df[a] = df[a].astype(float).where(df[a] != SENTINEL, np.nan)
    positions = parse_anchor_positions(raw_dir / "APS_Positions.txt")
    if set(positions) != set(anchors):
        raise DatasetError(f"anchor ids differ between CSV ({anchors}) and APS_Positions.txt ({sorted(positions)})")
    return Dataset(df=df, anchor_ids=anchors, anchor_positions=positions, files=files, checksum_ok=checksum_ok)
