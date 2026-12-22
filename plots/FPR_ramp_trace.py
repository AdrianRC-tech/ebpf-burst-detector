"""One linear-ramp run over time: ingress rate, BPF-MBD's learned baseline vs the static one, and false-alarm onsets.
Input: data/drift-baseline-ramp/trace_w<ms>_rep01.csv, 1 s bins written by
    experiments/analysis/replay_static_baseline.py --trace RUN_DIR OUT.csv

    python plots/FPR_ramp_trace.py   ->  figures/FPR/FPR_ramp_trace_w<ms>.{svg,pdf}
"""
import matplotlib.pyplot as plt
import pandas as pd

import utils

DIR = utils.DATA / "drift-baseline-ramp"


def figure(df):
    utils.apply()
    df = df[df.t_s < 600]  # drop the last bins, where k6 stops (detector arms ~0.5 s into SETTLE_S + TAIL_S = 604 s)
    fig, (ax, rug) = plt.subplots(2, 1, figsize=utils.PAPER_FIGSIZE, sharex=True,
                                  gridspec_kw={"height_ratios": [4, 1], "hspace": 0.08})
    t = df.t_s / 60
    ax.plot(t, df.bytes_per_s / 1e6, color="0.6", lw=0.6, label="Ingress")
    variants = (("online", utils.ONSET, "BPF-MBD"), ("static", utils.DRAIN, "Static mean/stdev"))
    for row, (name, color, label) in enumerate(variants):
        ax.plot(t, df[f"{name}_mu"] / 1e6, color=color, lw=1.2, label=f"{label} $\\mu$")
        hits = df[df[f"{name}_onsets"] > 0]  # one tick per second holding >= 1 alarm onset
        rug.plot(hits.t_s / 60, [1 - row] * len(hits), "|", color=color, ms=5, mew=0.8)
    ax.set_ylabel("Ingress (MB/s)")
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, fontsize=6.5, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0),
              handlelength=1.2, columnspacing=0.8)
    rug.set_ylim(-0.7, 1.7)
    rug.set_yticks([1, 0], ["BPF-MBD", "Static"], fontsize=6.5)
    rug.tick_params(axis="y", length=0)
    rug.grid(False)
    rug.spines["left"].set_visible(False)
    rug.set_xlabel("Time (min)")
    fig.align_ylabels()
    fig.subplots_adjust(left=0.2, right=0.97, top=0.88, bottom=0.18)
    return fig


def main():
    for f in sorted(DIR.glob("trace_w*_rep01.csv")):
        name = "FPR_ramp_" + f.stem.removesuffix("_rep01")
        utils.save(figure(pd.read_csv(f)), name, utils.OUT / "FPR")


if __name__ == "__main__":
    main()
