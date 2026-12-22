"""Appendix: CPU/memory overhead of the detector.

    python plots/overhead.py  ->  figures/overhead/
        daemon_sampling_{CPU,RSS}.{svg,pdf}  overhead-long-sampling (window 25 ms): daemon CPU (10 s means) / RSS
                                     (30 s rolling mean) vs time, one line per snapshot interval
        overhead_costs.tex           per-call cost of each BPF program, per window (overhead-stable/-burst)
        overhead_sampling.tex        CPU per part once the map is full + daemon peak RSS, per snapshot interval
Needs \\usepackage{booktabs}.

Input: data/overhead/{summary,timeseries}.csv, rebuilt from tmp/runs/overhead-*/ (with
experiments/analysis/overhead_summary.py) whenever those raw runs are present.
"""
import csv
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

import utils

sys.path.insert(0, str(utils.ROOT / "experiments" / "analysis"))
import overhead_summary as osum  # noqa: E402

RUNS = utils.ROOT / "tmp" / "runs"
DATA = utils.DATA / "overhead"
OUT = utils.OUT / "overhead"
CAMPAIGNS = {"overhead-stable": "stable", "overhead-burst": "burst", "overhead-long-sampling": "sampling"}
# Dataviz reference palette slots 1-4, fixed order; 100 ms is a dark red (magenta read too close to orange).
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#a4161a"]
SMOOTH_S = 10  # daemon CPU in the time series: mean over 10 s intervals (1 s samples are noisy)
MAP_FULL_S = 13 * 60  # ponytail: flow_stats stops growing by ~13 min at 2500 rps; derive it if the load changes
SATURATED_PCT = 90  # daemon CPU this close to one core = poller saturated (snapshot cost >= interval)


def _healthy(run):
    """False if k6 dropped iterations: the cluster could not sustain the load (e.g. overhead-long rep01,
    reservation crash-looping), so traffic and flow churn are not the nominal ones."""
    log = (run / "k6.log").read_text(errors="replace")
    return not any(l.split()[:1] == ["dropped_iters"] and l.split()[1] != "0" for l in map(str.strip, log.splitlines()))


def _meta(run):
    return dict(l.strip().split("=", 1) for l in open(run / "meta.env") if "=" in l)


def export():
    """Rebuild data/overhead/*.csv from the raw runs; no-op without tmp/runs."""
    runs = [(c, r) for c in CAMPAIGNS for r in sorted(RUNS.glob(f"{c}/w*/rep*")) if (r / "overhead.csv").exists()]
    if not runs:
        return
    for c, r in [x for x in runs if not _healthy(x[1])]:
        print(f"skipping {r}: k6 dropped iterations", file=sys.stderr)
    runs = [x for x in runs if _healthy(x[1])]
    summary, series = [], []
    for c, r in runs:
        m = _meta(r)
        key = {"scenario": CAMPAIGNS[c], "window_ms": int(m["WINDOW"].removesuffix("ms")),
               "snapshot_ms": int(m.get("SNAPSHOT_INTERVAL", m["WINDOW"]).removesuffix("ms")), "rep": r.name}
        rows = osum._rows(r)
        t0 = rows[0]["ts"]
        # Steady state once flow_stats is full (None for runs shorter than MAP_FULL_S).
        full = [x for x in rows if x["ts"] - t0 > MAP_FULL_S]
        ns = lambda v: v / 1e9
        steady = {"daemon_cpu_full": osum._cpu(full, ["daemon_utime_ticks", "daemon_stime_ticks"], lambda v: v / osum.CLK_TCK)[0],
                  "flow_counter_cpu_full": osum._cpu(full, ["flow_ns"], ns)[0],
                  "ingress_counter_cpu_full": osum._cpu(full, ["ingress_ns"], ns)[0],
                  "cusum_tick_cpu_full": osum._cpu(full, ["cusum_ns"], ns)[0]}
        summary.append({**key, **osum.summarize(r), **steady})
        tick = lambda x: (x["daemon_utime_ticks"] + x["daemon_stime_ticks"]) / osum.CLK_TCK
        prev = rows[0]
        for x in rows[1:]:
            pt = {**key, "t_s": round(x["ts"] - t0, 3), "rss_mb": x["daemon_rss_kb"] / 1024,
                  "flow_entries": x.get("flow_entries"), "daemon_cpu_pct": None, "daemon_user_pct": None,
                  "daemon_sys_pct": None, "flow_ns_per_skb": None}
            if x["ts"] - prev["ts"] >= SMOOTH_S:  # a shorter last interval is too noisy
                dt = x["ts"] - prev["ts"]
                pt["daemon_cpu_pct"] = 100 * (tick(x) - tick(prev)) / dt
                pt["daemon_user_pct"] = 100 * (x["daemon_utime_ticks"] - prev["daemon_utime_ticks"]) / osum.CLK_TCK / dt
                pt["daemon_sys_pct"] = 100 * (x["daemon_stime_ticks"] - prev["daemon_stime_ticks"]) / osum.CLK_TCK / dt
                if x["flow_cnt"] > prev["flow_cnt"]:
                    pt["flow_ns_per_skb"] = (x["flow_ns"] - prev["flow_ns"]) / (x["flow_cnt"] - prev["flow_cnt"])
                prev = x
            series.append(pt)
    DATA.mkdir(parents=True, exist_ok=True)
    for name, rows in (("summary", summary), ("timeseries", series)):
        with open(DATA / f"{name}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def _color(w):
    """Colour follows the window, never its position in a panel."""
    return SERIES[[5, 10, 25, 50, 100].index(w)]


RSS_SMOOTH_S = 30  # RSS is sampled at 1 Hz and swings with every GC cycle: plot a 30 s rolling mean


def daemon_sampling(t, metric):
    """overhead-long-sampling (window 25 ms): one line per snapshot interval over time.
    metric "CPU": daemon CPU (10 s means); "RSS": daemon RSS (30 s rolling mean)."""
    utils.apply()
    d = t[t.scenario == "sampling"]
    fig, ax = plt.subplots(figsize=utils.PAPER_FIGSIZE)
    for sn, ds in d.groupby("snapshot_ms"):
        if metric == "CPU":
            p = ds[ds.daemon_cpu_pct.notna()]
            x, y = p.t_s, p.daemon_cpu_pct
        else:
            x, y = ds.t_s, ds.rss_mb.rolling(RSS_SMOOTH_S, min_periods=1).mean()
        ax.plot(x / 60, y, color=_color(sn), lw=1.5, label=str(sn))
    ax.set_ylabel("Daemon CPU (% of a core)" if metric == "CPU" else "Daemon RSS (MiB)")
    ax.set_xlabel("Time (min)")
    ax.set_ylim(bottom=0)
    if metric == "CPU":  # one legend for the pair: the RSS figure uses the same colours
        ax.legend(title="snapshot (ms)", loc="upper left", fontsize=6.5, title_fontsize=7,
                  frameon=True, fancybox=False, edgecolor="0.6", framealpha=1, ncol=2, handlelength=1.2, columnspacing=0.8)
        ax.set_ylim(top=ax.get_ylim()[1] * 1.15)  # headroom so the box clears the 5 ms line
    fig.tight_layout()
    return fig


def _num(v, fmt):
    return "--" if pd.isna(v) else format(v, fmt)


def cost_table(s):
    """BPF cost per call, pooled over stable and burst runs (they do not depend on load shape). Short runs, so
    flow_stats is far from full: flow_counter rises ~30 % once the LRU map is full (eviction path)."""
    g = s.groupby("window_ms").mean(numeric_only=True)
    lines = [r"\begin{tabular}{rrrr}", r"\toprule",
             r" & \multicolumn{3}{c}{BPF cost per call (ns)} \\", r"\cmidrule(lr){2-4}",
             r"Window (ms) & ingress\_counter/skb & flow\_counter/skb & CUSUM/tick \\", r"\midrule"]
    for w, r in g.iterrows():
        cells = [_num(r.ingress_counter_ns_per_skb, ".0f"), _num(r.flow_counter_ns_per_skb, ".0f"), _num(r.cusum_ns_per_tick, ".0f")]
        lines.append(f"{w} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}",
              f"% BPF memory (constant in every run): maps {s.bpf_maps_mb.mean():.1f} MiB, programs {s.bpf_progs_kb.mean():.0f} KiB"]
    return "\n".join(lines) + "\n"


def sampling_table(s):
    """overhead-long-sampling (window 25 ms): CPU per part once flow_stats is full, and daemon peak RSS,
    per snapshot interval."""
    g = s[s.scenario == "sampling"].groupby("snapshot_ms").mean(numeric_only=True)
    parts = ["daemon_cpu_full", "flow_counter_cpu_full", "ingress_counter_cpu_full", "cusum_tick_cpu_full"]
    lines = [r"\begin{tabular}{rrrrrrr}", r"\toprule",
             r" & \multicolumn{5}{c}{CPU once the flow map is full (\% of one core)} & \multicolumn{1}{c}{Daemon} \\", r"\cmidrule(lr){2-6}\cmidrule(lr){7-7}",
             r"Snapshot (ms) & daemon & flow\_counter & ingress\_counter & CUSUM & total & peak RSS (MiB) \\",
             r"\midrule"]
    saturated = False
    for sn, r in g.iterrows():
        mark = r"$^{\dagger}$" if r.daemon_cpu_full >= SATURATED_PCT else ""
        saturated |= bool(mark)
        lines.append(f"{sn}{mark} & {r.daemon_cpu_full:.1f} & {r.flow_counter_cpu_full:.2f} & {r.ingress_counter_cpu_full:.2f} & "
                     f"{r.cusum_tick_cpu_full:.3f} & {sum(r[p] for p in parts):.1f} & {r.daemon_vmhwm_mb:.0f} \\\\")
    lines += [r"\bottomrule"]
    if saturated:
        lines.append(r"\multicolumn{7}{l}{\footnotesize $^{\dagger}$Poller saturated: snapshot cost $\geq$ interval.} \\")
    lines += [r"\end{tabular}",
              f"% window 25 ms, 2500 rps, after {MAP_FULL_S // 60} min; BPF maps add {g.bpf_maps_mb.mean():.1f} MiB in every row"]
    return "\n".join(lines) + "\n"


def main():
    export()
    s = pd.read_csv(DATA / "summary.csv")
    t = pd.read_csv(DATA / "timeseries.csv")
    for metric in ("CPU", "RSS"):
        utils.save(daemon_sampling(t, metric), f"daemon_sampling_{metric}", OUT)
    for name, text in (("overhead_costs", cost_table(s[s.scenario.isin(["stable", "burst"])])),
                       ("overhead_sampling", sampling_table(s))):
        (OUT / f"{name}.tex").write_text(text)
        print(OUT / f"{name}.tex")


if __name__ == "__main__":
    main()
