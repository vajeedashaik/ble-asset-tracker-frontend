"""Result figures generated ONLY from reports/metrics/results.json and final_test_predictions.npz (actual runs).
Usage (from ml/): python -m bleloc.figures --reports reports --raw ../backend/data/raw/mendeley_3v9mcsvcd2
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .dataset import load_dataset  # noqa: E402
from .evaluation import euclidean_errors  # noqa: E402

DPI = 200
# Okabe-Ito order (CVD-safe); marker shapes added where series share a chart.
C = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000"]
MK = ["o", "s", "D", "^", "v", "P", "X"]
NAMES = {"nearest_anchor": "Nearest anchor", "trilateration": "Trilateration", "knn": "KNN", "rf": "Random Forest",
         "xgb": "XGBoost", "mlp": "MLP"}


def _save(fig, p):
    fig.tight_layout()
    fig.savefig(p, dpi=DPI)
    plt.close(fig)


def run(reports: Path, raw: Path) -> None:
    res = json.loads((reports / "metrics" / "results.json").read_text(encoding="utf-8"))
    pr = np.load(reports / "metrics" / "final_test_predictions.npz", allow_pickle=False)
    out = reports / "figures" / "results"
    out.mkdir(parents=True, exist_ok=True)
    fam = list(res["families"])
    rows = [(k, v["test_A"]) for k, v in res["baselines"].items()] + [(k, res["families"][k]["test_A"]) for k in fam]
    names = [NAMES[k] for k, _ in rows]
    sub = "Test: 3 held-out devices (device holdout)"

    # 1 + 2: accuracy / macro-F1 and mean error comparison
    fig, axs = plt.subplots(1, 2, figsize=(13, 4.6))
    acc = [m["classification"]["accuracy"] for _, m in rows]
    f1 = [m["classification"]["macro_f1"] for _, m in rows]
    x = np.arange(len(rows))
    axs[0].bar(x - 0.2, acc, 0.38, color=C[0], label="accuracy")
    axs[0].bar(x + 0.2, f1, 0.38, color=C[1], label="macro F1", hatch="//", edgecolor="white")
    axs[0].set_xticks(x, names, rotation=20); axs[0].set_ylim(0, 1); axs[0].set_ylabel("score")
    axs[0].set_title("Room classification"); axs[0].legend()
    for i, (a_, f_) in enumerate(zip(acc, f1)):
        axs[0].text(i - 0.2, a_ + 0.01, f"{a_:.2f}", ha="center", fontsize=7)
    me = [m["regression"]["mean_error_m"] for _, m in rows]
    p90 = [m["regression"]["p90_error_m"] for _, m in rows]
    axs[1].bar(x - 0.2, me, 0.38, color=C[0], label="mean")
    axs[1].bar(x + 0.2, p90, 0.38, color=C[1], label="P90", hatch="//", edgecolor="white")
    axs[1].set_xticks(x, names, rotation=20); axs[1].set_ylabel("Euclidean error (m)")
    axs[1].set_title("Coordinate error (lower is better)"); axs[1].legend()
    for i, v in enumerate(me):
        axs[1].text(i - 0.2, v + 0.05, f"{v:.2f}", ha="center", fontsize=7)
    fig.suptitle(sub, fontsize=10)
    _save(fig, out / "01_02_model_comparison.png")

    # 3: confusion matrix of the final model
    cm = np.array(res["final"]["test_A"]["classification"]["confusion_matrix"], float)
    labels = res["final"]["test_A"]["classification"]["labels"]
    cmn = cm / cm.sum(axis=1, keepdims=True).clip(1)
    fig, ax = plt.subplots(figsize=(8, 7))
    im = ax.imshow(cmn, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(labels)), labels, rotation=90); ax.set_yticks(range(len(labels)), labels)
    ax.set_xlabel("predicted room"); ax.set_ylabel("true room")
    for i in range(len(labels)):
        for j in range(len(labels)):
            if cm[i, j]:
                ax.text(j, i, int(cm[i, j]), ha="center", va="center", fontsize=6,
                        color="white" if cmn[i, j] > 0.5 else "black")
    fig.colorbar(im, ax=ax, label="row-normalised share")
    ax.set_title(f"Final model ({NAMES[res['final']['family']]}, calibrated) confusion matrix\n{sub}")
    _save(fig, out / "03_confusion_matrix.png")

    # 4 + 10: ground truth vs predicted on the verified dataset geometry (anchors + reference positions)
    ds = load_dataset(raw)
    axy = np.array([ds.anchor_positions[a] for a in ds.anchor_ids])
    xt, xp = pr["xy_true"], pr["xy_pred"]
    rng = np.random.default_rng(0)
    pick = rng.choice(len(xt), size=min(400, len(xt)), replace=False)
    fig, ax = plt.subplots(figsize=(13, 6.8))
    for i in pick:
        ax.plot([xt[i, 0], xp[i, 0]], [xt[i, 1], xp[i, 1]], color="#9CA3AF", lw=0.6, zorder=1)
    ax.scatter(xt[pick, 0], xt[pick, 1], s=18, color=C[0], label="true reference position", zorder=2)
    ax.scatter(xp[pick, 0], xp[pick, 1], s=14, color=C[1], marker="s", label="predicted", zorder=3)
    ax.scatter(axy[:, 0], axy[:, 1], marker="^", s=110, color="black", label="anchor (published)", zorder=4)
    ax.set_aspect("equal"); ax.set_xlabel("X (m, as published)"); ax.set_ylabel("Y (m)")
    ax.set_title(f"Ground truth vs prediction, 400 random held-out-device samples (grey = error vector)\n"
                 "Geometry: published anchor and reference coordinates only; no room boundaries are published")
    ax.legend(loc="upper right", fontsize=8)
    _save(fig, out / "04_10_truth_vs_prediction.png")

    # 5: error CDF
    fig, ax = plt.subplots(figsize=(8, 5))
    curves = [("nearest_anchor", pr["na_xy"]), ("trilateration", pr["tri_xy"])] + [(f, pr[f"{f}_xy"]) for f in fam]
    for i, (k, p) in enumerate(curves):
        e = np.sort(euclidean_errors(xt, p))
        ax.plot(e, np.arange(1, len(e) + 1) / len(e), color=C[i % len(C)], lw=2, label=NAMES[k],
                marker=MK[i % len(MK)], markevery=max(1, len(e) // 8), ms=5)
    ax.set_xlim(0, 15); ax.set_xlabel("Euclidean error (m)"); ax.set_ylabel("share of test samples")
    ax.grid(alpha=0.3); ax.legend(); ax.set_title(f"Localization error CDF\n{sub}")
    _save(fig, out / "05_error_cdf.png")

    # 6 + 7: robustness
    rob = res["robustness"]
    for key, fname, xlabel in (("missing", "06_missing_anchor_robustness.png", "observed anchors removed per sample"),
                               ("noise", "07_noise_robustness.png", "added Gaussian noise std (dB)")):
        fig, axs = plt.subplots(1, 2, figsize=(12, 4.4))
        for i, (f, lv) in enumerate(rob[key].items()):
            xs = list(lv)
            lbl = [("25%" if k == "0.25" else "50%" if k == "0.5" else k) for k in xs]
            axs[0].plot(lbl, [lv[k]["accuracy"] for k in xs], marker=MK[i], color=C[i], lw=2, label=NAMES[f])
            axs[1].plot(lbl, [lv[k]["mean_error_m"] for k in xs], marker=MK[i], color=C[i], lw=2, label=NAMES[f])
        axs[0].set_ylabel("room accuracy"); axs[1].set_ylabel("mean error (m)")
        for ax in axs:
            ax.set_xlabel(xlabel); ax.grid(alpha=0.3); ax.legend()
        fig.suptitle(f"SYNTHETIC perturbation of held-out-device fingerprints ({key})", fontsize=11)
        _save(fig, out / fname)

    # 8 + 9: latency and size
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    lat = [res["families"][f]["latency"]["median_ms"] for f in fam]
    p95 = [res["families"][f]["latency"]["p95_ms"] for f in fam]
    size = [res["families"][f]["size_bytes"] / 1e6 for f in fam]
    x = np.arange(len(fam))
    axs[0].bar(x - 0.2, lat, 0.38, color=C[0], label="median"); axs[0].bar(x + 0.2, p95, 0.38, color=C[1], label="P95", hatch="//", edgecolor="white")
    axs[0].set_xticks(x, [NAMES[f] for f in fam]); axs[0].set_ylabel("ms per single prediction"); axs[0].legend()
    axs[0].set_title("Model-only inference latency (this laptop CPU)")
    axs[1].bar(x, size, color=C[2]); axs[1].set_xticks(x, [NAMES[f] for f in fam]); axs[1].set_ylabel("MB (joblib, compress=3)")
    axs[1].set_title("Serialized model size (uncalibrated room + X/Y models)")
    for i, v in enumerate(size):
        axs[1].text(i, v, f"{v:.2f}", ha="center", va="bottom", fontsize=8)
    _save(fig, out / "08_09_latency_and_size.png")

    # 11: raw vs smoothed (SIMULATED)
    sm = res["smoothing"]
    ex = sm["example"]
    fig, axs = plt.subplots(1, 2, figsize=(13, 5))
    t = np.array(ex["truth"])
    axs[0].plot(t[:, 0], t[:, 1], color="black", lw=2.5, label="simulated true path")
    for i, k in enumerate(["raw", "ema_0.5", "kalman"]):
        p = np.array(ex[k])
        axs[0].plot(p[:, 0], p[:, 1], color=C[i], lw=1.4, marker=MK[i], ms=3, label=k)
    axs[0].set_aspect("equal"); axs[0].legend(fontsize=8); axs[0].set_xlabel("X (m)"); axs[0].set_ylabel("Y (m)")
    axs[0].set_title("Example SIMULATED trajectory (real held-out fingerprints)")
    ks = list(sm["results"])
    axs[1].bar(np.arange(len(ks)) - 0.2, [sm["results"][k]["mean_error_m"] for k in ks], 0.38, color=C[0], label="mean error")
    axs[1].bar(np.arange(len(ks)) + 0.2, [sm["results"][k]["mean_jitter_m"] for k in ks], 0.38, color=C[1], label="mean jitter", hatch="//", edgecolor="white")
    axs[1].set_xticks(range(len(ks)), ks); axs[1].set_ylabel("m"); axs[1].legend()
    axs[1].set_title(f"{sm['n_trajectories']} simulated trajectories x {sm['steps']} steps")
    fig.suptitle("Temporal smoothing on SIMULATED trajectories (dataset is stationary)", fontsize=11)
    _save(fig, out / "11_smoothing_simulated.png")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", default=Path("reports"), type=Path)
    ap.add_argument("--raw", required=True, type=Path)
    a = ap.parse_args()
    run(a.reports, a.raw)
    print("figures written to", a.reports / "figures" / "results")


if __name__ == "__main__":
    main()
