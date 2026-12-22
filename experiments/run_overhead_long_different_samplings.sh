#!/usr/bin/env bash
# Long-run daemon overhead vs flow snapshot interval: the window is fixed at 25 ms (it does not
# affect daemon cost, see overhead-long), only SNAPSHOT_INTERVAL changes. Stable 2500 rps for
# TAIL_S=1800 s so flow_stats ramps up and plateaus (~7k entries by ~15 min). Ring retention stays
# at the 3 s default, so ring depth = 3 s / interval (600 / 120 / 30 slots).
# 5 ms may saturate a core once flow_stats fills: the poll ticker then drops ticks, so the achieved
# poll rate falls below 1/5 ms and daemon CPU flattens near 100 %.
#   -> tmp/runs/overhead-long-sampling/w25_bl2500_p2500_b0/rep*  (one rep per interval, in loop order;
#      SNAPSHOT_INTERVAL in meta.env tells them apart; ~31 min each, ~95 min total)
# Plot: python plots/overhead.py  (-> figures/overhead/daemon_sampling.{svg,pdf})
set -u
cd "$(dirname "$0")/.."

sudo -v || exit 1   # prompt once, up front; each run.sh keeps the timestamp fresh

for s in 5 25 100; do
  echo "=== long stable window=25ms snapshot=${s}ms ==="
  OVERHEAD=1 SNAPSHOT_INTERVAL=${s}ms BASELINE_RATE=2500 N_BURSTS=0 BURSTY_WINDOW_RPS=0 BURSTY_WINDOW_SIZE_MS=0 TAIL_S=1800 \
    ./experiments/run.sh experiments/configs/w25.conf --campaign overhead-long-sampling \
    || echo "!!! FAILED long snapshot=${s}ms" >&2
  sleep 10
done
