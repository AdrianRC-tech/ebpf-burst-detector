"""Burst resolution: bursts resolved as their own event per 5-burst train, one heatmap per short inter-burst gap (50/100/250/400 ms).
The gap is only in the file name; add it to the caption by hand.

    python plots/shortly_gapped_burst_resolution_heatmaps.py
      ->  figures/shortly_gapped_burst_resolution_heatmaps/shortly_gapped_burst_resolution_heatmaps_gap_<G>ms.{svg,pdf}
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import utils

NAME = "shortly_gapped_burst_resolution_heatmaps"
OUT = utils.OUT / NAME
GAPS = (50, 100, 250, 400)  # inter-burst gap (ms); one input file and one panel each
TRAIN = 5


KEY = ["cusum_window_size", "burst_window_size", "rep"]


def resolved_per_run(df, runs=None):
    """Detected burst intervals (onset-drain pairs) per (CUSUM window, burst length, rep): scored detections plus, if runs is given,
    early-backdated ones (n_early). Those overlap the train and characterize it; they only fail the
    TPR onset tolerance, so here they count as an interval (a merged train reads 1, not 0)."""
    r = df.groupby(KEY).detected.sum()
    if runs is not None:
        r = r.add(runs.set_index(KEY).n_early, fill_value=0)
    return r.astype(int)


def gapped_heatmap(df, ws, bs, runs=None):
    """Detected burst intervals per run (colour: min over reps; text: min-max over reps) per (CUSUM window, burst length), for one inter-burst gap.
    ws, bs: the rows / columns, shared by all gaps so the figures line up."""
    utils.apply()
    fig, ax = plt.subplots(figsize=utils.PAPER_FIGSIZE)
    agg = resolved_per_run(df, runs).groupby(["cusum_window_size", "burst_window_size"]).agg(["min", "max"])
    grid = np.full((len(ws), len(bs)), np.nan)
    for i, w in enumerate(ws):
        for j, b in enumerate(bs):
            if (w, b) not in agg.index:
                continue
            r = agg.loc[(w, b)]
            grid[i, j] = r["min"]  # colour = worst run
            label = f"{r['min']:.0f}" if r["min"] == r["max"] else f"{r['min']:.0f}\u2013{r['max']:.0f}"
            ax.text(j + 0.5, i + 0.5, label, ha="center", va="center", fontsize=8.5,
                    color="white" if r["min"] > 3.5 else "black")
    mesh = ax.pcolormesh(grid, vmin=0, vmax=TRAIN, cmap="Blues", edgecolors="white", linewidth=0.5)
    ax.invert_yaxis()
    ax.set_xticks(np.arange(len(bs)) + 0.5, [str(b) for b in bs])
    ax.set_yticks(np.arange(len(ws)) + 0.5, [str(w) for w in ws])
    ax.tick_params(labelsize=8)
    ax.set_xlabel("Burst length (ms)")
    ax.set_ylabel("CUSUM window (ms)")
    ax.grid(False)
    cbar = fig.colorbar(mesh, ax=ax, ticks=range(0, TRAIN + 1), pad=0.03)  # colour scale: 0 to 5 bursts
    cbar.ax.tick_params(labelsize=8)
    cbar.set_label("Detected burst intervals", fontsize=8)
    fig.tight_layout()
    return fig


def main():
    frames = {g: pd.read_csv(utils.DATA / f"{g}ms-gapped-bursts" / "results.csv") for g in GAPS}
    runs = {g: pd.read_csv(utils.DATA / f"{g}ms-gapped-bursts" / "runs.csv") for g in GAPS}
    ws = sorted({w for df in frames.values() for w in df.cusum_window_size.unique()})
    bs = sorted({b for df in frames.values() for b in df.burst_window_size.unique()})
    for g, df in frames.items():
        utils.save(gapped_heatmap(df, ws, bs, runs[g]), f"{NAME}_gap_{g}ms", OUT)


if __name__ == "__main__":
    main()
