#!/usr/bin/env bash
# Collect one (or --reps N) experiment run(s): detector in the kind node + k6 on the host.
# Usage: [BURSTY_WINDOW_SIZE_MS=300 ...] ./experiments/run.sh experiments/configs/w100.conf --campaign NAME [--reps N] [--score]
set -euo pipefail
cd "$(dirname "$0")/.."

NODE=${NODE:-burst-detection-lab-worker}
GRACE_S=${GRACE_S:-3}      # after k6 ends: > window + drain horizon
SETTLE_BETWEEN_S=${SETTLE_BETWEEN_S:-10}
TAIL_S=${TAIL_S:-0}        # quiescent tail after the last burst; set e.g. 300 with N_BURSTS=0 for the FPR campaign
K6_SCRIPT=${K6_SCRIPT:-loadgen/k6/bursts.js}   # drift.js = burst-free drifting baseline (same SETTLE_S + TAIL_S contract)
OVERHEAD=${OVERHEAD:-0}   # 1 = run experiments/collect_overhead.sh alongside (needs sudo)
SNAPSHOT_INTERVAL=${SNAPSHOT_INTERVAL:-}   # empty = the window (default); e.g. 50ms for overhead-long
SAMPLE_WINDOWS=${SAMPLE_WINDOWS:-0}   # 1 = detector also writes per-window byte samples to windows.csv (offline replay)
BPF_DIR=/sys/fs/bpf/burst-detector

CONF=${1:?usage: $0 <conf> --campaign NAME [--reps N] [--score]}; shift
CAMPAIGN=""; REPS=1; SCORE=0
while [ $# -gt 0 ]; do
  case $1 in
    --campaign) CAMPAIGN=$2; shift 2 ;;
    --reps) REPS=$2; shift 2 ;;
    --score) SCORE=1; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
[ -n "$CAMPAIGN" ] || { echo "--campaign is required" >&2; exit 2; }
if [ "$OVERHEAD" = 1 ]; then
  sudo -v || exit 1
  # Keep the sudo timestamp fresh across long campaigns; exits with this script.
  ( while kill -0 $$ 2>/dev/null; do sudo -n true; sleep 60; done ) &
fi

# Command-line env overrides win over the conf file.
OVERRIDES=""
for v in WINDOW BASELINE_RATE BURSTY_WINDOW_RPS BURSTY_WINDOW_SIZE_MS N_BURSTS N_STEPS GAP_S SETTLE_S TARGET; do
  if [ -n "${!v+x}" ]; then OVERRIDES+="$v=${!v}"$'\n'; fi
done
# shellcheck disable=SC1090
source "$CONF"
while IFS='=' read -r k v; do [ -n "$k" ] && printf -v "$k" %s "$v"; done <<<"$OVERRIDES"
N_STEPS=${N_STEPS:-1}   # >1 = stepped bursts (bursts.js); confs don't set it
SNAPSHOT_INTERVAL=${SNAPSHOT_INTERVAL:-$WINDOW}

WINDOW_MS=${WINDOW%ms}
PEAK=$((BASELINE_RATE + BURSTY_WINDOW_RPS))
CONFIG_ID="w${WINDOW_MS}_bl${BASELINE_RATE}_p${PEAK}_b${BURSTY_WINDOW_SIZE_MS}"
if [ "$N_STEPS" -gt 1 ]; then CONFIG_ID+="_s$N_STEPS"; fi   # flat-burst dirs keep their names
CONFIG_DIR=tmp/runs/$CAMPAIGN/$CONFIG_ID

nx() { docker exec "$NODE" "$@"; }

cleanup() {
  # Safety net: the daemon already unpins on clean exit. Separate argv execs, never `sh -c`
  # (pkill -f inside a shell whose cmdline contains the pattern would kill that shell).
  if nx pgrep -f /burst-detector >/dev/null 2>&1; then
    nx pkill -f /burst-detector >/dev/null 2>&1 || true
    for _ in $(seq 50); do nx pgrep -f /burst-detector >/dev/null 2>&1 || break; sleep 0.2; done
    nx pkill -KILL -f /burst-detector >/dev/null 2>&1 || true
  fi
  nx rm -rf "$BPF_DIR" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM   # exit (EXIT trap still cleans up); a bare INT trap resumes the script

one_run() {
  local n=1
  while [ -e "$CONFIG_DIR/$(printf rep%02d "$n")" ]; do n=$((n + 1)); done
  local rep; rep=$(printf rep%02d "$n")
  RUN=$CONFIG_DIR/$rep
  mkdir -p "$RUN"
  cleanup   # no stale daemon / pinned maps from a previous run

  {
    for v in WINDOW BASELINE_RATE BURSTY_WINDOW_RPS BURSTY_WINDOW_SIZE_MS N_BURSTS N_STEPS GAP_S SETTLE_S TAIL_S TARGET K6_SCRIPT OVERHEAD SNAPSHOT_INTERVAL; do
      echo "$v=${!v}"
    done
    echo "CAMPAIGN=$CAMPAIGN"; echo "CONFIG_ID=$CONFIG_ID"; echo "CONF=$CONF"
    echo "START_TIME=$(date -u +%FT%TZ)"
  } >"$RUN/meta.env"

  # Load first, detector second: the detector learns its baseline online (30-window setup), so it
  # must start on steady baseline traffic. SETTLE_S is a flat baseline (startRate = BASELINE_RATE)
  # and must cover daemon startup + 30 windows before the first burst.
  ( k6 run "$K6_SCRIPT" \
    -e N_BURSTS="$N_BURSTS" -e GAP_S="$GAP_S" -e BURSTY_WINDOW_SIZE_MS="$BURSTY_WINDOW_SIZE_MS" \
    -e TAIL_S="$TAIL_S" -e BASELINE_RATE="$BASELINE_RATE" -e SETTLE_S="$SETTLE_S" \
    -e BURSTY_WINDOW_RPS="$BURSTY_WINDOW_RPS" -e TARGET="$TARGET" -e N_STEPS="$N_STEPS" \
    ${PRE_ALLOC_VUS:+-e PRE_ALLOC_VUS="$PRE_ALLOC_VUS"} ${MAX_VUS:+-e MAX_VUS="$MAX_VUS"} \
    2>&1 | tee "$RUN/k6.log" >&2 ) &
  local k6_pid=$!
  # scenario_start is logged on the first iteration, i.e. once traffic is actually flowing.
  for _ in $(seq 200); do grep -q scenario_start "$RUN/k6.log" 2>/dev/null && break; sleep 0.05; done
  grep -q scenario_start "$RUN/k6.log" || { echo "k6 did not start" >&2; kill "$k6_pid"; exit 1; }

  local node_run="/tmp/ebpf-burst-detector/runs/$CAMPAIGN/$CONFIG_ID/$rep"
  local sample_args=()
  if [ "$SAMPLE_WINDOWS" = 1 ]; then sample_args=(-sample-windows -sample-csv "$node_run/windows.csv"); fi
  docker exec -d "$NODE" /usr/local/bin/burst-detector -window "$WINDOW" \
    -snapshot-interval "$SNAPSHOT_INTERVAL" "${sample_args[@]}" \
    -attribution-out "$node_run/attribution.ndjson"
  # Created empty at startup, so wait for existence, not content.
  for _ in $(seq 100); do [ -e "$RUN/attribution.ndjson" ] && break; sleep 0.05; done
  [ -e "$RUN/attribution.ndjson" ] || { echo "detector did not create attribution.ndjson" >&2; kill "$k6_pid"; exit 1; }
  echo "DETECTOR_ARMED_UTC=$(date -u +%FT%T.%NZ)" >>"$RUN/meta.env"
  local ov_pid=""
  if [ "$OVERHEAD" = 1 ]; then sudo experiments/collect_overhead.sh "$RUN" & ov_pid=$!; fi

  wait "$k6_pid"

  sleep "$GRACE_S"
  # Stop the collector before cleanup kills the daemon, so the last sample still sees it.
  if [ -n "$ov_pid" ]; then touch "$RUN/overhead.stop"; wait "$ov_pid" || true; fi
  cleanup
  if [ "$SCORE" = 1 ]; then python3 experiments/analysis/score_run.py "$RUN"; fi
  echo "$RUN"
}

for i in $(seq "$REPS"); do
  one_run
  if [ "$i" -lt "$REPS" ]; then sleep "$SETTLE_BETWEEN_S"; fi
done
