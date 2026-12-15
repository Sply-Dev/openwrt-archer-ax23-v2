#!/usr/bin/env python3
"""Host tests for tools/validation/ax23-memtrace.sh and ax23_report.py memtrace/memdelta.

Meminfo values are the two dual-AP dumps reported for the AX21 v5 ramtest-2
AP-only run (2026-12-12), transcribed as numbers; no log text is reused.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
V = REPO / "tools/validation"
TRACE = V / "ax23-memtrace.sh"
REPORT = V / "ax23_report.py"

AP_IDLE = dict(MemTotal=182176, MemFree=55732, MemAvailable=46224, Buffers=0, Cached=27832, Shmem=27828, AnonPages=4292,
               Slab=23760, SReclaimable=5552, SUnreclaim=18208, KernelStack=1828, PageTables=868, VmallocUsed=10716, Percpu=256)
POST = dict(AP_IDLE, MemFree=40572, MemAvailable=31180, Cached=27860, Shmem=27856, AnonPages=4444, Slab=24360,
            SReclaimable=5784, SUnreclaim=18576, KernelStack=1740, PageTables=872, VmallocUsed=10620)


def shells():
    out = []
    for s in os.environ.get("AX23_VALIDATE_SHELLS", "sh").split():
        if s == "busybox-ash" and shutil.which("busybox"):
            out.append(["busybox", "ash"])
        elif shutil.which(s):
            out.append([s])
    return out or [["sh"]]


def meminfo(v):
    return "".join(f"{k}: {v[k]:>12} kB\n" for k in v) + "HugePages_Total:       0\n"


def tree(root, mem=POST, skb=3640, mark="burst-1 x!", dmesg=""):
    w = lambda rel, txt: (root / rel).parent.mkdir(parents=True, exist_ok=True) or (root / rel).write_text(txt)
    w("proc/meminfo", meminfo(mem))
    w("proc/uptime", "601.25 1100.00\n")
    w("proc/buddyinfo", "Node 0, zone      DMA    525    539    197    173     65      6      6      3      3      1      3\n")
    w("proc/zoneinfo", "Node 0, zone      DMA\n  pagesets\n    cpu: 0\n              count: 40\n              high:  378\n"
                       "    cpu: 1\n              count: 22\n              high:  378\n")
    w("proc/slabinfo", "slabinfo - version: 2.1\n# name <active_objs> <num_objs> <objsize> ...\n"
                       "skbuff_head_cache   1536   1600    256   16    1 : tunables 0 0 0 : slabdata 100 100 0\n"
                       "kmalloc-4k           400    416   4096    8    8 : tunables 0 0 0 : slabdata 52 52 0\n")
    w("proc/net/sockstat", "sockets: used 120\nTCP: inuse 4 orphan 0 tw 0 alloc 6 mem 3\nUDP: inuse 9 mem 2\n")
    w("proc/softirqs", "                    CPU0       CPU1\n      NET_RX:     990420      28382\n")
    w("proc/stat", "cpu  10 0 10 100 0 0 0 0 0 0\ncpu0 70 0 20 100 5 3 2 0 0 0\ncpu1 10 0 5 300 0 0 0 0 0 0\n")
    w("proc/sys/net/netfilter/nf_conntrack_count", "37\n")
    for name, value in (("n2h_empty_pool_buf_core0", 192), ("n2h_low_water_core0", 32),
                        ("n2h_high_water_core0", 128), ("n2h_wifi_pool_buf", 0), ("extra_pbuf_core0", 802816)):
        w(f"proc/sys/dev/nss/n2hcfg/{name}", f"{value}\n")
    w("sys/kernel/debug/ecm/ecm_db/connection_count", "12\n")
    w("sys/kernel/debug/qca-nss-drv/stats/drv", f"nbuf_alloc_errors = 0 error\nnss_skb_count = {skb} special\n"
                                                "tx_buffers_empty = 400000 special\n")
    w("sys/kernel/debug/qca-nss-drv/stats/n2h", "".join(f"n2h_pbuf_ocm_stat_{i} = {i}\n" for i in range(24))
       + "n2h_pbuf_ocm_alloc_fail_payload = 7\nn2h_pbuf_def_alloc_fail_payload = 2\n")
    w("sys/kernel/debug/ath11k/ipq5018_2/tx_resource_stats", "host_tx=active nss=0 in_flight=3 cap=8192\n")
    w("sys/kernel/debug/ath11k/ipq5018_2/soc_dp_stats", "tcl_ring_full=1\nwbm_release=2\nreo_error=3\n")
    w("sys/kernel/debug/ath11k/qcn6122_1/tx_resource_stats", "host_tx=active nss=0 in_flight=0 cap=8192\n")
    w("sys/kernel/debug/ath11k/qcn6122_1/soc_dp_stats", "tcl_ring_full=4\nwbm_release=5\nreo_error=6\n")
    w("dmesg.txt", dmesg)
    w("mark", mark)
    return root


def run(sh, root, *args, env=None):
    e = dict(os.environ, AX23_STAGE_ROOT=str(root), **(env or {}))
    return subprocess.run(sh + [str(TRACE), *args], capture_output=True, text=True, env=e, timeout=60)


def rpt(*args):
    return subprocess.run([sys.executable, str(REPORT), *map(str, args)], capture_output=True, text=True, timeout=60)


def csv(phases):
    """phases: list of (name, n, avail, untracked, pool)."""
    hdr = ("uptime_s,phase,MemTotal,MemFree,MemAvailable,Buffers,Cached,Shmem,AnonPages,Slab,SReclaimable,SUnreclaim,"
           "KernelStack,PageTables,VmallocUsed,Percpu,untracked_kB,nss_skb_count,nss_pool_kB,nss_nbuf_alloc_errors,"
           "conntrack,ecm_conns,pcp_pages,free_o0_3,free_o4_7,free_o8_up,skbuff_head_objs,tcp_mem_pages,"
           "ath11k_in_flight,net_rx_cpu0,net_rx_cpu1,cpu0_busy,cpu0_total,cpu1_busy,cpu1_total")
    rows, t = [hdr], 0
    for name, n, avail, untr, pool in phases:
        for _ in range(n):
            t += 10
            rows.append(f"{t}.00,{name},182176,{avail + 9000},{avail},0,27832,27828,4292,23760,5552,18208,1828,868,"
                        f"10716,256,{untr},{pool // 4},{pool},0,30,10,60,3000,8000,30000,1500,3,0,1000,100,{t * 9},{t * 10},{t * 3},{t * 10}")
    return "\n".join(rows) + "\nMEMTRACE: done\n"


class Sampler(unittest.TestCase):
    def test_row_values(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                root = tree(Path(td))
                r = run(sh, root, "sample", "1", "1", str(root / "mark"))
                self.assertEqual(r.returncode, 0, (sh, r.stdout, r.stderr))
                hdr, row = r.stdout.splitlines()[:2]
                d = dict(zip(hdr.split(","), row.split(",")))
                self.assertEqual(len(hdr.split(",")), len(row.split(",")))
                self.assertEqual(d["phase"], "burst-1x")
                self.assertEqual(d["MemAvailable"], "31180")
                self.assertEqual(d["untracked_kB"], "71452")
                self.assertEqual(d["nss_skb_count"], "3640")
                self.assertEqual(d["nss_pool_kB"], "14560")
                self.assertEqual((d["conntrack"], d["ecm_conns"], d["pcp_pages"]), ("37", "12", "62"))
                # 525*4+539*8+197*16+173*32 | 65*64+6*128+6*256+3*512 | 3*1024+1*2048+3*4096
                self.assertEqual((d["free_o0_3"], d["free_o4_7"], d["free_o8_up"]), ("15100", "8000", "17408"))
                self.assertEqual((d["skbuff_head_objs"], d["tcp_mem_pages"], d["ath11k_in_flight"]), ("1536", "3", "3"))
                self.assertEqual((d["net_rx_cpu0"], d["net_rx_cpu1"]), ("990420", "28382"))
                self.assertEqual((d["cpu0_busy"], d["cpu0_total"], d["cpu1_busy"], d["cpu1_total"]), ("95", "200", "15", "315"))

    def test_missing_sources_stay_empty(self):
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td))
            shutil.rmtree(root / "sys/kernel/debug")
            r = run(shells()[0], root, "sample", "1", "1", str(root / "nomark"))
            d = dict(zip(*[l.split(",") for l in r.stdout.splitlines()[:2]]))
            self.assertEqual((d["phase"], d["nss_skb_count"], d["nss_pool_kB"], d["ath11k_in_flight"]), ("none", "", "", ""))

    def test_stop_conditions(self):
        with tempfile.TemporaryDirectory() as td:
            r = run(shells()[0], tree(Path(td), mem=dict(POST, MemAvailable=9000)), "sample", "1", "5",
                    env={"AX23_MEM_FLOOR_KB": "16384"})
            self.assertEqual(r.returncode, 1)
            self.assertIn("STOP: MemAvailable below 16384", r.stdout)
        old = "[1.0] page allocation failure: order:3\n"
        with tempfile.TemporaryDirectory() as td:  # a failure logged before sampling starts does not stop it
            r = run(shells()[0], tree(Path(td), dmesg=old), "sample", "1", "2")
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("MEMTRACE: 2 samples", r.stdout)
        with tempfile.TemporaryDirectory() as td:  # a new one during sampling does
            root = tree(Path(td), dmesg=old)
            e = dict(os.environ, AX23_STAGE_ROOT=str(root))
            p = subprocess.Popen(shells()[0] + [str(TRACE), "sample", "1", "8"], stdout=subprocess.PIPE, text=True, env=e)
            import time
            time.sleep(1.5)
            with open(root / "dmesg.txt", "a") as f:
                f.write("[9.0] kworker invoked oom-killer: gfp_mask=0x0\n")
            out, _ = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 1, out)
            self.assertIn("STOP: new OOM", out)
            self.assertLess(len(out.splitlines()), 9)
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(run(shells()[0], tree(Path(td)), "sample", "1", "7201").returncode, 64)

    def test_detail_and_usage(self):
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td))
            r = run(shells()[0], root, "detail", "post")
            self.assertEqual(r.returncode, 0)
            self.assertIn("capture_schema_version=2", r.stdout)
            self.assertRegex(r.stdout, r"capture_started_utc=\d{4}-\d\d-\d\dT")
            self.assertIn("capture_finished_utc=", r.stdout)
            self.assertIn("nss_skb_count = 3640", r.stdout)
            self.assertIn("n2h_pbuf_ocm_alloc_fail_payload = 7", r.stdout)
            self.assertIn("n2h_pbuf_def_alloc_fail_payload = 2", r.stdout)
            self.assertIn("n2h_pbuf_ocm_stat_23 = 23", r.stdout)
            self.assertIn("[", r.stdout)
            self.assertIn("/ipq5018_2/soc_dp_stats", r.stdout)
            self.assertIn("/qcn6122_1/soc_dp_stats", r.stdout)
            self.assertIn("/qcn6122_1/tx_resource_stats", r.stdout)
            self.assertIn("extra_pbuf_core0=802816", r.stdout)
            self.assertRegex(r.stdout, r"(?m)^kmalloc-4k 400 416 4096 1664$")
            for a in ([], ["sample"], ["sample", "0", "1"], ["sample", "1", "x"], ["detail", "bad label"], ["nope"]):
                self.assertEqual(run(shells()[0], root, *a).returncode, 64, a)

    def test_detail_marks_missing_raw_telemetry_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td))
            shutil.rmtree(root / "sys/kernel/debug/qca-nss-drv/stats")
            shutil.rmtree(root / "sys/kernel/debug/ath11k")
            result = run(shells()[0], root, "detail")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("UNAVAILABLE: /sys/kernel/debug/qca-nss-drv/stats/drv", result.stdout)
            self.assertIn("UNAVAILABLE: /sys/kernel/debug/qca-nss-drv/stats/n2h", result.stdout)
            self.assertIn("UNAVAILABLE: ath11k debugfs device directories", result.stdout)

    def test_static_read_only(self):
        body = "\n".join(l for l in TRACE.read_text().splitlines() if not l.lstrip().startswith("#"))
        self.assertNotRegex(body, r"drop_caches|compact_memory|sysctl -w|echo [^|]*> *\"?\$\(p|/etc/init\.d|uci (set|commit)|modprobe|rmmod")
        self.assertNotRegex(body, r">\s*\"?\$\(p /(sys|proc)")


class Analysis(unittest.TestCase):
    def verdict(self, phases, rc, pattern, *extra):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "m.csv"
            f.write_text(csv(phases))
            r = rpt("memtrace", f, *extra)
            self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
            self.assertRegex(r.stdout, pattern)
            return r.stdout

    def test_retained_pool(self):
        out = self.verdict([("idle0", 6, 46224, 56892, 1000), ("burst1", 6, 30000, 72000, 15000),
                            ("idle1", 6, 31180, 71452, 14560), ("burst2", 6, 30500, 72000, 15000),
                            ("idle2", 6, 31000, 71600, 14600), ("burst3", 6, 30500, 72000, 15000),
                            ("idle3", 6, 31100, 71500, 14560)], 0, r"VERDICT: RETAINED-POOL: one-time -15044 kB")
        self.assertIn("first-cycle attribution (kB, tail medians): untracked_kB +14560, nss_pool_kB +13560", out)

    def test_leak(self):
        self.verdict([("idle0", 4, 46000, 1, 1), ("b", 4, 40000, 1, 1), ("idle1", 4, 44000, 1, 1), ("b", 4, 40000, 1, 1),
                      ("idle2", 4, 42000, 1, 1), ("b", 4, 40000, 1, 1), ("idle3", 4, 40000, 1, 1)], 1,
                     r"LEAK-SUSPECT: .*-2000 kB/cycle")

    def test_recovered_and_tolerance(self):
        ph = [("idle0", 4, 46000, 1, 1), ("b", 4, 30000, 1, 1), ("idle1", 4, 45500, 1, 1), ("b", 4, 30000, 1, 1),
              ("idle2", 4, 45800, 1, 1)]
        self.verdict(ph, 0, r"VERDICT: RECOVERED")
        self.verdict(ph, 2, r"VERDICT: MIXED", "100")

    def test_insufficient_and_stop(self):
        self.verdict([("idle0", 3, 46000, 1, 1), ("burst1", 3, 30000, 1, 1), ("idle1", 3, 31000, 1, 1)], 2, r"INSUFFICIENT")
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "m.csv"
            f.write_text(csv([("idle0", 3, 46000, 1, 1)]) + "STOP: MemAvailable below 16384 kB for 3 consecutive samples\n")
            r = rpt("memtrace", f)
            self.assertEqual(r.returncode, 1)
            self.assertIn("VERDICT: STOPPED", r.stdout)

    def test_memdelta_reproduces_ap_only_attribution(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "uart.txt"
            f.write_text("root@OpenWrt:~# cat /proc/meminfo\n" + meminfo(AP_IDLE) + "root@OpenWrt:~# cat /proc/meminfo\n"
                         + meminfo(POST))
            r = rpt("memdelta", f)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("MemAvailable: -15044", r.stdout)
            self.assertIn("untracked: +14560", r.stdout)
            self.assertIn("Slab: +600", r.stdout)
            self.assertIn("unclassified share of the MemFree drop: 96%", r.stdout)
            f.write_text("MemTotal: 1 kB\n")
            self.assertEqual(rpt("memdelta", f).returncode, 2)


class R1Compare(unittest.TestCase):
    def side(self, root, goodput, avail, stab=""):
        import json as J
        root.mkdir(parents=True)
        for i, g in enumerate(goodput):
            (root / f"r{i}-summary.json").write_text(J.dumps({
                "iperf_exit": 0, "receiver_goodput_mbps": g, "loaded_latency": {"p50_ms": 3.0, "p95_ms": 9.0 + i},
                "parameters": {"variant": root.name, "path": "5g-to-wan", "streams": 4, "reverse": False}}))
        (root / "mem.csv").write_text(csv([("idle0", 3, avail, 56892, 1000), ("burst1", 3, avail - 15000, 71000, 14000),
                                           ("idle1", 3, avail - 15000, 71452, 14560)]))
        (root / "uart.txt").write_text("boot ok\n" + stab)

    def test_complete_comparison(self):
        with tempfile.TemporaryDirectory() as td:
            off, on = Path(td) / "off", Path(td) / "on"
            self.side(off, [100.0, 104.0, 102.0], 46224)
            self.side(on, [120.0, 118.0, 122.0], 40000)
            r = rpt("r1compare", off, on)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("| 5g-to-wan s4 up | 3 | 102.0 | 3 | 120.0 | +17.6% | 10.0 | 10.0 |", r.stdout)
            self.assertIn("| minimum MemAvailable | 31224.0 kB | 25000.0 kB |", r.stdout)
            self.assertIn("| CPU0 busy | 90.0 % | 90.0 % |", r.stdout)
            self.assertIn("| NET_RX share on CPU0 | n/a | n/a |", r.stdout)
            self.assertIn("STATUS: COMPLETE", r.stdout)
            self.assertNotIn("ACCELERATED", r.stdout)

    def test_snapshot_verdict_never_claims_acceleration(self):
        with tempfile.TemporaryDirectory() as td:
            off, on = Path(td) / "off", Path(td) / "on"
            self.side(off, [100.0, 104.0, 102.0], 46224)
            self.side(on, [120.0, 118.0, 122.0], 40000)
            (on / "e-before.txt").write_text("[/sys/kernel/debug/qca-nss-drv/stats/wifili]\nrx_pkts = 10\ntx_pkts = 10\n"
                                            "[/sys/kernel/debug/ecm/ecm_db/accelerated_count]\n1\n")
            (on / "e-after.txt").write_text("[/sys/kernel/debug/qca-nss-drv/stats/wifili]\nrx_pkts = 9000\ntx_pkts = 9000\n"
                                           "[/sys/kernel/debug/ecm/ecm_db/accelerated_count]\n3\n")
            r = rpt("r1compare", off, on)
            self.assertNotRegex(r.stdout, r"(?<![+-])ACCELERATED")
            self.assertIn("e-before: INCONCLUSIVE (WIFILI-ACTIVITY, snapshot counters only)", r.stdout)

    def test_incomplete_and_stop_rule(self):
        with tempfile.TemporaryDirectory() as td:
            off, on = Path(td) / "off", Path(td) / "on"
            self.side(off, [100.0, 104.0, 102.0], 46224)
            self.side(on, [120.0, 118.0], 40000, "[ 9.0] ath11k c000000.wifi: firmware crashed: MHI_CB_EE_RDDM\n")
            r = rpt("r1compare", off, on)
            self.assertEqual(r.returncode, 2)
            self.assertIn("INSUFFICIENT (<3 runs)", r.stdout)
            self.assertIn("| firmware crash/recovery | 0 | 1 |", r.stdout)
            self.assertIn("stop rule applies", r.stdout)
            empty = Path(td) / "empty"
            empty.mkdir()
            self.assertEqual(rpt("r1compare", off, empty).returncode, 2)


if __name__ == "__main__":
    unittest.main()
