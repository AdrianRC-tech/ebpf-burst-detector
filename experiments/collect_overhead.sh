#!/usr/bin/env bash
# Collect BPF-MBD CPU/memory overhead for one run into <run_dir>. Run as root on the host
# (bpftool, sysctl). run.sh starts it when OVERHEAD=1 and stops it by touching
# <run_dir>/overhead.stop. Summarise with experiments/analysis/overhead_summary.py.
#
#   overhead.csv     1 Hz: daemon utime/stime/RSS/VmHWM; cumulative run_time_ns/run_cnt of the
#                    data-path programs (kernel.bpf_stats_enabled) and of cusum_tick (its own
#                    cusum_prof map: bpf_timer callbacks bypass bpf_stats, so bpftop shows ~0)
#                    flow_entries: flow_stats occupancy, every 10th sample only (a full
#                    per-CPU dump through jq is heavy; empty in the other rows)
#   progs.json       bpftool prog show (memlock, xlated/jited bytes, map_ids)
#   maps.json        bpftool map show  (memlock)
set -u
RUN=${1:?usage: $0 <run_dir>}

pid=$(pgrep -f '^/usr/local/bin/burst-detector' | head -1)
[ -n "$pid" ] || { echo "burst-detector daemon not running" >&2; exit 1; }

old_stats=$(sysctl -n kernel.bpf_stats_enabled)
sysctl -qw kernel.bpf_stats_enabled=1
# Restore on any exit, and hand the files back to the user who ran sudo.
trap 'sysctl -qw kernel.bpf_stats_enabled="$old_stats";
      [ -n "${SUDO_UID:-}" ] && chown "$SUDO_UID:$SUDO_GID" "$RUN"/overhead.csv "$RUN"/*.json 2>/dev/null' EXIT

# Memory is preallocated, so one snapshot is exact.
bpftool -j prog show >"$RUN/progs.json"
bpftool -j map show >"$RUN/maps.json"

# Sums over every loaded instance with that name (the daemon loads each once today).
prog_q='def p(n): map(select(.name==n)) | if length == 0 then [null, null]
          else [(map(.run_time_ns) | add), (map(.run_cnt) | add)] end;
        [p("ingress_counter"), p("flow_counter")] | flatten | map(. // "") | @csv'
# With BTF, bpftool puts the decoded struct under .formatted.
prof_q='.[0] | (.formatted.value // .value) | [.run_time_ns, .run_cnt] | map(. // "") | @csv'
echo "ts,daemon_utime_ticks,daemon_stime_ticks,daemon_rss_kb,daemon_hwm_kb,ingress_ns,ingress_cnt,flow_ns,flow_cnt,cusum_ns,cusum_cnt,flow_entries" >"$RUN/overhead.csv"
n=0
while [ ! -e "$RUN/overhead.stop" ] && [ -r "/proc/$pid/stat" ]; do
  read -r ut st < <(awk '{print $14, $15}' "/proc/$pid/stat")   # comm has no spaces
  rss=$(awk '/^VmRSS/{print $2}' "/proc/$pid/status")
  hwm=$(awk '/^VmHWM/{print $2}' "/proc/$pid/status")
  progs=$(bpftool -j prog show | jq -r "$prog_q")
  prof=$(bpftool -j map dump name cusum_prof 2>/dev/null | jq -r "$prof_q" 2>/dev/null) #profiling of cusum_tick, need to add it inside cusum_detector bpf program if needed
  fs=""; (( n++ % 10 == 0 )) && fs=$(bpftool -j map dump name flow_stats 2>/dev/null | jq length 2>/dev/null)
  echo "$(date +%s.%N),$ut,$st,$rss,$hwm,$progs,${prof:-,},$fs" >>"$RUN/overhead.csv"
  sleep 1
done
