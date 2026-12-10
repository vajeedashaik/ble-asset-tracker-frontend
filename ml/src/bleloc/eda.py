"""Exploratory data analysis on the REAL primary dataset. Writes PNG figures and eda_stats.json.

Temporal and session plots are NOT produced: the dataset has no timestamp, day or session fields (verified).
Usage (from ml/): python -m bleloc.eda --raw ../backend/data/raw/mendeley_3v9mcsvcd2 --out reports
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .dataset import SENTINEL, load_dataset  # noqa: E402

DPI = 200
BLUE, ORANGE, GREY = "#0072B2", "#D55E00", "#6B7280"


def _save(fig, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


def run(raw: Path, out: Path) -> dict:
    ds = load_dataset(raw)
    df, anchors = ds.df, ds.anchor_ids
    fig_dir = out / "figures" / "eda"
    fig_dir.mkdir(parents=True, exist_ok=True)
    R = ds.rssi_matrix()
    obs = ~np.isnan(R)
    stats: dict = {"note": "computed on the full published dataset (all 11 devices)"}

    # 1. RSSI distribution per anchor (observed values only)
    fig, ax = plt.subplots(figsize=(11, 4.5))
    ax.boxplot([R[obs[:, j], j] for j in range(len(anchors))], showfliers=False)
    ax.set_xticks(range(1, len(anchors) + 1), anchors, rotation=45)
    ax.set_ylabel("RSSI (dBm), observed readings only")
    ax.set_title(f"RSSI distribution per anchor (sentinel {SENTINEL} dBm excluded)")
    _save(fig, fig_dir / "01_rssi_per_anchor.png")
    stats["rssi_observed"] = {a: {"n": int(obs[:, j].sum()), "min": float(np.nanmin(R[:, j])),
                                  "median": float(np.nanmedian(R[:, j])), "max": float(np.nanmax(R[:, j]))}
                              for j, a in enumerate(anchors)}

    # 2. missing distribution
    miss_share = 1 - obs.mean(axis=0)
    vis = obs.sum(axis=1)
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    axs[0].bar(anchors, miss_share * 100, color=GREY)
    axs[0].set_ylabel("% of rows not detected"); axs[0].set_title("Not-detected share per anchor")
    axs[0].tick_params(axis="x", rotation=45)
    counts = np.bincount(vis, minlength=len(anchors) + 1)
    axs[1].bar(range(len(counts)), counts, color=BLUE)
    axs[1].set_xlabel("anchors observed in a row"); axs[1].set_ylabel("rows")
    axs[1].set_title("Observed anchors per fingerprint")
    _save(fig, fig_dir / "02_missing_values.png")
    stats["missing_share_per_anchor"] = dict(zip(anchors, map(float, miss_share)))
    stats["observed_anchors_per_row"] = {str(i): int(c) for i, c in enumerate(counts)}

    # 3. room-wise and 4. reference-point distribution
    rc = df.ROOM_ID.value_counts().sort_index(key=lambda s: s.astype(int))
    lc = df.LABEL.value_counts()
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    axs[0].bar(rc.index, rc.values, color=BLUE); axs[0].set_xlabel("ROOM_ID"); axs[0].set_ylabel("rows")
    axs[0].set_title("Samples per room (class balance)")
    axs[1].hist(lc.values, bins=20, color=BLUE); axs[1].set_xlabel("rows per reference position (LABEL)")
    axs[1].set_ylabel("positions"); axs[1].set_title(f"Samples per reference position ({len(lc)} positions)")
    _save(fig, fig_dir / "03_04_room_and_position_counts.png")
    stats["rows_per_room"] = {str(k): int(v) for k, v in rc.items()}
    stats["positions_per_room"] = {str(k): int(v) for k, v in df.groupby("ROOM_ID").LABEL.nunique().items()}

    # 5. coordinates + 6. anchors
    pos = df.groupby("LABEL")[["X", "Y", "ROOM_ID"]].first()
    fig, ax = plt.subplots(figsize=(12, 6.5))
    rooms = sorted(pos.ROOM_ID.unique(), key=int)
    cmap = plt.get_cmap("tab20")
    for i, r in enumerate(rooms):
        p = pos[pos.ROOM_ID == r]
        ax.scatter(p.X, p.Y, s=22, color=cmap(i % 20), label=f"room {r}")
    ax_xy = np.array([ds.anchor_positions[a] for a in anchors])
    ax.scatter(ax_xy[:, 0], ax_xy[:, 1], marker="^", s=110, color="black", label="anchor")
    for a, (x, y) in zip(anchors, ax_xy):
        ax.annotate(a, (x, y), textcoords="offset points", xytext=(4, 5), fontsize=8)
    ax.set_aspect("equal"); ax.set_xlabel("X (dataset units, metres assumed)"); ax.set_ylabel("Y")
    ax.set_title("Reference positions coloured by room, and published anchor positions")
    ax.legend(fontsize=7, ncol=2, loc="center left", bbox_to_anchor=(1.01, 0.5))
    _save(fig, fig_dir / "05_06_positions_and_anchors.png")

    # 7. correlation (observed-pairs only, pandas pairwise)
    corr = pd.DataFrame(R, columns=anchors).corr(min_periods=50)
    fig, ax = plt.subplots(figsize=(8, 7))
    im = ax.imshow(corr.values, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(anchors)), anchors, rotation=90); ax.set_yticks(range(len(anchors)), anchors)
    fig.colorbar(im, ax=ax, label="Pearson r (pairwise, observed pairs, >= 50)")
    ax.set_title("RSSI correlation between anchors")
    _save(fig, fig_dir / "07_rssi_correlation.png")

    # 8. mean RSSI per room x anchor (observed) and 9. device variation
    room_mean = pd.DataFrame(R, columns=anchors).groupby(df.ROOM_ID.values).mean()
    room_mean = room_mean.loc[sorted(room_mean.index, key=int)]
    fig, ax = plt.subplots(figsize=(11, 6))
    im = ax.imshow(room_mean.values, cmap="viridis", aspect="auto")
    ax.set_xticks(range(len(anchors)), anchors, rotation=45); ax.set_yticks(range(len(room_mean)), room_mean.index)
    ax.set_ylabel("ROOM_ID"); fig.colorbar(im, ax=ax, label="mean observed RSSI (dBm); blank = never observed")
    ax.set_title("Signal strength by room and anchor")
    _save(fig, fig_dir / "08_rssi_by_room.png")

    dev_mean = pd.DataFrame(R, columns=anchors).groupby(df.DEVICE.values).mean()
    dev_vis = pd.Series(vis).groupby(df.DEVICE.values).mean()
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.5))
    im = axs[0].imshow(dev_mean.values, cmap="viridis", aspect="auto")
    axs[0].set_xticks(range(len(anchors)), anchors, rotation=45); axs[0].set_yticks(range(len(dev_mean)), dev_mean.index)
    axs[0].set_ylabel("DEVICE"); axs[0].set_title("Mean observed RSSI by device and anchor")
    fig.colorbar(im, ax=axs[0], label="dBm")
    axs[1].bar(dev_vis.index, dev_vis.values, color=BLUE); axs[1].set_ylabel("mean anchors observed per row")
    axs[1].set_title("Detection rate by device"); axs[1].tick_params(axis="x", rotation=45)
    _save(fig, fig_dir / "09_device_variation.png")
    stats["mean_observed_anchors_per_device"] = {str(k): float(v) for k, v in dev_vis.items()}
    stats["device_mean_rssi_spread_db"] = float((dev_mean.max() - dev_mean.min()).mean())

    # 12. spatial coverage: anchors observed per position (blind spots)
    per_pos = pd.Series(vis).groupby(df.LABEL.values).mean()
    pos = pos.assign(mean_visible=per_pos.reindex(pos.index).values)
    fig, ax = plt.subplots(figsize=(12, 6.5))
    sc = ax.scatter(pos.X, pos.Y, c=pos.mean_visible, cmap="magma", s=40)
    ax.scatter(ax_xy[:, 0], ax_xy[:, 1], marker="^", s=90, color=BLUE, label="anchor")
    ax.set_aspect("equal"); fig.colorbar(sc, ax=ax, label="mean anchors observed at position")
    ax.set_title("Spatial coverage: anchors observed per reference position (low = potential blind spot)")
    ax.legend()
    _save(fig, fig_dir / "12_spatial_coverage.png")
    stats["positions_with_mean_visible_below_2"] = sorted(pos.index[pos.mean_visible < 2].tolist())

    stats["temporal_and_session_plots"] = "NOT PRODUCED: no timestamp/day/session fields in the dataset"
    (out / "metrics").mkdir(parents=True, exist_ok=True)
    (out / "metrics" / "eda_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, type=Path)
    ap.add_argument("--out", default=Path("reports"), type=Path)
    a = ap.parse_args()
    s = run(a.raw, a.out)
    print(json.dumps({k: s[k] for k in ("observed_anchors_per_row", "positions_with_mean_visible_below_2",
                                        "device_mean_rssi_spread_db")}, indent=1))


if __name__ == "__main__":
    main()
