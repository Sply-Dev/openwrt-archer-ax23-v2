#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Sanitized workflow tests for the passive AX23 staged evidence collector."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
SCRIPT = TOP / "tools/ramtest/ax23-stage-capture.sh"
IMAGE = "a" * 64
MARKER = b"all flash partitions read-only (RAM test image, not for installation)\0"
# ipq5018-archer-ax23-v2.dts order; the AX21 v5 RAM-test UART log shows
# ubi0 = mtd15 "data" (kernel auto-attach) and ubi1 = mtd13 (tp_data, preinit).
MTD_NAMES = ("0:SBL1", "0:MIBIB", "0:BOOTCONFIG", "0:BOOTCONFIG1", "0:QSEE", "0:DEVCFG",
             "0:CDT", "0:APPSBLENV", "0:APPSBL", "0:ART", "0:TRAINING", "rootfs",
             "rootfs_1", "tp_data", "radio", "data")
TP_DATA_MOUNT = "ubi1:tp_data /tmp/tp_data ubifs ro,relatime,assert=read-only,ubi=1,vol=0 0 0\n"
NSS_ACTIVE = """NSS offload status: active
  firmware:    12.2-156-MP.R (fw_mask 0x3, heartbeat 1591 pkts/s)
  DSA nodes:   one firmware node per switch port
  ECM:         loaded=1, accelerated: 10 IPv4 / 0 IPv6 / 0 multicast
  modules:     bridge-mgr=0 pppoe-mgr=1
  verdict:     OFFLOAD ACTIVE
  Wi-Fi:       host mode
"""


class StageCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for path in (
            "tmp/sysinfo", "proc/device-tree", "proc/sys/dev/nss/n2hcfg",
            "sys/class/mtd", "sys/class/ubi", "sys/module/ath11k/parameters",
            "sys/class/ieee80211", "sys/class/block", "etc", "sbin", "usr/sbin",
        ):
            (self.root / path).mkdir(parents=True, exist_ok=True)
        (self.root / "tmp/sysinfo/board_name").write_text("tplink,archer-ax23-v2\n")
        (self.root / "etc/openwrt_release").write_text('DISTRIB_REVISION="test-rev"\n')
        (self.root / "proc/device-tree/ax23,ram-test-read-only").write_bytes(MARKER)
        (self.root / "proc/mounts").write_text("rootfs / rootfs rw 0 0\n")
        (self.root / "proc/cmdline").write_text("console=ttyMSM0,115200n8 root=/dev/ubiblock0_1 coherent_pool=2M\n")
        (self.root / "sys/class/ubi/version").write_text("1\n")
        (self.root / "sys/class/block/mtdblock9").mkdir()
        (self.root / "proc/meminfo").write_text("MemTotal: 250000 kB\nMemAvailable: 70000 kB\n")
        (self.root / "proc/modules").write_text("")
        for index, name in enumerate(MTD_NAMES):
            part = self.root / f"sys/class/mtd/mtd{index}"
            part.mkdir()
            (part / "flags").write_text("0x0\n")
            (part / "name").write_text(f"{name}\n")
            (self.root / f"sys/class/mtd/mtd{index}ro").mkdir()  # read-only char node, no attributes
        # before ath11k, qca-nss-pbuf has not applied the Wi-Fi pbuf extension
        (self.root / "proc/sys/dev/nss/n2hcfg/extra_pbuf_core0").write_text("0\n")
        self.write_uci()
        self.write_nft("")
        self.write_nss(NSS_ACTIVE)

    def tearDown(self):
        self.tmp.cleanup()

    def reset(self):
        self.tmp.cleanup()
        self.setUp()

    def write_uci(self, flow="0", hw="0", wifi="0", manual="1"):
        script = self.root / "sbin/uci"
        script.write_text(
            "#!/bin/sh\n"
            "case \"$3\" in\n"
            f"  'firewall.@defaults[0].flow_offloading') echo '{flow}' ;;\n"
            f"  'firewall.@defaults[0].flow_offloading_hw') echo '{hw}' ;;\n"
            f"  nss.general.wifi_offload) echo '{wifi}' ;;\n"
            f"  nss.general.manual_activation) echo '{manual}' ;;\n"
            "  *) exit 1 ;;\n"
            "esac\n"
        )
        script.chmod(0o755)

    def write_nft(self, output):
        script = self.root / "usr/sbin/nft"
        script.write_text("#!/bin/sh\n[ \"$1 $2\" = 'list flowtables' ] || exit 1\n" +
                          (f"printf '%s\\n' {output!r}\n" if output else "exit 0\n"))
        script.chmod(0o755)

    def write_nss(self, output):
        script = self.root / "usr/sbin/nss-status"
        script.write_text("#!/bin/sh\ncat <<'EOF'\n" + output + "EOF\n")
        script.chmod(0o755)

    def add_ubi(self, dev, mtd, ro="1", volumes=(0,)):
        d = self.root / f"sys/class/ubi/ubi{dev}"
        d.mkdir()
        if mtd is not None:
            (d / "mtd_num").write_text(f"{mtd}\n")
        if ro is not None:
            (d / "ro_mode").write_text(f"{ro}\n")
        for vol in volumes:
            (self.root / f"sys/class/ubi/ubi{dev}_{vol}").mkdir()
        return d

    def add_expected_ubi(self):
        self.add_ubi(0, 15)  # data, kernel ubi_auto_attach()
        self.add_ubi(1, 13)  # tp_data, /lib/preinit/09_mount_tp_data
        self.add_mount(TP_DATA_MOUNT)

    def add_mount(self, line):
        with (self.root / "proc/mounts").open("a") as f:
            f.write(line)

    def run_stage(self, stage, *, extra=None, phase=None):
        env = os.environ.copy()
        env.update({
            "AX23_STAGE_ROOT": str(self.root),
            "AX23_TEST_IMAGE_SHA256": IMAGE,
            "AX23_HARDWARE_REVISION": "AX23-EU-V2-family-C",
        })
        if extra:
            env.update(extra)
        # AX23_STAGE_SHELL="busybox sh" runs the collector under the router's ash.
        cmd = os.environ.get("AX23_STAGE_SHELL", "sh").split() + [str(SCRIPT), stage]
        if phase:
            cmd.append(phase)
        return subprocess.run(cmd, text=True, capture_output=True, env=env)

    def m1_env(self):
        return {
            "AX23_M1_KIB": "70000",
            "AX23_M1_IMAGE_SHA256": IMAGE,
            "AX23_M1_HARDWARE_REVISION": "AX23-EU-V2-family-C",
            "AX23_M1_CAPTURED_UTC": "2026-12-10T12:00:00Z",
            "AX23_M1_EVIDENCE_CLASS": "RAM",
        }

    def test_A_passes_read_only_boot_without_requiring_phy(self):
        r = self.run_stage("A")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("exactly 16 MTD partitions", r.stdout)
        self.assertIn("no UBI device attached", r.stdout)
        self.assertIn("STAGE RESULT: PASS", r.stdout)

    def test_A_rejects_writable_partition_and_attached_ubi(self):
        (self.root / "sys/class/mtd/mtd7/flags").write_text("0x400\n")
        (self.root / "sys/class/ubi/ubi0").mkdir()
        r = self.run_stage("A")
        self.assertEqual(r.returncode, 1)
        self.assertIn("kernel-marked writable", r.stdout)
        self.assertIn("ubi0: mtd_num missing or malformed", r.stdout)

    # --- narrow read-only UBI exception: positive controls ---------------
    def assertStageA(self, ok, *needles):
        r = self.run_stage("A")
        self.assertEqual(r.returncode, 0 if ok else 1, r.stdout + r.stderr)
        self.assertIn("STAGE RESULT: PASS" if ok else "STAGE RESULT: FAIL", r.stdout)
        for n in needles:
            self.assertIn(n, r.stdout)
        return r

    def test_A_accepts_expected_read_only_data_and_tp_data(self):
        self.add_expected_ubi()
        r = self.assertStageA(True,
            "ubi0 -> mtd15 (data): ro_mode=1 on a read-only MTD",
            "ubi1 -> mtd13 (tp_data): ro_mode=1 on a read-only MTD",
            "preinit factory-data mount (not the safety proof)")
        self.assertNotIn("FAIL:", r.stdout)

    def test_A_accepts_tp_data_only_and_numbering_independent(self):
        self.add_ubi(3, 13, volumes=(0, 1))
        self.add_mount("ubi3:tp_data /tmp/tp_data ubifs ro,relatime 0 0\n")
        self.assertStageA(True, "ubi3 -> mtd13 (tp_data)")

    def test_A_ignores_mtd_ro_char_nodes_and_ubi_version(self):
        self.assertStageA(True, "exactly 16 MTD partitions", "no UBI device attached")

    # --- negative controls: kernel state ---------------------------------
    def test_A_rejects_ubi_not_in_ro_mode(self):
        self.add_expected_ubi()
        (self.root / "sys/class/ubi/ubi1/ro_mode").write_text("0\n")
        self.assertStageA(False, "ubi1 (tp_data): ro_mode is '0', not 1")

    def test_A_rejects_missing_or_malformed_ro_mode(self):
        for value in (None, "", "1 1", "yes", "01"):
            with self.subTest(ro_mode=value):
                self.reset()
                self.add_ubi(1, 13, ro=value)
                self.assertStageA(False, "ro_mode is")

    def test_A_rejects_malformed_or_missing_mtd_num(self):
        for value in (None, "", "abc", "13 15", "-1", "0x0d"):
            with self.subTest(mtd_num=value):
                self.reset()
                self.add_ubi(1, value)
                self.assertStageA(False, "mtd_num missing or malformed")

    def test_A_rejects_mtd_num_without_verified_partition(self):
        self.add_ubi(1, 42)
        self.assertStageA(False, "mtd_num=42 is not a verified MTD partition")

    def test_A_rejects_unexpected_ubi_attachment(self):
        for mtd, name in ((11, "rootfs"), (12, "rootfs_1"), (14, "radio"), (9, "0:ART")):
            with self.subTest(name=name):
                self.reset()
                self.add_expected_ubi()
                self.add_ubi(2, mtd)
                self.assertStageA(False, f"attached to unexpected MTD {mtd} ({name})")

    def test_A_rejects_two_devices_on_one_expected_partition(self):
        self.add_ubi(0, 13)
        self.add_ubi(1, 13)
        self.assertStageA(False, "more than one UBI device attached to tp_data")

    def test_A_rejects_writable_underlying_partition(self):
        self.add_expected_ubi()
        (self.root / "sys/class/mtd/mtd13/flags").write_text("0x400\n")
        self.assertStageA(False, "kernel-marked writable", "underlying mtd13 (tp_data) is writable")

    def test_A_rejects_malformed_mtd_flags(self):
        for value in ("", "0x", "1024", "0xZZ", "0x400 0x0", "0x00000000400"):
            with self.subTest(flags=value):
                self.reset()
                self.add_expected_ubi()
                (self.root / "sys/class/mtd/mtd15/flags").write_text(value + "\n")
                self.assertStageA(False, "MTD flags missing or malformed for mtd15")

    def test_A_rejects_partition_set_mismatch(self):
        (self.root / "sys/class/mtd/mtd14/name").write_text("tp_data\n")
        self.assertStageA(False, "MTD partition set mismatch", "tp_data(x2)", "radio(x0)")

    def test_A_rejects_unexpected_sysfs_entries(self):
        for entry in ("ubiX", "ubi0_x", "foo", "ubi1_0_1"):
            with self.subTest(entry=entry):
                self.reset()
                self.add_expected_ubi()
                (self.root / "sys/class/ubi" / entry).mkdir()
                self.assertStageA(False, f"unexpected UBI sysfs entry {entry}")
        self.reset()
        (self.root / "sys/class/mtd/mtdfoo").mkdir()
        self.assertStageA(False, "unexpected MTD sysfs entry mtdfoo")

    def test_A_rejects_orphan_volume_entry(self):
        (self.root / "sys/class/ubi/ubi5_0").mkdir()
        self.assertStageA(False, "UBI volume entry ubi5_* has no matching UBI device")

    def test_A_rejects_ubiblock_exposure(self):
        self.add_expected_ubi()
        (self.root / "sys/class/block/ubiblock1_0").mkdir()
        self.assertStageA(False, "UBI block device ubiblock1_0 exists")

    # --- negative controls: mounts ---------------------------------------
    def test_A_rejects_writable_ubi_backed_mount(self):
        self.add_ubi(0, 15)
        self.add_ubi(1, 13)
        self.add_mount("ubi1:tp_data /tmp/tp_data ubifs rw,relatime 0 0\n")
        self.assertStageA(False, "writable UBI-backed mount ubi1:tp_data")

    def test_A_rejects_mount_without_explicit_ro(self):
        self.add_ubi(1, 13)
        self.add_mount("ubi1:tp_data /tmp/tp_data ubifs relatime 0 0\n")
        self.assertStageA(False, "has no explicit ro option")

    def test_A_rejects_unexpected_or_ambiguous_ubi_mounts(self):
        cases = (
            ("ubi0:data /mnt ubifs ro 0 0\n", "device maps to 'data'"),
            ("ubi1:tp_data /overlay ubifs ro 0 0\n", "unexpected UBI mount ubi1:tp_data on /overlay"),
            ("ubi:tp_data /tmp/tp_data ubifs ro 0 0\n", "does not identify one UBI device"),
            ("/dev/ubiblock1_0 /rom squashfs ro 0 0\n", "unexpected UBI-backed squashfs mount"),
        )
        for line, needle in cases:
            with self.subTest(line=line):
                self.reset()
                self.add_ubi(0, 15)
                self.add_ubi(1, 13)
                self.add_mount(line)
                self.assertStageA(False, needle)

    def test_A_read_only_mount_alone_does_not_establish_safety(self):
        # A ro ubifs mount on a device whose kernel ro_mode is 0 must still fail.
        self.add_ubi(1, 13, ro="0")
        self.add_mount(TP_DATA_MOUNT)
        r = self.assertStageA(False, "ro_mode is '0', not 1")
        self.assertIn("device maps to 'no accepted device'", r.stdout)

    # --- negative controls: incomplete evidence --------------------------
    def test_A_rejects_ubi_without_verified_marker(self):
        for marker in (None, b"x\0", b""):
            with self.subTest(marker=marker):
                self.reset()
                self.add_expected_ubi()
                m = self.root / "proc/device-tree/ax23,ram-test-read-only"
                if marker is None:
                    m.unlink()
                else:
                    m.write_bytes(marker)
                self.assertStageA(False, "cannot be accepted: marker, RAM root, MTD set or command line not verified")

    def test_A_rejects_ubi_when_root_is_not_ram(self):
        self.add_expected_ubi()
        self.add_mount("overlayfs:/overlay / overlay rw,noatime 0 0\n")
        self.assertStageA(False, "not a recognized RAM root (overlay)", "cannot be accepted")

    def test_A_rejects_explicit_ubi_command_line(self):
        for arg in ("ubi.mtd=rootfs", "ubi.block=0,rootfs"):
            with self.subTest(arg=arg):
                self.reset()
                self.add_expected_ubi()
                (self.root / "proc/cmdline").write_text(f"console=ttyMSM0 {arg}\n")
                self.assertStageA(False, "requests ubi.mtd=/ubi.block=", "cannot be accepted")

    def test_A_fails_on_missing_evidence_sources(self):
        import shutil
        for rel, needle in (("proc/cmdline", "/proc/cmdline unreadable"),
                            ("sys/class/ubi", "UBI sysfs class missing"),
                            ("sys/class/block", "block sysfs class missing"),
                            ("sys/class/mtd", "MTD sysfs class missing"),
                            ("proc/mounts", "/proc/mounts unreadable")):
            with self.subTest(missing=rel):
                self.reset()
                target = self.root / rel
                shutil.rmtree(target) if target.is_dir() else target.unlink()
                self.assertStageA(False, needle)

    def test_collector_never_attaches_detaches_or_mounts(self):
        import re
        code = [l for l in SCRIPT.read_text().splitlines() if not l.lstrip().startswith("#")]
        body = "\n".join(code)
        self.assertIsNone(re.search(r"\b(ubiattach|ubidetach|ubimkvol|ubirmvol|ubiupdatevol|ubiformat|ubirename)\b", body))
        self.assertIsNone(re.search(r"(^|[;&|(]\s*)(u?mount|mtd|flash_erase|nandwrite)\s", body, re.M))

    def test_A_rejects_pending_stage4a_defaults(self):
        pending = self.root / "etc/uci-defaults/zz-stage4a-manual"
        pending.parent.mkdir(parents=True, exist_ok=True)
        pending.write_text("pending\n")
        r = self.run_stage("A")
        self.assertEqual(r.returncode, 1)
        self.assertIn("UCI-default script is still pending", r.stdout)

    def test_D_withholds_M1_when_wired_plane_is_incomplete(self):
        self.write_uci(manual="0")
        self.write_nss("NSS offload status: host\n  verdict: host stack\n")
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("DIRECT M1:", r.stdout)
        self.assertIn("M1 withheld", r.stdout)

    def test_D_accepts_direct_M1_only_before_ath11k(self):
        self.write_uci(manual="0")
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("DIRECT M1: MemAvailable=70000 kB", r.stdout)

    def test_D_rejects_applied_wifi_pbuf_extension(self):
        self.write_uci(manual="0")
        (self.root / "proc/sys/dev/nss/n2hcfg/extra_pbuf_core0").write_text("800000\n")
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("DIRECT M1:", r.stdout)
        self.assertIn("Wi-Fi pbuf extension was applied", r.stdout)

    def test_D_withholds_M1_when_pbuf_state_is_unreadable(self):
        self.write_uci(manual="0")
        (self.root / "proc/sys/dev/nss/n2hcfg/extra_pbuf_core0").unlink()
        r = self.run_stage("D")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("DIRECT M1:", r.stdout)

    def test_D_rejects_loaded_ath11k_as_M1(self):
        self.write_uci(manual="0")
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("DIRECT M1:", r.stdout)

    def test_C_rejects_existing_nft_flowtable(self):
        self.write_uci(manual="0")
        self.write_nft(" flowtable inet fw4 ft")
        r = self.run_stage("C")
        self.assertEqual(r.returncode, 1)
        self.assertIn("nft flowtable exists", r.stdout)

    def test_B_prints_but_does_not_execute_explicit_volatile_activation(self):
        r = self.run_stage("B")
        self.assertNotEqual(r.returncode, 0)  # manual flag remains 1 until operator action
        self.assertIn("uci -q set nss.general.manual_activation='0'", r.stdout)
        self.assertNotIn("switch_to_trunk", r.stdout)

    def test_E_F_require_core_then_verified_parameters_before_AHB(self):
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        self.assertEqual(self.run_stage("E", extra=self.m1_env()).returncode, 0)
        (self.root / "sys/module/ath11k/parameters/debug_mask").write_text("96\n")
        (self.root / "sys/module/ath11k/parameters/nss_offload").write_text("0\n")
        r = self.run_stage("F", extra=self.m1_env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("debug_mask is 0x60 (readback 96) before AHB probe", r.stdout)

    def test_F_rejects_ahb_debug_bit_that_oopses_ramtest2(self):
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        (self.root / "sys/module/ath11k/parameters/nss_offload").write_text("0\n")
        for mask in ("97", "1", "4294967295"):
            (self.root / "sys/module/ath11k/parameters/debug_mask").write_text(mask + "\n")
            r = self.run_stage("F", extra=self.m1_env())
            self.assertEqual(r.returncode, 1, mask)
            self.assertIn("sets 0x01 (ATH11K_DBG_AHB)", r.stdout)
        for mask in ("0x60", "0x61", "64"):
            (self.root / "sys/module/ath11k/parameters/debug_mask").write_text(mask + "\n")
            r = self.run_stage("F", extra=self.m1_env())
            self.assertEqual(r.returncode, 1, mask)
            self.assertIn("must read back", r.stdout)

    def test_F_rejects_wrong_debug_mask(self):
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        (self.root / "sys/module/ath11k/parameters/debug_mask").write_text("0\n")
        (self.root / "sys/module/ath11k/parameters/nss_offload").write_text("0\n")
        r = self.run_stage("F", extra=self.m1_env())
        self.assertEqual(r.returncode, 1)
        self.assertIn("debug_mask must read back", r.stdout)

    def test_G_requires_two_phys_after_AHB(self):
        (self.root / "proc/modules").write_text("ath11k_ahb 123 0 - Live 0\n")
        r = self.run_stage("G", extra=self.m1_env())
        self.assertEqual(r.returncode, 1)
        self.assertIn("found 0", r.stdout)

    def test_H_enforces_M2_and_wifi_offload_zero(self):
        (self.root / "proc/modules").write_text("ath11k_ahb 123 0 - Live 0\n")
        (self.root / "sys/class/ieee80211/phy0").mkdir()
        (self.root / "sys/class/ieee80211/phy1").mkdir()
        (self.root / "sys/module/ath11k/parameters/nss_offload").write_text("0\n")
        r = self.run_stage("H", extra=self.m1_env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (self.root / "proc/meminfo").write_text("MemTotal: 250000 kB\nMemAvailable: 15000 kB\n")
        r = self.run_stage("H", extra=self.m1_env())
        self.assertEqual(r.returncode, 1)
        self.assertIn("below 16 MiB", r.stdout)

    def test_I_is_read_only_and_never_activates(self):
        env = self.m1_env() | {
            "AX23_M2_KIB": "40000",
            "AX23_M2_IMAGE_SHA256": IMAGE,
            "AX23_M2_HARDWARE_REVISION": "AX23-EU-V2-family-C",
            "AX23_M2_CAPTURED_UTC": "2026-12-10T12:01:00Z",
        }
        r = self.run_stage("I", extra=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("this passive tool never activates Wi-Fi NSS", r.stdout)
        self.assertNotIn("modprobe", r.stdout)

    def test_J_cumulative_counters_remain_unknown_without_delta(self):
        self.write_nss(NSS_ACTIVE.replace("Wi-Fi:       host mode", "Wi-Fi:       NSS mode selected") +
                       "               firmware Wi-Fi data path, packets since boot, per radio:\n")
        r = self.run_stage("J", phase="after")
        self.assertEqual(r.returncode, 2)
        self.assertIn("counters are cumulative", r.stdout)
        self.assertIn("compare the before/after captures", r.stdout)

    # --- single-owner pbuf init: the running image decides what is right ---
    def write_pools(self, extra="802816", high="16336", wifi="0", init=True):
        d = self.root / "proc/sys/dev/nss/n2hcfg"
        for name, value in (("extra_pbuf_core0", extra), ("n2h_high_water_core0", high), ("n2h_wifi_pool_buf", wifi)):
            (d / name).write_text(value + "\n")
        if init:
            (self.root / "etc/init.d").mkdir(exist_ok=True)
            (self.root / "etc/init.d/qca-nss-pbuf").write_text("echo 'AX23-pbuf: writes-complete wifi=unchanged'\n")

    def test_D_accepts_single_owner_pools_on_the_wired_plane(self):
        self.write_uci(manual="0")
        self.write_pools()
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("single-owner pbuf init: extra=802816", r.stdout)

    def test_D_rejects_single_owner_image_with_unsized_or_wrong_pools(self):
        for kw in (dict(extra="0"), dict(extra="800000"), dict(high="8192"), dict(wifi="8192"), dict(high="")):
            with self.subTest(**kw):
                self.reset()
                self.write_uci(manual="0")
                self.write_pools(**kw)
                r = self.run_stage("D")
                self.assertEqual(r.returncode, 1)
                self.assertNotIn("DIRECT M1:", r.stdout)

    # --- NAND boots --------------------------------------------------------
    def make_nand(self, slot=11, idx="0", topology="dsa", autoload="0", offload="0", manual=None):
        (self.root / "proc/device-tree/ax23,ram-test-read-only").unlink()
        (self.root / "proc/mounts").write_text(
            "/dev/root /rom squashfs ro,relatime 0 0\n/dev/ubi0_2 /overlay ubifs rw,noatime 0 0\n"
            "overlayfs:/overlay / overlay rw,noatime 0 0\n")
        self.add_ubi(0, slot, ro="0", volumes=(0, 1, 2))
        (self.root / "sys/class/mtd" / f"mtd{slot}" / "flags").write_text("0x400\n")
        values = {"nss.general.topology": topology, "nss.general.wifi_autoload": autoload,
                  "nss.general.wifi_offload": offload, "nss.general.manual_activation": manual,
                  "firewall.@defaults[0].flow_offloading": "0", "firewall.@defaults[0].flow_offloading_hw": "0"}
        uci = self.root / "sbin/uci"
        uci.write_text('#!/bin/sh\ncase "$3" in\n' + "".join(
            f"'{k}') echo '{v}' ;;\n" for k, v in values.items() if v is not None) + "*) exit 1 ;;\nesac\n")
        env = self.root / "usr/sbin/fw_printenv"
        env.write_text(f"#!/bin/sh\necho {idx}\n")
        env.chmod(0o755)

    def test_A_nand_baseline_passes_and_is_labelled_nand(self):
        for slot, idx, name in ((11, "0", "rootfs"), (12, "1", "rootfs_1")):
            with self.subTest(slot=name):
                self.reset()
                self.make_nand(slot, idx)
                r = self.assertStageA(True, "evidence_class: NAND", f"running slot: {name} ", "flash is writable")
                self.assertNotIn("RAM-test DT marker present", r.stdout)

    def test_A_nand_baseline_rejects_unsafe_states(self):
        cases = (
            (dict(idx="1"), None, "does not select the running slot"),
            (dict(autoload="1"), None, "wifi_autoload is not 0"),
            (dict(topology=""), None, "topology is not dsa"),
            (dict(offload="1"), None, "wifi_offload is not explicitly 0"),
            ({}, "etc/uci-defaults/99-nss-topology", "99-nss-topology is still pending"),
            ({}, "etc/uci-defaults/zz-stage4a-manual", "zz-stage4a-manual is still pending"),
            ({}, "etc/nss/wifi-stage4a-gates", "a Stage 4a gate record exists"),
        )
        for kw, extra, needle in cases:
            with self.subTest(needle=needle):
                self.reset()
                self.make_nand(**kw)
                if extra:
                    (self.root / extra).parent.mkdir(parents=True, exist_ok=True)
                    (self.root / extra).write_text("x\n")
                self.assertStageA(False, needle)
        self.reset()
        self.make_nand()
        (self.root / "proc/modules").write_text("ath11k_ahb 1 0 - Live 0\n")
        self.assertStageA(False, "ath11k already loaded")
        self.reset()
        self.make_nand()
        self.add_ubi(1, 12, ro="0")
        self.assertStageA(False, "running slot is ambiguous")

    def test_A_ram_marker_on_a_nand_root_is_unknown_and_never_passes(self):
        self.make_nand()
        (self.root / "proc/device-tree/ax23,ram-test-read-only").write_bytes(MARKER)
        self.assertStageA(False, "evidence_class: UNKNOWN")

    def test_nand_M1_is_measured_labelled_and_not_usable_as_ram_evidence(self):
        self.make_nand()  # manual_activation is unset on a normal NAND boot
        self.write_pools()
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("DIRECT M1: MemAvailable=70000 kB evidence_class=NAND", r.stdout)
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        self.assertEqual(self.run_stage("E", extra=self.m1_env()).returncode, 1)  # class RAM
        self.assertEqual(self.run_stage("E", extra=self.m1_env() | {"AX23_M1_EVIDENCE_CLASS": "NAND"}).returncode, 0)

    def test_E_rejects_an_impossible_or_unclassified_M1(self):
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        for change in ({"AX23_M1_KIB": "250000"}, {"AX23_M1_EVIDENCE_CLASS": ""}):
            r = self.run_stage("E", extra=self.m1_env() | change)
            self.assertEqual(r.returncode, 1, r.stdout)

    def test_json_line_matches_the_text_result(self):
        self.write_uci(manual="0")
        for hw, code, result, m1 in (('fam "C" \\ x', 0, "PASS", 70000), ("C", 1, "FAIL", None)):
            if code:
                (self.root / "proc/modules").write_text("ath11k 1 0 - Live 0\n")
            r = self.run_stage("D", extra={"AX23_HARDWARE_REVISION": hw})
            self.assertEqual(r.returncode, code, r.stdout)
            line, = [l for l in r.stdout.splitlines() if l.startswith("JSON: ")]
            j = json.loads(line[6:])
            self.assertEqual((j["result"], j["measured_m1_kib"], j["measured_m2_kib"], j["evidence_class"], j["hardware"]),
                             (result, m1, None, "RAM", hw))
            self.assertEqual(j["fails"], sum(c["status"] == "FAIL" for c in j["checks"]))
            self.assertEqual(len(j["checks"]), sum(l.startswith(("PASS: ", "FAIL: ", "UNKNOWN: ", "NOT APPLICABLE: "))
                                                   for l in r.stdout.splitlines()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
