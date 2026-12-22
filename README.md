# BPF-MBD

BPF-MBD detects **sub-second traffic bursts** on a Kubernetes node and tells you **which flows carried them**. It is a single Go daemon (`burst-detector`) that loads a set of eBPF programs, for clusters running the Cilium netkit datapath.

- **Detection.** The node's pod ingress bytes are checked every window (100 ms by default, tunable down with '-window' parameter). A two-sided CUSUM running entirely in the kernel reports when a burst starts (*onset*) and when it ends (*drain*). The traffic baseline (mean and stdev) is learned online, so there is no calibration step.
- **Characterization.** For each burst, the daemon writes one JSON record listing the flows (5-tuples) that moved the most bytes, labelled with K8S service names leveraging labels extracted via Cilium identities.

BPF-MBD only observes: it never drops or modifies packets. It does not measure egress or traffic to the node itself, and it attributes bytes to connections (flows), not to individual L7 requests.

## How it works

![BPF-MBD architecture](docs/diagrams/BPF-MBD-architecture.png)

1. **Measurement.** Two chained eBPF programs on every pod's netkit network device count ingress bytes, node-wide and per flow. Pods are discovered automatically as they come and go. ([diagram](docs/diagrams/BPF-MBD-measurement.png))
2. **Detection.** A kernel timer computes the bytes received in each window and compares them with the learned mean (μ) and standard deviation (σ). The first 30 windows only learn the baseline; detection starts after that. ([diagram](docs/diagrams/BPF-MBD-detection.png))
3. **Characterization.** The daemon keeps a short history of per-flow counters. When a burst drains, it subtracts the snapshots around the burst and ranks the flows by bytes. ([diagram](docs/diagrams/BPF-MBD-characterization.png))

## Requirements

| Tool | Version | Why |
|---|---|---|
| Linux kernel | ≥ 6.8, with BTF | Cilium netkit datapath |
| Cilium | netkit datapath mode, BPF host-routing | see [`cilium-values.yaml`](cilium-values.yaml) |
| Go | ≥ 1.26.2 | version set in `go.mod` |
| clang | ≥ 12 | compiles the eBPF programs |
| LLVM 18 | `llvm-strip-18` in `PATH` | called by name in `cmd/burst-detector/gen.go` |
| bpftool | recent | generates `vmlinux.h` |
| docker, kind, kubectl, helm, cilium CLI | recent | local test cluster |
| k6 | v2.2.0 tested | only to run the experiments |

The main eBPF features used are all covered by the 6.8 floor: tcx (≥ 6.6), `bpf_loop` (≥ 5.17), `bpf_timer` (≥ 5.15), BPF ring buffer (≥ 5.8) and `LRU_PERCPU_HASH` (≥ 4.10).

## Build

```bash
# Once per checkout, and again after a kernel upgrade
bpftool btf dump file /sys/kernel/btf/vmlinux format c > ebpf/headers/vmlinux.h

./build.sh        # compiles the eBPF programs and the daemon into bin/burst-detector
```

## Quick start

**1. Create the cluster.** `kind-config.yaml` mounts the repo's `tmp/` directory into the worker nodes using an absolute path: change both `hostPath` entries to match your checkout first.

```bash
mkdir -p tmp
./cluster-setup.sh       # 3-node kind cluster with Cilium in netkit mode
```

**2. Deploy a workload.** Any application will do; deploy the one you want to monitor and note its namespace.

**3. Run the daemon.** It has to run inside a kind node, because that is where the pods' network devices live. It covers that node only, so run one per node you want to monitor.

```bash
./copy-binaries.sh       # copies bin/burst-detector to both workers

docker exec -it burst-detection-lab-worker burst-detector \
    -namespaces default \
    -window 100ms \
    -attribution-out /tmp/ebpf-burst-detector/attribution.ndjson
```

Start it under normal traffic, since it learns the baseline from what it sees first. `burst detector armed` in the log marks the start of the 30-window learning phase (3 s at 100 ms). Stop it with Ctrl-C, which detaches every program.

**4. Send traffic bursts** to your application with any load generator, then read the records in `tmp/attribution.ndjson` on the host.

## Parameters

Parameters are fixed at startup; restart the daemon to change them. `burst-detector -h` lists them all.

### Detection

| Flag | Default | Meaning |
|---|---|---|
| `-window` | `100ms` | Window size: how often traffic is measured and tested. Smaller windows react faster and catch shorter bursts, but see noisier traffic. |
| `-h-slack-mult` | `6` | *h* factor for the **end** of a burst. See below. |
| `-namespaces` | `default` | Comma-separated Kubernetes namespaces to monitor. |
| `-cilium-socket` | `/var/run/cilium/cilium.sock` | Cilium agent socket, used to look up pod namespaces and service names. |

#### The k and h factors

In a CUSUM, *k* (slack) is how far traffic must deviate before it counts as evidence, and *h* (threshold) is how much evidence triggers an event.

| | k | h | Configurable |
|---|---|---|---|
| **Onset** | 1 × σ | 6 × σ | Constants `k_sigma_mult` and `h_sigma_mult` in [`ebpf/cusum_detector.bpf.c`](ebpf/cusum_detector.bpf.c). Integers; rebuild after editing. |
| **Drain** | half the burst's height above μ, taken from the window that triggered the onset | `h-slack-mult` × k | *h* with `-h-slack-mult`; *k* is computed for each burst. |

- Raising the onset factors gives fewer false alarms but misses smaller bursts and reacts later.
- `-h-slack-mult` is roughly the number of windows traffic must stay back at baseline before the burst is declared over. Raise it if one burst is being split into several; lower it to separate bursts that are close together. Use at least 1.

A burst that lasts longer than max(10 s, 300 windows) is treated as the new normal: the daemon ends it with `reason: timeout` and learns the baseline again.

### Characterization

Characterization is **off unless `-attribution-out` is set**; the other flags in this table have no effect without it.

| Flag | Default | Meaning |
|---|---|---|
| `-attribution-out` | *(off)* | File for the burst records. Overwritten at startup. |
| `-snapshot-interval` | same as `-window`, at least `50ms` | How often the per-flow counters are saved. Each edge of the attributed interval can be off by up to one snapshot. Explicit values below 50 ms are accepted, but cost more CPU and memory. |
| `-ring-retention` | `3s` | How much snapshot history is kept. **Set it above your longest expected burst**, plus the time to detect its end: longer bursts produce a partial record marked `unpaired`. |
| `-top-n` | `25` | Maximum flows listed per record. |

Memory grows with `ring-retention / snapshot-interval` × number of active flows.

### Extra output

| Flag | Default | Meaning |
|---|---|---|
| `-event-csv` | *(off)* | Write onset/drain events to this CSV file *instead of* the log. |
| `-sample-windows` | `false` | Also output the bytes counted in every window, for offline analysis. |
| `-sample-csv` | stderr | File for the `-sample-windows` output. |

### Example: short bursts

```bash
docker exec -it burst-detection-lab-worker burst-detector \
    -window 10ms \
    -h-slack-mult 6 \
    -snapshot-interval 10ms \
    -ring-retention 2s \
    -attribution-out /tmp/ebpf-burst-detector/attribution.ndjson
```

## Output

### Events

The daemon logs JSON to stderr, with one `burst_event` line per onset and per drain:

| Field | Meaning |
|---|---|
| `type` | `onset` or `drain` |
| `reason` | `threshold`, or `timeout` for a forced drain |
| `change_point_utc`, `change_point_ns` | Estimated time the traffic actually changed, which is earlier than the moment it was detected |
| `mu`, `sigma` | Learned baseline, in bytes per window |
| `window_bytes` | Bytes in the window that triggered the event |
| `cusum_value` | CUSUM value when the threshold was crossed |

### Burst records

`-attribution-out` writes one JSON line per burst when it drains. This one is from a run with a 10 ms window, cut to the top two flows:

```json
{
  "onset_change_point_utc": "12:33:00.364454844",
  "drain_change_point_utc": "12:33:00.874592577",
  "total_bytes": 38618350,
  "flows": 87,
  "truncated": false,
  "unpaired": false,
  "baseline_mu": 384264,
  "baseline_sigma": 94984,
  "evicted_flows": 0,
  "timestamp_snapshots_used": {"start_utc": "12:33:00.354355825", "end_utc": "12:33:00.884438258"},
  "contributors": [
    {"src": "10.0.1.150:8084", "dst": "10.0.1.168:46286", "proto": "tcp",
     "src_service": "default/rate", "dst_service": "default/search",
     "bytes": 9484324, "skbs": 2537, "bytes_per_skb": 3738.401261332282},
    {"src": "10.0.0.50:11211", "dst": "10.0.1.150:37804", "proto": "tcp",
     "src_service": "default/memcached-rate", "dst_service": "default/rate",
     "bytes": 5042217, "skbs": 192, "bytes_per_skb": 26261.546875}
  ]
}
```

- `contributors` is sorted by bytes. A flow's share of the burst is `bytes / total_bytes`: here `rate → search` carried about 25%. This includes the flow's normal traffic, so it shows who carried the burst, not who changed the most.
- `total_bytes` and `flows` cover every IPv4 flow seen, not only the ones listed.
- `src_service` and `dst_service` are omitted when Cilium cannot resolve the address.
- `truncated: true`: the start of the burst was no longer in the snapshot history.
- `unpaired: true`: the burst had not drained within `-ring-retention`, so the record is partial.
- `evicted_flows`: flows dropped from the 8192-entry flow table during the burst. Above zero, some bytes may be missing.
- `skbs` counts kernel buffers, not packets on the wire, because the kernel merges packets before they are counted.

## Development

```bash
go test ./...                              # eBPF tests are skipped without CAP_BPF
sudo go test ./cmd/burst-detector/ -v      # includes the eBPF tests
```

Re-run `./build.sh` after changing anything in `ebpf/`.

| Path | Contents |
|---|---|
| `ebpf/` | eBPF programs: byte counter, flow counter, CUSUM detector |
| `cmd/burst-detector/` | The daemon |
| `cmd/baseline-stats/` | Offline statistics from `-sample-windows` output |
| [`experiments/`](experiments/README.md) | Experiment runner and scoring; the workload is DeathStarBench HotelReservation (not included) |
| [`loadgen/k6/`](loadgen/k6/README.md) | Load generation scripts for the experiments |
| [`plots/`](plots/README.md), `data/` | Figures and the results behind them |

The libbpf headers in `ebpf/headers/bpf/` are copied from the kernel's `linux-headers` package. To refresh them:

```bash
cp /usr/src/linux-headers-$(uname -r)/tools/bpf/resolve_btfids/libbpf/include/bpf/{bpf_helpers.h,bpf_helper_defs.h,bpf_endian.h,bpf_core_read.h,bpf_tracing.h} ebpf/headers/bpf/
```
