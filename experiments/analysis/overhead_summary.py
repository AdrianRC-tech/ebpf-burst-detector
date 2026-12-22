"""Summarise BPF-MBD CPU/memory overhead from runs collected with OVERHEAD=1.

Usage: python3 experiments/analysis/overhead_summary.py RUN_DIR [RUN_DIR ...]
Pass the run(s) of ONE condition and window; prints each metric with its unit (mean if several runs).
CPU is % of one core; "mean" is total CPU time / run time, "p99" is over 1 s intervals.
"""
import csv
import json
import os
import statistics
import sys
from pathlib import Path

OUR_PROGS = {"ingress_counter", "flow_counter", "arm_timer", "cusum_test_step"}
CLK_TCK = os.sysconf("SC_CLK_TCK")
# run.sh's GRACE_S: the collector keeps sampling this long after k6 stops. Those samples are
# teardown, not load (daemon CPU jumps there), and with ~1 s samples they alone set the p99.
TEARDOWN_S = 3


def _rows(run):
    """overhead.csv as floats (None for empty cells), minus the last TEARDOWN_S seconds."""
    with open(Path(run) / "overhead.csv") as f:
        rows = [{k: float(v) if v else None for k, v in r.items()} for r in csv.DictReader(f)]
    return [r for r in rows if r["ts"] <= rows[-1]["ts"] - TEARDOWN_S] if rows else rows


def _cpu(rows, cols, to_seconds):
    """(mean %, p99 %) of the summed counters in cols; None if the counters are absent."""
    pts = [(r["ts"], sum(r[c] for c in cols)) for r in rows if all(r[c] is not None for c in cols)]
    if len(pts) < 2:
        return None, None
    pct = [100 * to_seconds(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(pts, pts[1:])]
    mean = 100 * to_seconds(pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0])
    p99 = statistics.quantiles(pct, n=100)[98] if len(pct) > 1 else pct[0]
    return mean, p99


def _ns_per_call(rows, prog):
    pts = [r for r in rows if r[f"{prog}_ns"] is not None]
    if len(pts) < 2 or pts[-1][f"{prog}_cnt"] == pts[0][f"{prog}_cnt"]:
        return None
    return (pts[-1][f"{prog}_ns"] - pts[0][f"{prog}_ns"]) / (pts[-1][f"{prog}_cnt"] - pts[0][f"{prog}_cnt"])


def _bpf_memory(run):
    """(maps MB, programs KB) over our programs and every map they reference."""
    p, m = Path(run) / "progs.json", Path(run) / "maps.json"
    if not p.exists() or not m.exists():
        return None, None
    progs = [x for x in json.loads(p.read_text()) if x.get("name") in OUR_PROGS]
    if not progs:
        return None, None
    ids = {i for x in progs for i in x.get("map_ids", [])}
    maps = sum(x["bytes_memlock"] for x in json.loads(m.read_text()) if x["id"] in ids)
    return maps / 2**20, sum(x["bytes_memlock"] for x in progs) / 2**10


TOTAL_PARTS = ["daemon_utime_ticks", "daemon_stime_ticks", "ingress_ns", "flow_ns", "cusum_ns"]


def _add_total(rows):
    """Cumulative CPU seconds of the whole tool per row (None unless every part is present), so its
    p99 is taken over per-interval sums: the parts' p99s do not add up."""
    for r in rows:
        ok = all(r[c] is not None for c in TOTAL_PARTS)
        r["total_s"] = ((r["daemon_utime_ticks"] + r["daemon_stime_ticks"]) / CLK_TCK
                        + (r["ingress_ns"] + r["flow_ns"] + r["cusum_ns"]) / 1e9) if ok else None


def summarize(run):
    rows = _rows(run)
    _add_total(rows)
    ns = lambda v: v / 1e9
    s = {}
    s["total_cpu_pct"], s["total_cpu_p99"] = _cpu(rows, ["total_s"], lambda v: v)
    s["daemon_cpu_pct"], s["daemon_cpu_p99"] = _cpu(rows, ["daemon_utime_ticks", "daemon_stime_ticks"], lambda v: v / CLK_TCK)
    s["ingress_counter_cpu_pct"], s["ingress_counter_cpu_p99"] = _cpu(rows, ["ingress_ns"], ns)
    s["flow_counter_cpu_pct"], s["flow_counter_cpu_p99"] = _cpu(rows, ["flow_ns"], ns)
    s["cusum_tick_cpu_pct"], s["cusum_tick_cpu_p99"] = _cpu(rows, ["cusum_ns"], ns)
    s["ingress_counter_ns_per_skb"] = _ns_per_call(rows, "ingress")   # skbs, not wire packets (GRO)
    s["flow_counter_ns_per_skb"] = _ns_per_call(rows, "flow")
    s["cusum_ns_per_tick"] = _ns_per_call(rows, "cusum")
    hwm = [r["daemon_hwm_kb"] for r in rows if r["daemon_hwm_kb"] is not None]
    s["daemon_vmhwm_mb"] = max(hwm) / 1024 if hwm else None
    s["bpf_maps_mb"], s["bpf_progs_kb"] = _bpf_memory(run)
    return s


def unit(metric):
    for suffix, u in (("_pct", "% of one core"), ("_p99", "% of one core"), ("_mb", "MiB"),
                      ("_kb", "KiB"), ("_ns_per_skb", "ns"), ("_ns_per_tick", "ns")):
        if metric.endswith(suffix):
            return u
    return ""


def main(runs):
    per_run = [summarize(r) for r in runs]
    print(f"| metric | unit | value (mean of {len(runs)} run{'s' if len(runs) > 1 else ''}) |\n|---|---|---|")
    for k in per_run[0]:
        v = [s[k] for s in per_run if s[k] is not None]
        print(f"| {k} | {unit(k)} | {statistics.mean(v):.3f} |" if v else f"| {k} | {unit(k)} | n/a |")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
