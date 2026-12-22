# plots/

One script per scenario figure set. Each reads its CSVs from `../data/` and writes SVG + PDF into its own folder under `../figures/`.
Works from any directory; deterministic (re-runs give identical files).

```
pip install -r plots/requirements.txt
python plots/detection_latency.py   # figures/detection_latency/: one per window + medians.tex (needs booktabs)
python plots/detection_fidelity_heatmaps.py  # figures/detection_fidelity_heatmaps/: one heatmap per metric (IoU, Coverage, Precision), averaged over detected bursts only; cells where some bursts were missed show d=<number of detected bursts>
python plots/detection_fidelity_per_burst.py       # figures/detection_fidelity_per_burst/: every detected piece per burst (split bursts marked), one per window and burst length
python plots/TPR.py                 # figures/TPR/: one per window + TPR_heatmap (all windows)
python plots/shortly_gapped_burst_resolution_heatmaps.py  # figures/shortly_gapped_burst_resolution_heatmaps/: one heatmap per gap (50/100/250/400 ms)
python plots/staircase_detection.py  # figures/staircase_detection/: change-point step bars, ΔIoU heatmap, IoU staircase/flat .tex
python plots/FPR.py                 # figures/FPR/: false alarms/min per window, flat 2500 rps (data/flat-baseline)
python plots/FPR_ramp.py            # figures/FPR/FPR_ramp.{tex,svg,pdf}: per-rep alarm counts + alarms/min bars on the linear ramp, detector vs static baseline (data/drift-baseline-ramp/static_replay.csv, from experiments/analysis/replay_static_baseline.py)
python plots/FPR_ramp_trace.py      # figures/FPR/FPR_ramp_trace_w<ms>.{svg,pdf}: one ramp run over time, learned vs static mu + alarm onsets (data/drift-baseline-ramp/trace_w<ms>_rep01.csv, from replay_static_baseline.py --trace)
python plots/overhead.py            # figures/overhead/: daemon CPU/RSS over time per snapshot interval + overhead_costs.tex (data/overhead, rebuilt from tmp/runs/overhead-* when present)
```

`utils.py` holds the shared style, nested burst-length axis and `with_precision`.

## Input
`data/<campaign>/results.csv`: one row per burst; `runs.csv`: one row per run. Rows are self-describing:
`campaign, config_id, cusum_window_size, baseline_rps, peak_rps, burst_window_size, rep, burst_idx` (results only),
then the scored columns (`detected`, `onset_latency_ms`, `drain_latency_ms`, `real_len_ms`, `det_len_ms`, `coverage_pct`, `iou_pct`, `n_pieces`, `pieces`, ...).
IoU/coverage/`det_len_ms` are over the union of a burst's pieces (see `experiments/README.md`).
`runs.csv` adds `fp_events`, `duration_s` and the false detections by cause (`n_split`, `n_early`, `n_outside`). Empty latency/IoU cells are missed bursts. Latencies are signed
(negative = fired before the nominal ground-truth edge). Burst campaigns hold the 2500/5000 rps shape only.

The CSVs were produced once from the raw runs (`tmp/runs`, not shipped) with
`python -m experiments.analysis.export_plot_data` (repo root); readers never need it.
