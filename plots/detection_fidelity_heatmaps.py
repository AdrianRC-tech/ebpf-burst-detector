"""Detection fidelity heatmaps: mean IoU, coverage and precision of the detected [onset, drain] interval vs the real burst (1 s gap).
Averaged over detected bursts only (detection itself is the TPR heatmap); cells with misses show d = detected bursts.

    python plots/detection_fidelity_heatmaps.py
      ->  figures/detection_fidelity_heatmaps/detection_fidelity_heatmaps_{IoU,Coverage,Precision}.{svg,pdf}
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import utils
from utils import with_precision

NAME = "detection_fidelity_heatmaps"
OUT = utils.OUT / NAME
INPUT = utils.DATA / "1s-gapped-bursts" / "results.csv"
METRICS = (("IoU", "iou_pct"), ("Coverage", "coverage_pct"), ("Precision", "precision_pct"))


def overlap_heatmap(df, label, col, detected_only=False):
    """Mean of one metric (%) per (CUSUM window, burst length). One figure per metric.
    detected_only: average over detected bursts only and label cells with misses "d=<detected>"; else missed count as 0."""
    utils.apply()
    df = with_precision(df)
    if detected_only:
        df[col] = df[col].mask(df.missed)
    ws = sorted(df.cusum_window_size.unique())
    bs = sorted(df.burst_window_size.unique())
    fig, ax = plt.subplots(figsize=utils.PAPER_FIGSIZE)
    grid = df.pivot_table(index="cusum_window_size", columns="burst_window_size", values=col,
                          aggfunc="mean").reindex(index=ws, columns=bs)
    d = df.pivot_table(index="cusum_window_size", columns="burst_window_size", values=col,
                       aggfunc="count").reindex(index=ws, columns=bs)
    n = df.groupby(["cusum_window_size", "burst_window_size"]).size().unstack().reindex(index=ws, columns=bs)
    cmap = plt.get_cmap("Blues").copy()
    cmap.set_bad("0.85")  # d=0: no detected burst to average over, so grey "–" rather than a fake 0 %
    im = ax.imshow(grid.to_numpy(dtype=float), vmin=0, vmax=100, cmap=cmap, aspect="auto")
    for i, w in enumerate(ws):
        for j, b in enumerate(bs):
            v = grid.loc[w, b]
            if np.isnan(n.loc[w, b]):
                continue  # cell never run
            color = "white" if v > 60 else "black"  # NaN > 60 is False: black on grey
            partial = d.loc[w, b] < n.loc[w, b]
            ax.text(j, i - (0.13 if partial else 0), "–" if np.isnan(v) else f"{v:.0f}", ha="center", va="center", fontsize=8.5, color=color)
            if partial:
                ax.text(j, i + 0.27, f"d={int(d.loc[w, b])}", ha="center", va="center", fontsize=5.5, color=color)
    ax.set_xticks(range(len(bs)), [str(b) for b in bs])
    ax.set_yticks(range(len(ws)), [str(w) for w in ws])
    ax.tick_params(labelsize=8)
    ax.set_xlabel("Burst length (ms)")
    ax.set_ylabel("CUSUM window (ms)")
    ax.set_title(f"{label} (%)", fontsize=9)
    ax.grid(False)
    cbar = fig.colorbar(im, ax=ax, ticks=[0, 50, 100], pad=0.03)  # colour scale: 0-100 %
    cbar.ax.tick_params(labelsize=8)
    cbar.set_label("Mean (%)", fontsize=8)
    fig.tight_layout()
    return fig


def main():
    df = pd.read_csv(INPUT)
    for label, col in METRICS:
        utils.save(overlap_heatmap(df, label, col, detected_only=True), f"{NAME}_{label}", OUT)


if __name__ == "__main__":
    main()
