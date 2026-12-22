#!/usr/bin/env bash
# Burst-free FP campaign under a slow linear drift (drift.js DRIFT_MODE=ramp):
#   2500 -> 3000 rps linearly over 5 min, then back to 2500 over 5 min (+ SETTLE_S flat start).
# Slope ~1.7 rps/s: EWMA lag = slope*tau ~ 50 rps (tau=30 s) << sigma, so the online baseline
# should absorb it. SAMPLE_WINDOWS=1 keeps windows.csv per run, to replay the same traffic offline
# through a static mu/sigma taken from the first 300 windows. 2 reps per window, run sequentially (~1 h 50 min).
set -u
cd "$(dirname "$0")/.."

DURATION_S=${DURATION_S:-600}
REPS=${REPS:-2}

for w in 5 10 25 50 100; do
  echo "=== drift-ramp window=${w}ms duration=${DURATION_S}s ==="
  # DRIFT_MODE / DRIFT_PEAK_RATE reach k6 via the environment (k6 run includes system env vars).
  SAMPLE_WINDOWS=1 K6_SCRIPT=loadgen/k6/drift.js DRIFT_MODE=ramp DRIFT_PEAK_RATE=3000 \
    N_BURSTS=0 BURSTY_WINDOW_RPS=0 BURSTY_WINDOW_SIZE_MS=0 BASELINE_RATE=2500 \
    TAIL_S=$DURATION_S \
    ./experiments/run.sh "experiments/configs/w${w}.conf" \
      --campaign drift-baseline-ramp --reps "$REPS" --score \
    || echo "!!! FAILED drift-ramp w=${w}" >&2
done
