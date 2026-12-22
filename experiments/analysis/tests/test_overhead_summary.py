import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import overhead_summary as o

HDR = "ts,daemon_utime_ticks,daemon_stime_ticks,daemon_rss_kb,daemon_hwm_kb,ingress_ns,ingress_cnt,flow_ns,flow_cnt,cusum_ns,cusum_cnt\n"


class Summary(unittest.TestCase):
    def test_synthetic_run(self):
        t = o.CLK_TCK
        with tempfile.TemporaryDirectory() as d:
            # 2 s; daemon 0.1 core (t/10 ticks per s split user/sys),
            # ingress 10 ms CPU/s over 1000 pkts/s -> 1 % and 10 us/pkt,
            # flow 30 ms CPU/s -> 3 %, cusum 2 us/tick at 10 ticks/s -> 0.002 %.
            rows = [
                "0,0,0,100,2048,0,0,0,0,0,0\n",
                f"1,{t/20},{t/20},100,3072,10000000,1000,30000000,1000,20000,10\n",
                f"2,{t/10},{t/10},100,1024,20000000,2000,60000000,2000,40000,20\n",
                # teardown (last TEARDOWN_S s after k6 stops): a spike that must be ignored
                f"3,{t},{t},100,9999999,20000000,2000,60000000,2000,40000,20\n",
                f"5,{t*9},{t*9},100,9999999,20000000,2000,60000000,2000,40000,20\n",
            ]
            Path(d, "overhead.csv").write_text(HDR + "".join(rows))
            Path(d, "progs.json").write_text(json.dumps([
                {"name": "ingress_counter", "bytes_memlock": 4096, "map_ids": [1, 2]},
                {"name": "arm_timer", "bytes_memlock": 4096, "map_ids": [2, 3]},
                {"name": "cil_from_container", "bytes_memlock": 99999, "map_ids": [9]},
            ]))
            Path(d, "maps.json").write_text(json.dumps([
                {"id": i, "bytes_memlock": 2**20} for i in (1, 2, 3, 9)]))

            s = o.summarize(d)
        self.assertAlmostEqual(s["daemon_cpu_pct"], 10)
        self.assertAlmostEqual(s["ingress_counter_cpu_pct"], 1)
        self.assertAlmostEqual(s["ingress_counter_ns_per_skb"], 10000)
        self.assertAlmostEqual(s["flow_counter_cpu_pct"], 3)
        self.assertAlmostEqual(s["total_cpu_pct"], 10 + 1 + 3 + 0.002)
        self.assertAlmostEqual(s["total_cpu_p99"], 10 + 1 + 3 + 0.002)   # constant rate
        self.assertAlmostEqual(s["cusum_tick_cpu_pct"], 0.002)
        self.assertAlmostEqual(s["cusum_ns_per_tick"], 2000)
        self.assertAlmostEqual(s["daemon_vmhwm_mb"], 3)
        self.assertAlmostEqual(s["bpf_maps_mb"], 3)            # maps 1,2,3; not Cilium's 9
        self.assertAlmostEqual(s["bpf_progs_kb"], 8)


if __name__ == "__main__":
    unittest.main()
