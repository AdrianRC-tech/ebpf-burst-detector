"""False alarms per minute on flat 2500 rps burst-free load, per CUSUM window.
Reps pooled per bar (15 min each), annotated with the rate; a 0 means < 3/(total minutes) (95 %), not a proven zero.

    python plots/FPR.py   ->  figures/FPR/FPR.{svg,pdf}
"""
import matplotlib.pyplot as plt
import pandas as pd

import utils

INPUT = utils.DATA / "flat-baseline" / "runs.csv"


def fp_per_min(runs):
    """{cusum_w: (onsets, per_min)} pooled over reps. One false alarm = one onset/drain pair = one onset."""
    out = {}
    for w, sub in runs.groupby("cusum_window_size"):
        n = int(sub.n_onset_events.sum())
        out[int(w)] = (n, n / sub.duration_s.sum() * 60)
    return out


def fpr_figure(table):
    utils.apply()
    fig, ax = plt.subplots(figsize=utils.PAPER_FIGSIZE)
    windows = sorted(table)
    for i, w in enumerate(windows):
        rate = table[w][1]
        ax.bar(i, rate, 0.6, color=utils.ONSET, alpha=0.7, zorder=2)
        ax.annotate(f"{rate:.2g}", (i, rate), xytext=(0, 2), textcoords="offset points",
                    ha="center", va="bottom", fontsize=6.5)
    ax.set_xticks(range(len(windows)), [str(w) for w in windows])
    ax.set_xlabel("CUSUM window (ms)")
    ax.set_ylabel("False alarms per minute")
    ax.set_ylim(0, max(r for _, r in table.values()) * 1.2 or 1)
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    return fig


def main():
    utils.save(fpr_figure(fp_per_min(pd.read_csv(INPUT))), "FPR", utils.OUT / "FPR")


if __name__ == "__main__":
    main()
