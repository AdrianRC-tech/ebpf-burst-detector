#!/usr/bin/env bash
# CPU/memory overhead campaign: per window, one stable run and one bursty run, both with the
# overhead collector (OVERHEAD=1, asks for sudo once). Same load for every window, so the
# window is the only variable:
#   stable : constant 2500 rps for TAIL_S=120 s          -> tmp/runs/overhead-stable/
#   burst  : 2500 rps + 5 bursts of +2500 rps, 200 ms each, 1 s apart -> tmp/runs/overhead-burst/
# Summarise per run: python3 experiments/analysis/overhead_summary.py tmp/runs/overhead-*/w<ms>_*/rep*
set -u
cd "$(dirname "$0")/.."

sudo -v || exit 1   # prompt once, up front; each run.sh keeps the timestamp fresh

for w in 5 10 25 50 100; do
  echo "=== stable window=${w}ms ==="
  OVERHEAD=1 BASELINE_RATE=2500 N_BURSTS=0 BURSTY_WINDOW_RPS=0 BURSTY_WINDOW_SIZE_MS=0 TAIL_S=120 \
    ./experiments/run.sh "experiments/configs/w${w}.conf" --campaign overhead-stable \
    || echo "!!! FAILED stable w=${w}" >&2
  sleep 10

  echo "=== burst window=${w}ms ==="
  OVERHEAD=1 BASELINE_RATE=2500 N_BURSTS=5 GAP_S=1 BURSTY_WINDOW_RPS=2500 BURSTY_WINDOW_SIZE_MS=200 TAIL_S=0 \
    ./experiments/run.sh "experiments/configs/w${w}.conf" --campaign overhead-burst \
    || echo "!!! FAILED burst w=${w}" >&2
  sleep 10
done
