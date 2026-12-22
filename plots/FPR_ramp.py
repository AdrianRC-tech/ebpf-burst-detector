"""False alarms under the 2500 -> 3000 -> 2500 rps linear ramp: online-learned detector vs static-baseline CUSUM.
Detector = the deployed detector's alarms; static = offline replay of the same windows.csv with mu/sigma frozen
from the first 300 windows (experiments/analysis/replay_static_baseline.py).

    python plots/FPR_ramp.py   ->  figures/FPR/FPR_ramp.{tex,svg,pdf}
"""
import matplotlib.pyplot as plt
import pandas as pd

import utils

INPUT = utils.DATA / "drift-baseline-ramp" / "static_replay.csv"

HEAD = r"""\begin{table}[t]
\centering
\caption{False alarms per 10\,min run (one value per rep) on burst-free load that ramps linearly
2500\,$\to$\,3000\,$\to$\,2500\,rps (5\,min up, 5\,min down). \emph{BPF-MBD} is the deployed detector with its
online-learned baseline; \emph{static mean/stdev} replays the same per-window trace through the same CUSUM with $\mu$ and
$\sigma$ frozen from the first 300 windows. A gradual ramp is not a burst, so every alarm is false.
At 5\,ms the 300 windows cover only 1.5\,s, so the static $\sigma$ is noisy; at 100\,ms they span 30\,s and
already include part of the ramp.}
\label{tab:fpr_ramp}
\begin{tabular}{rrr}
\toprule
Window (ms) & BPF-MBD alarms & Static mean/stdev alarms \\
\midrule
"""
TAIL = "\\bottomrule\n\\end{tabular}\n\\end{table}\n"


def table(runs):
    rows = []
    for w, sub in runs.sort_values("run").groupby("window_ms"):
        cell = lambda col: " / ".join(map(str, sub[col]))
        rows.append(f"{w} & {cell('observed')} & {cell('static')} \\\\")
    return HEAD + "\n".join(rows) + "\n" + TAIL


def per_min(runs):
    """{window: (detector, static)} alarms per minute, pooled over reps."""
    g = runs.groupby("window_ms")[["observed", "static", "minutes"]].sum()
    return {int(w): (r.observed / r.minutes, r.static / r.minutes) for w, r in g.iterrows()}


def figure(rates):
    utils.apply()
    fig, ax = plt.subplots(figsize=utils.PAPER_FIGSIZE)
    windows = sorted(rates)
    for j, (label, color) in enumerate((("BPF-MBD", utils.ONSET), ("Static mean/stdev", utils.DRAIN))):
        xs = [i + (j - 0.5) * utils.BAR_W for i in range(len(windows))]
        ys = [rates[w][j] for w in windows]
        ax.bar(xs, ys, utils.BAR_W, color=color, alpha=0.7, zorder=2, label=label)
        for x, y in zip(xs, ys):
            ax.annotate(f"{y:.2g}", (x, y), xytext=(0, 2), textcoords="offset points",
                        ha="center", va="bottom", fontsize=6.5)
    ax.set_xticks(range(len(windows)), [str(w) for w in windows])
    ax.set_xlabel("CUSUM window (ms)")
    ax.set_ylabel("False alarms per minute")
    ax.set_ylim(0, max(max(v) for v in rates.values()) * 1.2)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, fontsize=7, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout()
    return fig


def main():
    runs = pd.read_csv(INPUT)
    out = utils.OUT / "FPR"
    out.mkdir(parents=True, exist_ok=True)
    (out / "FPR_ramp.tex").write_text(table(runs))
    print(out / "FPR_ramp.tex")
    utils.save(figure(per_min(runs)), "FPR_ramp", out)


if __name__ == "__main__":
    main()
