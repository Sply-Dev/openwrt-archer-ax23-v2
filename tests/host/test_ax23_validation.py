#!/usr/bin/env python3
"""Host tests for tools/validation (ax23-validate.sh, ax23_report.py, ax23-bench.py).

Shell under test: AX23_VALIDATE_SHELLS (space separated, default "sh"; use
"dash busybox-ash" for portability runs). Fixtures are synthetic sysfs/procfs
trees plus the Run #3 ath11k dmesg excerpt.
"""
import json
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
VALIDATE = V / "ax23-validate.sh"
REPORT = V / "ax23_report.py"
BENCH = V / "ax23-bench.py"
RUN3 = REPO / "research/wifi-nss-ref-b/tests/fixtures/ramboot-logcheck/pass-run3-ax21v5-dmesg.txt"
DTS = REPO / "tests/host/fixtures/validation/candidate-a-reserved.dts"
sys.path.insert(0, str(V))
import ax23_report as R  # noqa: E402

MTD = ["0:SBL1", "0:MIBIB", "0:BOOTCONFIG", "0:BOOTCONFIG1", "0:QSEE", "0:DEVCFG", "0:CDT", "0:APPSBLENV",
       "0:APPSBL", "0:ART", "0:TRAINING", "rootfs", "rootfs_1", "tp_data", "radio", "data"]


def shells():
    out = []
    for s in os.environ.get("AX23_VALIDATE_SHELLS", "sh").split():
        if s == "busybox-ash" and shutil.which("busybox"):
            out.append(["busybox", "ash"])
        elif shutil.which(s):
            out.append([s])
    return out or [["sh"]]


def tree(root, *, rootfs="tmpfs", phys=2, nss=0, mask=96, wifi_offload=0, writable=None, aps=False,
         dmesg=None, avail=56084, extra=0, thermal=True):
    w = lambda rel, txt: (root / rel).parent.mkdir(parents=True, exist_ok=True) or (root / rel).write_text(txt)
    w("proc/mounts", f"none / {rootfs} rw 0 0\n")
    w("proc/meminfo", f"MemTotal: 182176 kB\nMemFree: 65700 kB\nMemAvailable: {avail} kB\nShmem: 27776 kB\n"
      "Slab: 22628 kB\nSReclaimable: 5336 kB\nSUnreclaim: 17292 kB\nVmallocUsed: 10604 kB\n")
    w("proc/modules", "ath11k_ahb 1 0 - Live\nath11k 1 1 ath11k_ahb, Live\nqca_nss_drv 1 3 - Live\necm 1 0 - Live\n")
    w("proc/buddyinfo", "Node 0, zone      DMA    213     40     11      6      2      1      0      1      0      1     15\n")
    w("proc/uptime", "500.00 900.00\n")
    w("proc/stat", "cpu  1 2 3 4\ncpu0 1 1 1 1\ncpu1 1 1 1 1\n")
    w("proc/sys/dev/nss/n2hcfg/extra_pbuf_core0", f"{extra}\n")
    w("tmp/sysinfo/board_name", "tplink,archer-ax23-v2\n")
    w("etc/openwrt_release", "DISTRIB_REVISION='r0+37094-98b1185d03'\n")
    for i, n in enumerate(MTD):
        w(f"sys/class/mtd/mtd{i}/name", n + "\n")
        w(f"sys/class/mtd/mtd{i}/flags", ("0xc00" if writable == n else "0x0") + "\n")
    for i in range(phys):
        (root / f"sys/class/ieee80211/phy{i}").mkdir(parents=True, exist_ok=True)
    w("sys/module/ath11k/parameters/nss_offload", f"{nss}\n")
    w("sys/module/ath11k/parameters/debug_mask", f"{mask}\n")
    if aps:
        (root / "sys/class/net/phy0-ap0/phy80211").mkdir(parents=True, exist_ok=True)
    if thermal:
        w("sys/class/thermal/thermal_zone0/temp", "52000\n")
        w("sys/class/thermal/thermal_zone0/type", "cpu-thermal\n")
    w("uci.txt", f"nss.general.wifi_offload={wifi_offload}\nnss.general.enabled=1\nnss.general.wifi_activation=experimental\n")
    w("run/nss-ecm-flow-owner", "mode=experimental-wifi-nss\n")
    w("dmesg.txt", RUN3.read_text() if dmesg is None else dmesg)
    return root


def telemetry_tree(root):
    """Faithful synthetic NSS layout with the busy IPQ5018 SoC before QCN6122."""
    tree(root)
    def put(rel, text, executable=False):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if executable:
            path.chmod(0o755)
    # One internal WBM line plus 3 internal PDEVs x 13 matching lines reproduce
    # the reported old grep|head -40 failure: QCN6122 starts after the cutoff.
    records = [
        "rx_wds_srcport_exception", "rx_wds_srcport_exception_fail", "rx_deliver_drops",
        "rx_intra_bss_ucast_fail", "rx_intra_bss_mcast_fail", "rx_sg_rcv_fail",
        "tx_enqueue_drop", "tx_hw_enqueue_fail", "tx_desc_alloc_fail",
        "tx_desc_queuelimit_drop", "ext_tx_desc_alloc_fail", "rx_desc_alloc_fail",
    ]
    blocks = ["<<+ INTERNAL: IPQ5018", "<<+ ATTACH 0: IPQ5018", "wbm_ie_local_alloc_fail = 1"]
    for pdev in range(3):
        blocks.append(f"<<+ PDEV {pdev} radio=IPQ5018-{pdev}")
        blocks.extend(f"{name} = {pdev + 10}" for name in records)
        blocks.extend(["tx_enqueue = 100", "tx_sent_count = 99", "tcl_ring_full = 0",
                       "tcl_no_hw_desc = 0", "tx_desc_in_use = 4", "tx_desc_no_pb = 0",
                       "rxdma_hw_desc_unavailable = 0", "tx_desc_free_reaped = 99", "reo_error = 0"])
    blocks += ["<<+ ATTACH 1: QCN6122", "<<+ PDEV 0 radio=QCN6122-0"]
    blocks.extend([
        "tx_enqueue = 501", "tx_sent_count = 502", "tx_enqueue_drop = 3",
        "tx_hw_enqueue_fail = 4", "rx_wds_srcport_exception = 5",
        "rx_wds_srcport_exception_fail = 6", "rx_deliver_drops = 7",
        "tcl_ring_full = 12", "tcl_no_hw_desc = 13", "tx_desc_in_use = 14",
        "tx_desc_no_pb = 15", "rxdma_hw_desc_unavailable = 16",
        "tx_desc_free_reaped = 17", "reo_error = 18", "wbm_src_dma = 19",
    ])
    put("sys/kernel/debug/qca-nss-drv/stats/wifili", "\n".join(blocks) + "\n")
    put("sys/kernel/debug/qca-nss-drv/stats/drv", "nss_skb_count = 300\nnbuf_alloc_errors = 2\n")
    put("sys/kernel/debug/qca-nss-drv/stats/n2h", "n2h_rx_pkts = 41\nn2h_tx_byts = 4200\n"
        "n2h_queue_drops = 3\nn2h_pbuf_ocm_total_count = 32\nn2h_pbuf_ocm_free_count = 12\n"
        "n2h_pbuf_ocm_alloc_fail_payload = 4\nn2h_pbuf_def_total_count = 64\n"
        "n2h_pbuf_def_free_count = 33\nn2h_pbuf_def_alloc_fail_payload = 0\n")
    for name, value in (("n2h_empty_pool_buf_core0", 192), ("n2h_low_water_core0", 32),
                        ("n2h_high_water_core0", 128), ("n2h_wifi_pool_buf", 0), ("extra_pbuf_core0", 802816)):
        put(f"proc/sys/dev/nss/n2hcfg/{name}", f"{value}\n")
    put("sys/kernel/debug/ath11k/ipq5018_2/soc_dp_stats", "tcl_ring_full = 2\nwbm_release = 3\nreo_error = 0\n")
    put("sys/kernel/debug/ath11k/ipq5018_2/tx_resource_stats", "pending=12 capacity=4094\n")
    put("sys/kernel/debug/ath11k/qcn6122_1/soc_dp_stats", "tcl_ring_full = 4\nwbm_release = 5\nreo_error = 1\n")
    put("sys/kernel/debug/ath11k/qcn6122_1/tx_resource_stats", "pending=14 capacity=4094\n")
    for dev in ("eth0", "wan", "lan1"):
        put(f"ethtool/{dev}.txt", "NIC statistics:\nmmc_rx_pause_frames: 12\n"
            "dot3OutPauseFrames: 13\nifOutMulticastPkts: 14\nifOutOctets: 1500\n"
            "s00_p06_dot3OutPauseFrames: 15\n")
    put("nss-status.txt", "NSS status line\n" * 80 + "SoC/PDEV summary at end\n")
    put("usr/sbin/nss-status", '#!/bin/sh\ncat "$AX23_STAGE_ROOT/nss-status.txt"\n', executable=True)
    return root


def run(sh, root, *args):
    env = dict(os.environ, AX23_STAGE_ROOT=str(root), AX23_TOOLS=str(REPO / "tools/ramtest"), TMPDIR=str(root))
    return subprocess.run(sh + [str(VALIDATE), *args], capture_output=True, text=True, env=env, timeout=60)


class ValidateShell(unittest.TestCase):
    def case(self, expect_rc, *args, contains=(), **kw):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                r = run(sh, tree(Path(td), **kw), *args)
                msg = f"{sh} {args} {kw}\n{r.stdout[-3000:]}{r.stderr}"
                self.assertEqual(r.returncode, expect_rc, msg)
                for c in contains:
                    self.assertIn(c, r.stdout, msg)

    def test_profile_b_run3_state_passes(self):
        self.case(0, "B", "run3", contains=("PASS: per-radio ath11k load verdict", "PROFILE RESULT: PASS", "MemAvailable"))

    def test_missing_interfaces_reported_not_fabricated(self):
        self.case(0, "B", contains=("UNAVAILABLE: thermal zones", "UNAVAILABLE: nss-status",
                                     "UNAVAILABLE: /sys/kernel/debug/qca-nss-drv/stats/wifili",
                                     "UNAVAILABLE: ethtool -S eth0",
                                     "fit_sha256=OPERATOR-SUPPLIED-MISSING"), thermal=False)

    def test_load_link_and_station_sections_collected(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                root = tree(Path(td))
                (root / "sys/kernel/debug/qca-nss-drv/stats").mkdir(parents=True, exist_ok=True)
                (root / "sys/kernel/debug/qca-nss-drv/stats/cpu_load_ubi").write_text(
                    "CPU Utilization:\nNote: Averaged over 1 second\n\nCore 0:\nMin\tAvg\tMax\n 1%\t 9%\t 30%\n")
                (root / "ip-link-wan.txt").write_text("3: wan: <UP> mtu 1500\n    RX:  bytes packets\n    10 1\n")
                (root / "iw-station-dump.txt").write_text("Station xx (on phy1-ap0)\n\ttx retries:\t174\n")
                r = run(sh, root, "E")
                msg = f"{sh}\n{r.stdout[-3000:]}{r.stderr}"
                for c in ("[/sys/kernel/debug/qca-nss-drv/stats/cpu_load_ubi]", " 1%\t 9%\t 30%",
                          "[ip -s -s link show dev wan]", "[iw station dump]", "tx retries:\t174",
                          "UNAVAILABLE: ip -s -s link show dev eth0"):
                    self.assertIn(c, r.stdout, msg)

    def test_neg_debug_mask_bit0(self):
        self.case(1, "B", contains=("bit 0x01",), mask=97)

    def test_neg_wifi_nss_on_in_b(self):
        self.case(1, "B", nss=1)

    def test_neg_one_radio(self):
        self.case(1, "B", phys=1)

    def test_neg_unexpected_third_phy(self):
        self.case(1, "B", phys=3)

    def test_neg_writable_mtd(self):
        self.case(1, "B", contains=("0:ART is writable",), writable="0:ART")

    def test_neg_not_ram_root(self):
        self.case(1, "B", rootfs="ubifs")

    def test_neg_genuine_radio_failure(self):
        self.case(1, "B", dmesg=RUN3.read_text() + "[  500.0] ath11k c000000.wifi: qmi failed to load caldata\n")

    def test_unknown_without_debug_lines(self):
        self.case(2, "B", dmesg="[ 1.0] nothing here\n")

    def test_neg_ap_present_in_b(self):
        self.case(1, "B", aps=True)

    def test_c_requires_ap(self):
        self.case(1, "C")
        self.case(0, "C", aps=True)

    def test_neg_low_memory(self):
        self.case(1, "B", avail=12000)

    def test_d_requires_activation_evidence(self):
        self.case(1, "D", nss=1, extra=800000)

    def test_profile_d_debug_mask_zero_is_neutral_but_registration_is_required(self):
        self.case(0, "D", nss=1, wifi_offload=1, mask=0, extra=802816,
                  dmesg="[ 1.0] no debug log output\n",
                  contains=("NOT APPLICABLE: per-radio debug-log verdict", "neither a radio failure nor proof of initialization",
                            "PASS: two wiphys registered", "PASS: ath11k_ahb loaded", "PROFILE RESULT: PASS"))
        self.case(1, "D", nss=1, wifi_offload=1, mask=0, phys=1, extra=802816,
                  contains=("expected 2 wiphys", "PROFILE RESULT: FAIL"))
        self.case(1, "D", nss=1, wifi_offload=1, mask=0, extra=802816,
                  dmesg=RUN3.read_text() + "[  500.0] ath11k c000000.wifi: qmi failed to load caldata\n",
                  contains=("per-radio ath11k load failure reported in kernel log", "PROFILE RESULT: FAIL"))

    def test_profile_d_requires_exact_aligned_pbuf_value(self):
        for value in (800000, 802817, 819200):
            self.case(1, "D", nss=1, wifi_offload=1, mask=0, extra=value,
                      contains=("expected 802816", "PROFILE RESULT: FAIL"))

    def test_e_full_telemetry_preserves_both_soc_blocks_and_counters(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                root = telemetry_tree(Path(td))
                result = run(sh, root, "E", "telemetry-fixture")
                msg = f"{sh}\n{result.stdout[-7000:]}{result.stderr}"
                self.assertEqual(result.returncode, 0, msg)
                for marker in (
                    "capture_schema_version=2", "capture_started_utc=", "capture_finished_utc=",
                    "<<+ INTERNAL: IPQ5018", "<<+ PDEV 0 radio=IPQ5018-0",
                    "<<+ PDEV 2 radio=IPQ5018-2", "<<+ ATTACH 1: QCN6122",
                    "<<+ PDEV 0 radio=QCN6122-0", "rxdma_hw_desc_unavailable = 16",
                    "tx_desc_no_pb = 15", "tx_desc_in_use = 14", "tcl_ring_full = 12",
                    "tcl_no_hw_desc = 13", "tx_desc_free_reaped = 17", "reo_error = 18",
                    "wbm_src_dma = 19", "tx_sent_count = 502", "n2h_pbuf_ocm_alloc_fail_payload = 4",
                    "n2h_pbuf_def_alloc_fail_payload = 0", "s00_p06_dot3OutPauseFrames: 15",
                    "[ethtool -S eth0]", "[ethtool -S wan]", "[ethtool -S lan1]",
                    "[", "soc_dp_stats", "tx_resource_stats", "SoC/PDEV summary at end",
                ):
                    self.assertIn(marker, result.stdout, msg)

    def test_negative_control_old_40_line_filter_loses_qcn6122(self):
        with tempfile.TemporaryDirectory() as td:
            root = telemetry_tree(Path(td))
            stats = root / "sys/kernel/debug/qca-nss-drv/stats/wifili"
            raw = stats.read_text()
            old_output = [line for line in raw.splitlines()
                          if re.search(r"rx_pkts|tx_pkts|packets|exception|drop|fail|pbuf|queue_full|vdev|radio", line, re.I)][:40]
            self.assertTrue(any("IPQ5018" in line for line in old_output))
            self.assertFalse(any("QCN6122" in line for line in old_output), "negative control must reproduce the old truncation")
            stats.write_text("\n".join(old_output) + "\n")
            result = run(shells()[0], root, "E", "truncated-negative-control")
            self.assertEqual(result.returncode, 0, result.stdout[-3000:])
            self.assertNotIn("<<+ ATTACH 1: QCN6122", result.stdout)
            stats.write_text(raw)
            fixed = run(shells()[0], root, "E", "full-positive-control")
            self.assertEqual(fixed.returncode, 0, fixed.stdout[-3000:])
            self.assertIn("<<+ ATTACH 1: QCN6122", fixed.stdout)

    def test_validation_scripts_copied_as_siblings_into_tmp(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                tool_dir = Path(td) / "tmp"
                tool_dir.mkdir()
                validate_copy = tool_dir / "ax23-validate.sh"
                shutil.copy2(VALIDATE, validate_copy)
                shutil.copy2(REPO / "tools/ramtest/ax23-ramboot-check.sh", tool_dir / "ax23-ramboot-check.sh")
                fixture = tree(Path(td) / "root", nss=1, wifi_offload=1, mask=96, extra=802816)
                env = dict(os.environ, AX23_STAGE_ROOT=str(fixture), TMPDIR=str(fixture))
                env.pop("AX23_TOOLS", None)
                result = subprocess.run(sh + [str(validate_copy), "D", "direct-tmp"], capture_output=True,
                                        text=True, env=env, timeout=60)
                self.assertEqual(result.returncode, 0, f"{sh}\n{result.stdout[-3000:]}{result.stderr}")
                self.assertIn("PASS: per-radio ath11k load verdict", result.stdout)

    def test_g_refuses_ram_boot(self):
        self.case(1, "G", contains=("installed image",))

    def test_usage_errors(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                t = tree(Path(td))
                self.assertEqual(run(sh, t, "Z").returncode, 64)
                self.assertEqual(run(sh, t, "B", "bad label;rm").returncode, 64)
                self.assertEqual(run(sh, t).returncode, 64)
                self.assertEqual(run(sh, t, "soak", "x", "3").returncode, 64)

    def test_steps_only_print(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                r = run(sh, tree(Path(td)), "steps", "B")
                self.assertEqual(r.returncode, 0)
                self.assertIn("echo 0x60", r.stdout)

    def test_soak_stop_conditions(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                r = run(sh, tree(Path(td), avail=9000), "soak", "0", "5")
                self.assertIn("STOP: MemAvailable below", r.stdout)
                self.assertEqual(r.returncode, 1)
                r = run(sh, tree(Path(td) / "b", dmesg="[1.0] kworker: page allocation failure: order:10\n"), "soak", "0", "3")
                self.assertIn("STOP: OOM", r.stdout)
                r = run(sh, tree(Path(td) / "c"), "soak", "0", "3")
                self.assertIn("SOAK: 3 samples completed", r.stdout)
                self.assertEqual(r.returncode, 0)

    def test_static_read_only(self):
        src = VALIDATE.read_text()
        body = re.sub(r"\nsteps\(\) \{.*?\n\}\n", "\n", src, flags=re.S)  # printed operator text only
        body = "\n".join(l for l in body.splitlines() if not l.lstrip().startswith("#"))
        forbidden = r"\b(modprobe|rmmod|insmod|ubiattach|ubidetach|ubiformat|flash_erase|nandwrite|mtd (write|erase)|" \
                    r"uci (-q )?(set|commit|delete|add)|wifi (up|down|reload)|sysctl -w|/etc/init\.d/|simulate_fw_crash|" \
                    r"iperf3|kill |fw_setenv)|(^|;|&&)\s*reboot\b"
        self.assertIsNone(re.search(forbidden, body, re.M), re.search(forbidden, body, re.M))
        self.assertNotRegex(body, r">\s*\"?\$\(p /(sys|proc)")


class Report(unittest.TestCase):
    def test_redact(self):
        t = ("mac 00:11:22:33:44:55 ip 192.168.1.10 v6 2001:db8:1:2::5\n"
             "route fe80::/64 global 2001:db8:abcd::/64 scoped fe80::1%wlan0 mapped ::ffff:192.0.2.1\n"
             "wireless.default_radio0.key=secret\nwireless.x.ssid=Home\n")
        r = R.redact(t)
        for s in ("00:11:22", "192.168.1.10", "2001:db8", "fe80::", "::ffff", "secret", "Home"):
            self.assertNotIn(s, r)
        self.assertEqual(r.count("<IPv6>"), 5)

    def test_qmi_run3_pass(self):
        rows, fails = R.qmi_check(RUN3, DTS)
        self.assertEqual(fails, 0, rows)
        self.assertTrue(any("type 10 size 8192: intentionally ignored" in r for r in rows))
        self.assertTrue(any("c000000.wifi: type 3" in r and "no 'm3-dump'" in r for r in rows))
        self.assertTrue(any("48 MiB, contiguous" in r for r in rows))

    def mutated(self, old, new, log=False):
        td = Path(tempfile.mkdtemp())
        src = RUN3 if log else DTS
        f = td / src.name
        txt = src.read_text()
        self.assertIn(old, txt)
        f.write_text(txt.replace(old, new))
        return (f, DTS) if log else (RUN3, f)

    def test_neg_segment_outside_region(self):
        self.assertGreater(R.qmi_check(*self.mutated("0x000000004d100000 262144 2", "0x000000004d0ff000 262144 2", log=True))[1], 0)

    def test_neg_unaligned_segment(self):
        self.assertGreater(R.qmi_check(*self.mutated("0x000000004c400000 262144 2", "0x000000004c400800 262144 2", log=True))[1], 0)

    def test_neg_overlapping_regions(self):
        self.assertGreater(R.qmi_check(*self.mutated("reg = <0x00 0x4d100000 0x00 0xe00000>", "reg = <0x00 0x4d100000 0x00 0xf00000>"))[1], 0)

    def test_neg_type3_requested_not_allocated_with_region(self):
        log = RUN3.read_text().replace("[  391.255613] ath11k b00a040.wifi: qmi req mem_seg[1] 0x000000004df00000 1048576 3\n", "")
        f = Path(tempfile.mkdtemp()) / "x.log"
        f.write_text(log)
        rows, fails = R.qmi_check(f, DTS)
        self.assertGreater(fails, 0, rows)

    def test_neg_radio_disabled_in_dts(self):
        self.assertGreater(R.qmi_check(*self.mutated('compatible = "qcom,qcn6122-wifi";\n\t\t\tstatus = "okay"',
                                                      'compatible = "qcom,qcn6122-wifi";\n\t\t\tstatus = "disabled"'))[1], 0)

    def test_uart_memory_from_real_log_shape(self):
        log = ("root@OpenWrt:~# cat /proc/meminfo\nMemTotal:         182176 kB\nMemFree:           95628 kB\n"
               "MemAvailable:      85952 kB\nroot@OpenWrt:~# modprobe ath11k\nroot@OpenWrt:~# cat /proc/meminfo\n"
               "MemTotal:         182176 kB\nMemFree:           65700 kB\nMemAvailable:      56084 kB\n")
        f = Path(tempfile.mkdtemp()) / "u.log"
        f.write_text(log)
        b = R.memory_stages(R.uart(f))
        self.assertEqual([x["values"]["MemAvailable"] for x in b], [85952, 56084])
        self.assertEqual(b[1]["values"]["MemAvailable"] - b[0]["values"]["MemAvailable"], -29868)

    def soak(self, rows):
        f = Path(tempfile.mkdtemp()) / "s.csv"
        hdr = "utc,uptime_s,MemAvailable,MemFree,Shmem,Slab,SReclaimable,SUnreclaim,VmallocUsed,order10_free,temp_max_mC"
        f.write_text(hdr + "\n" + "\n".join(rows) + "\n")
        return subprocess.run([sys.executable, str(REPORT), "memory", str(f)], capture_output=True, text=True)

    def test_memory_leak_vs_cache(self):
        leak = [f"00:00:00,{h*3600},{60000-h*2000},1,27776,22628,5336,{17292+h*1000},10604,15,50000" for h in range(5)]
        self.assertIn("SUSPECT-LEAK", self.soak(leak).stdout)
        cache = [f"00:00:00,{h*3600},{60000-h*500},1,27776,22628,{5336+h*500},17292,10604,15,50000" for h in range(5)]
        out = self.soak(cache).stdout
        self.assertIn("CACHE", out)
        self.assertNotIn("SUSPECT-LEAK", out)
        self.assertEqual(self.soak(leak[:2]).returncode, 2)
        self.assertIn("SHORT", self.soak([f"0,{m*60},1,1,1,1,1,1,1,1,1" for m in range(5)]).stdout)

    def bench_dir(self, vals, path="5g-to-wan"):
        td = Path(tempfile.mkdtemp())
        for i, v in enumerate(vals):
            (td / f"x-{i}-summary.json").write_text(json.dumps({
                "iperf_exit": 0, "iperf_error": None, "receiver_goodput_mbps": v,
                "loaded_latency": {"p50_ms": 3.0, "loss_percent": 0.0},
                "parameters": {"variant": "off", "path": path, "streams": 4, "reverse": False, "udp_bps": None}}))
        return subprocess.run([sys.executable, str(REPORT), "bench", str(td)], capture_output=True, text=True)

    def test_bench_stats(self):
        r = self.bench_dir([400, 410, 405, 150])
        self.assertIn("| 4 | 402.5 | 150.0-410.0 | 150.0 |", r.stdout)
        r = self.bench_dir([400, 410])
        self.assertIn("INSUFFICIENT", r.stdout)
        self.assertEqual(r.returncode, 2)

    SNAP = ("### NSS / ECM\n[/sys/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count]\n{ecm}\n"
            "[/sys/kernel/debug/qca-nss-drv/stats/wifili]\nrx_pkts = {w}\ntx_pkts = {w}\n"
            "### x\nphy1-ap0 linux_tx_packets={h} linux_rx_packets={h}\n")

    def verdict(self, b, a):
        v, why, _ = R.offload_verdict(self.SNAP.format(**b), self.SNAP.format(**a))
        self.assertEqual(v, "INCONCLUSIVE")  # snapshots never attribute a flow
        return why.split(":", 1)[0]

    def test_offload_verdicts(self):
        # wifili and ECM both up, host path quiet: still only activity, never acceleration
        self.assertEqual(self.verdict(dict(ecm=1, w=10, h=5), dict(ecm=9, w=900000, h=50)), "WIFILI-ACTIVITY")
        self.assertEqual(self.verdict(dict(ecm=1, w=10, h=5), dict(ecm=1, w=10, h=900000)), "NO-WIFILI-ACTIVITY")
        self.assertEqual(self.verdict(dict(ecm=1, w=10, h=5), dict(ecm=1, w=5000, h=50)), "WIFILI-ACTIVITY")
        self.assertEqual(self.verdict(dict(ecm=1, w=10, h=5), dict(ecm=3, w=500, h=900000)), "WIFILI-ACTIVITY")
        self.assertEqual(self.verdict(dict(ecm=1, w=900, h=5), dict(ecm=3, w=10, h=50)), "COUNTER-RESET")
        v = R.offload_verdict("nss-status: OFFLOAD ACTIVE\n", "nss-status: OFFLOAD ACTIVE\n")
        self.assertEqual((v[0], v[1].split(":", 1)[0]), ("INCONCLUSIVE", "COUNTERS-MISSING"))

    def test_offload_ignores_drop_and_error_counters(self):
        snap = ("[/sys/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count]\n1\n[/sys/kernel/debug/qca-nss-drv/stats/wifili]\n"
                "rx_pkts = 10\ntx_pkts = 10\nrx_dropped_packets = {d}\ntx_fail_pkts = {d}\n")
        v, why, d = R.offload_verdict(snap.format(d=1), snap.format(d=500000))
        self.assertEqual((v, why.split(":", 1)[0]), ("INCONCLUSIVE", "NO-WIFILI-ACTIVITY"))
        self.assertEqual(d["wifili.rx_dropped_packets"], 499999)  # still reported as a delta

    def test_offload_command_never_claims_acceleration(self):
        td = Path(tempfile.mkdtemp())
        (td / "before.txt").write_text(self.SNAP.format(ecm=1, w=10, h=5))
        (td / "after.txt").write_text(self.SNAP.format(ecm=9, w=900000, h=50))
        r = subprocess.run([sys.executable, str(REPORT), "offload", str(td / "before.txt"), str(td / "after.txt")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stdout.startswith("VERDICT: INCONCLUSIVE: WIFILI-ACTIVITY"), r.stdout)
        self.assertNotRegex(r.stdout, r"(?<![+-])\bACCELERATED\b")

    def test_report_redacts(self):
        td = Path(tempfile.mkdtemp())
        (td / "b.txt").write_text("PROFILE RESULT: FAIL\nFAIL: client 00:11:22:33:44:55 at 192.168.1.2\nMemAvailable: 1 kB\n")
        out = subprocess.run([sys.executable, str(REPORT), "report", str(td)], capture_output=True, text=True).stdout
        self.assertIn("**FAIL**", out)
        self.assertNotIn("00:11:22", out)
        self.assertNotIn("192.168.1.2", out)

    def test_bench_requires_confirmation_and_reps(self):
        r = subprocess.run([sys.executable, str(BENCH), "run", "--variant", "v", "--server", "198.51.100.1",
                            "--output", tempfile.mkdtemp()], capture_output=True, text=True)
        self.assertEqual(r.returncode, 3)
        self.assertIn("NOT STARTED", r.stdout)
        r = subprocess.run([sys.executable, str(BENCH), "plan", "--reps", "2"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        r = subprocess.run([sys.executable, str(BENCH), "plan", "--variant", "v", "--conditions", "5g-wan-up,2g-wan-up"],
                           capture_output=True, text=True)
        self.assertIn("runs=6", r.stdout)


if __name__ == "__main__":
    unittest.main()
