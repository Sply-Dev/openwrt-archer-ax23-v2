#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""check_nand_image.py on a synthetic sysupgrade image, and on spoiled copies of it."""
import hashlib
import io
import json
import lzma
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_compare_ramtest_fits import fdt  # noqa: E402  (the FDT writer)

TOP = Path(__file__).resolve().parents[2]
TOOL = TOP / "tools/nand/check_nand_image.py"
DIR = "sysupgrade-tplink_archer-ax23-v2"
REL = "6.18.55"
LABELS = ("0:SBL1 0:MIBIB 0:BOOTCONFIG 0:BOOTCONFIG1 0:QSEE 0:DEVCFG 0:CDT 0:APPSBLENV 0:APPSBL 0:ART 0:TRAINING "
          "rootfs rootfs_1 tp_data radio data").split()


def cells(*v):
    return struct.pack(f">{len(v)}I", *v)


def dtb(caps=True, mode=2, marker=False, hole=False, q6=b"qcom,ipq5018-wcss-sec-pil\0"):
    root = {"compatible": b"tplink,archer-ax23-v2\0qcom,ipq5018\0"}
    if marker:
        root["ax23,ram-test-read-only"] = b""
    mem = [(0x4b000000, 0x1400000), (0x4c400000, 0x1c00000 - (0x100000 if hole else 0))]
    radio = {"qcom,ath11k-fw-memory-mode": cells(mode), "status": b"okay\0"}
    wifi = dict(radio, **({"qcom,wlanredirect-enabled": b"", "qcom,wlan-dataplane-offload-enabled": b""} if caps else {}))
    return fdt(("", root, [
        ("reserved-memory", {}, [(f"m@{b:x}", {"reg": cells(0, b, 0, s), "no-map": b""}, []) for b, s in mem]),
        ("soc", {}, [("remoteproc@cd00000", {"compatible": q6}, []), ("wifi@c000000", wifi, []), ("wifi1@c000000", radio, []),
                     ("partitions", {}, [(f"partition@{i:x}", {"label": l.encode() + b"\0"}, []) for i, l in enumerate(LABELS)])]),
    ]))


def fit(rel=REL, bad_hash=False, **kw):
    k = lzma.compress(f"Linux version {rel} (t) #0 SMP\n".encode() + b"\0" * 64, format=lzma.FORMAT_ALONE)
    d = dtb(**kw)

    def img(name, data, props):
        value = b"x" * 20 if bad_hash else hashlib.sha1(data).digest()
        return (name, dict(props, data=data), [("hash-1", {"algo": b"sha1\0", "value": value}, [])])
    return fdt(("", {}, [("images", {}, [img("kernel-1", k, {"compression": b"lzma\0"}), img("fdt-1", d, {})]),
                         ("configurations", {"default": b"config-1\0"}, [("config-1", {"kernel": b"kernel-1\0", "fdt": b"fdt-1\0"}, [])])]))


@unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"), "squashfs-tools not installed")
class NandImage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.root = self.d / "root"
        self.put("etc/openwrt_release", "DISTRIB_REVISION='t'\n")
        self.put("etc/config/nss", "config nss 'general'\n")
        self.put("etc/init.d/qca-nss-pbuf", "staged init\n")
        self.put("etc/uci-defaults/30_uboot-envtools", "tplink,archer-ax23-v2)\n")
        self.put("etc/uci-defaults/98z-ax23-v08-nss-defaults", '#!/bin/sh\n[ "$(board_name)" = "tplink,archer-ax23-v2" ] || exit 0\n'
                 "uci -q set nss.general.wifi_offload='0'\nuci -q set nss.general.wifi_autoload='0'\nuci -q commit nss\n")
        for f in ("etc/init.d/ax23-boot-watchdog", "etc/rc.d/S15ax23-boot-watchdog", "usr/libexec/ax23-boot-watchdog",
                  "usr/sbin/ax23-confirm-boot", "lib/upgrade/platform.sh", "lib/upgrade/nand.sh"):
            self.put(f, f)
        for m in "qca-dwmac-nss qca-nss-drv qca-dsa-nss qca-nss-vlan ecm ath11k ath11k_ahb".split():
            self.put(f"lib/modules/{REL}/{m}.ko", m)
        for radio in ("IPQ5018", "QCN6122"):
            self.put(f"lib/firmware/ath11k/{radio}/hw1.0/board-2.bin", b"QCA-ATH11K-BOARD\0" + b"\0" * 24)
        self.put(f"lib/modules/{REL}/modules.builtin", "rtl8365mb.ko\nrealtek_dsa.ko\ntag_rtl8365mb_8021q.ko\n")
        for line in (TOP / "tools/ramtest/required-sources.txt").read_text().splitlines():
            if line.strip() and not line.startswith("#"):
                src, dst = line.split()
                self.put(dst, (TOP / src).read_bytes())
        self.put("../pbuf-init", "staged init\n")
        self.expect = {n: hashlib.sha256((self.root / p).read_bytes()).hexdigest() for n, p in (
            ("lib/upgrade/platform.sh", "lib/upgrade/platform.sh"), ("lib/upgrade/nand.sh", "lib/upgrade/nand.sh"),
            ("ath11k_ahb.ko", f"lib/modules/{REL}/ath11k_ahb.ko"))}
        for radio in ("IPQ5018", "QCN6122"):
            name = f"lib/firmware/ath11k/{radio}/hw1.0/board-2.bin"
            self.expect[name] = hashlib.sha256((self.root / name).read_bytes()).hexdigest()

    def put(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())

    def pack(self, control="BOARD=tplink_archer-ax23-v2\n", kernel=None, devices=("tplink,archer-ax23-v2",), extra=None):
        sq = self.d / "root.sqfs"
        sq.unlink(missing_ok=True)
        subprocess.run(["mksquashfs", str(self.root), str(sq), "-all-root", "-no-progress", "-quiet"], check=True, capture_output=True)
        img = self.d / "image.bin"
        with tarfile.open(img, "w") as t:
            top = tarfile.TarInfo(DIR)
            top.type = tarfile.DIRTYPE
            t.addfile(top)
            for name, data in [("CONTROL", control.encode()), ("kernel", kernel or fit()), ("root", sq.read_bytes())] + (extra or []):
                ti = tarfile.TarInfo(f"{DIR}/{name}")
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
        meta = b"\0" * 8 + json.dumps({"supported_devices": list(devices)}).encode()
        with img.open("ab") as f:
            f.write(meta + b"FWx0" + b"\0" * 4 + b"\1\0\0\0" + struct.pack(">I", len(meta) + 16))
        return img

    def run_tool(self, img, sha=None, pbuf=True, expect=None):
        cmd = [sys.executable, str(TOOL), str(img), "--sha256", sha or hashlib.sha256(img.read_bytes()).hexdigest()]
        if pbuf:
            cmd += ["--pbuf-init", str(self.d / "pbuf-init")]
        for k, v in (self.expect if expect is None else expect).items():
            cmd += ["--expect", f"{k}={v}"]
        return subprocess.run(cmd, text=True, capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))

    def assertOnlyFails(self, r, *needles):
        fails = [l for l in r.stdout.splitlines() if l.startswith("FAIL ")]
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(fails and all(any(n in f for n in needles) for f in fails), "\n".join(fails) + r.stderr)

    def test_intended_image_passes(self):
        r = self.run_tool(self.pack())
        self.assertEqual(r.returncode, 0, "\n".join(l for l in r.stdout.splitlines() if not l.startswith(("PASS", "OK"))) + r.stderr)

    def test_first_boot_failure_after_commit_is_rejected(self):
        script = self.root / "etc/uci-defaults/98z-ax23-v08-nss-defaults"
        script.write_text(script.read_text() + "exit 1\n")
        self.assertOnlyFails(self.run_tool(self.pack()), "first-boot script failed")

    def test_missing_or_invalid_board_container_is_rejected(self):
        expect = {k: v for k, v in self.expect.items() if not k.endswith("board-2.bin")}
        for radio in ("IPQ5018", "QCN6122"):
            with self.subTest(radio=radio):
                name = f"lib/firmware/ath11k/{radio}/hw1.0/board-2.bin"
                board = self.root / name
                original = board.read_bytes()
                board.unlink()
                self.assertOnlyFails(self.run_tool(self.pack(), expect=expect), f"{radio} board container")
                self.put(name, b"not a board container")
                self.assertOnlyFails(self.run_tool(self.pack(), expect=expect), f"{radio} board container")
                board.write_bytes(original)

    def test_board_provenance_requires_independent_inputs(self):
        expect = {k: v for k, v in self.expect.items() if not k.endswith("board-2.bin")}
        r = self.run_tool(self.pack(), expect=expect)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("UNVERIFIED --expect lib/firmware/ath11k/IPQ5018/", r.stdout)
        self.assertIn("UNVERIFIED --expect lib/firmware/ath11k/QCN6122/", r.stdout)

    def test_missing_inputs_are_incomplete_not_pass(self):
        img = self.pack()
        for kw, needle in ((dict(pbuf=False), "--pbuf-init"), (dict(expect={}), "ath11k_ahb.ko")):
            r = self.run_tool(img, **kw)
            self.assertEqual(r.returncode, 2, r.stdout)
            self.assertIn(needle, r.stdout)

    def test_container_is_checked(self):
        for kw, needles in ((dict(control="BOARD=tplink_archer-ax55-v1\n"), ["CONTROL names"]),
                            (dict(devices=("tplink,archer-ax55-v1",)), ["supported_devices"]),
                            (dict(extra=[("extra", b"x")]), ["tar holds exactly"])):
            with self.subTest(needles=needles):
                self.assertOnlyFails(self.run_tool(self.pack(**kw)), *needles)
        self.assertOnlyFails(self.run_tool(self.pack(), sha="0" * 64), "image sha256")
        img = self.pack()
        img.write_bytes(img.read_bytes()[:3000])
        self.assertEqual(self.run_tool(img).returncode, 1)

    def test_kernel_and_dtb_are_checked(self):
        for kw, needle in ((dict(caps=False), "capability"), (dict(mode=1), "memory mode"), (dict(marker=True), "RAM-test DTB"),
                           (dict(hole=True), "WCSS window"), (dict(q6=b"qcom,ipq5018-q6-mpd\0"), "wcss-sec-pil"),
                           (dict(rel="6.18.54"), "kernel release"), (dict(bad_hash=True), "sha1 matches")):
            with self.subTest(needle=needle):
                self.assertOnlyFails(self.run_tool(self.pack(kernel=fit(**kw))), needle)

    def test_rootfs_is_checked(self):
        cases = (
            ("etc/modules.d/ath11k-ahb", "ath11k_ahb\n", ["autoloaded"]),
            ("etc/hotplug.d/net/10-x", "modprobe ath11k_ahb\n", ["early userspace"]),
            ("etc/uci-defaults/zz-stage4a-manual", "true\n", ["RAM-test overlay"]),
            ("etc/nss/wifi-stage4a-gates", "result=PASS\n", ["gate record"]),
            ("etc/ax23-boot-confirmed", "x\n", ["watchdog confirmation"]),
            ("etc/init.d/qca-nss-pbuf", "other\n", ["installed scripts", "qca-nss-pbuf"]),
            ("usr/sbin/nss-dwmac-up", "old\n", ["installed scripts", "nss-dwmac-up"]),
            ("lib/upgrade/platform.sh", "old\n", ["platform.sh"]),
            (f"lib/modules/{REL}/ath11k_ahb.ko", "unpatched\n", ["ath11k_ahb.ko"]),
            (f"lib/modules/{REL}/modules.builtin", "realtek_dsa.ko\n", ["switch driver"]),
            (f"lib/modules/{REL}/ecm.ko", None, ["modules present once"]),
            ("usr/libexec/ax23-boot-watchdog", None, ["boot watchdog", "installed scripts", "usr/libexec/ax23-boot-watchdog"]),
        )
        for rel, data, needles in cases:
            with self.subTest(rel=rel):
                p = self.root / rel
                before = p.read_bytes() if p.exists() else None
                p.unlink(missing_ok=True) if data is None else self.put(rel, data)
                self.assertOnlyFails(self.run_tool(self.pack()), *needles)
                p.unlink(missing_ok=True) if before is None else self.put(rel, before)

    def test_autoload_must_not_pull_in_the_nss_driver(self):
        # v0.8.1-nand-test1: mt7915e -> mac80211 -> qca-nss-drv -> qca-dwmac-nss, about 6 s before init.d/nss.
        for m, deps in (("mt7915e", "mac80211,cfg80211"), ("mac80211", "cfg80211,qca-nss-drv"), ("qca-nss-drv", "qca-dwmac-nss")):
            self.put(f"lib/modules/{REL}/{m}.ko", f"\0license=GPL\0depends={deps}\0name={m}\0")
        self.put("etc/modules.d/nf-nat", "nf_nat\n")
        self.assertEqual(self.run_tool(self.pack()).returncode, 0)
        self.put("etc/modules.d/mt7915e", "mt7915e\n")
        r = self.run_tool(self.pack())
        self.assertOnlyFails(r, "pulls in the NSS driver")
        self.assertIn("mt7915e", r.stdout)

    def test_first_boot_must_commit_autoload_zero(self):
        rel = "etc/uci-defaults/98z-ax23-v08-nss-defaults"
        good = (self.root / rel).read_text()
        # The committed 99-nss-topology also writes it; without that file only 98z is left.
        self.put("etc/uci-defaults/99-nss-topology", "true\n")
        other = ("installed scripts", "etc/uci-defaults/99-nss-topology")
        for bad in (good.replace("uci -q set nss.general.wifi_autoload='0'\n", ""), good.replace("uci -q commit nss\n", "")):
            self.put(rel, bad)
            self.assertOnlyFails(self.run_tool(self.pack()), "first boot, ", *other)
        # Sply's first build: written only when the switch had bound.
        self.put(rel, good.replace("uci -q set nss.general.wifi_autoload='0'\n", ""))
        self.put("etc/uci-defaults/99-zz-late", "[ -e /sys/bus/mdio_bus/drivers/rtl8365mb-mdio/90000.mdio-1:1d ] && uci set nss.general.wifi_autoload='0'\nuci commit nss\n")
        r = self.run_tool(self.pack())
        self.assertOnlyFails(r, "first boot, switch not bound", "first boot, topology already saved", *other)
        self.assertIn("PASS first boot, switch bound", r.stdout)


if __name__ == "__main__":
    unittest.main()
