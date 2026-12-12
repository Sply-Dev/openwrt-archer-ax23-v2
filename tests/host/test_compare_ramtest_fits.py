#!/usr/bin/env python3
"""Host tests for tools/ramtest/compare_ramtest_fits.py on synthetic FIT pairs.

FITs are built here from scratch (FDT writer, newc cpio, xz/zstd initramfs
inside an lzma kernel) so the tests need no firmware and contain none.
"""
import json
import lzma
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools/ramtest/compare_ramtest_fits.py"
ARM = b"#!/bin/sh\nuci set nss.general.wifi_offload=1\nuci set nss.general.manual_activation=0\nexit 0\n"


def fdt(root):
    """root = (name, {prop: bytes}, [children])"""
    strings, offs, st = bytearray(), {}, bytearray()

    def soff(n):
        if n not in offs:
            offs[n] = len(strings)
            strings.extend(n.encode() + b"\0")
        return offs[n]

    def pad():
        while len(st) % 4:
            st.append(0)

    def node(n):
        name, props, kids = n
        st.extend(struct.pack(">I", 1) + name.encode() + b"\0")
        pad()
        for k, v in props.items():
            st.extend(struct.pack(">III", 3, len(v), soff(k)) + v)
            pad()
        for c in kids:
            node(c)
        st.extend(struct.pack(">I", 2))

    node(root)
    st.extend(struct.pack(">I", 9))
    so = 40 + 16
    total = so + len(st) + len(strings)
    hdr = struct.pack(">10I", 0xd00dfeed, total, so, so + len(st), 40, 17, 16, 0, len(strings), len(st))
    return hdr + b"\0" * 16 + bytes(st) + bytes(strings)


def cpio(files):
    out = bytearray()

    def ent(name, mode, body):
        nb = name.encode() + b"\0"
        h = "070701" + "".join(f"{x:08x}" for x in (1, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(nb), 0))
        out.extend(h.encode() + nb)
        while len(out) % 4:
            out.append(0)
        out.extend(body)
        while len(out) % 4:
            out.append(0)

    for name, (mode, body) in files.items():
        ent(name, mode, body)
    ent("TRAILER!!!", 0, b"")
    return bytes(out)


BASE = {".": (0o40755, b""), "etc": (0o40755, b""), "etc/uci-defaults": (0o40755, b""),
        "usr/sbin/nss-dwmac-up": (0o100755, b"#!/bin/sh\necho up\n"), "etc/config/nss": (0o100644, b"config nss general\n")}


def kernel(files, banner=b"Linux version 6.18.55 (test) #0 SMP\n", comp="xz"):
    ramfs = cpio(files)
    if comp == "xz":
        blob = lzma.compress(ramfs, format=lzma.FORMAT_XZ)
    else:
        blob = subprocess.run(["zstd", "-q", "-c"], input=ramfs, capture_output=True, check=True).stdout
    image = b"MZ" + b"\0" * 62 + banner + b"\0" * 100 + blob + b"\0" * 64 + b"tail"
    return lzma.compress(image, format=lzma.FORMAT_ALONE)


def dtb(marker=True, extra=b""):
    props = {"compatible": b"tplink,archer-ax23-v2\0"}
    if marker:
        props["ax23,ram-test-read-only"] = b""
    return fdt(("", props, [("partitions", {"x": extra or b"\0"}, [])]))


def fit(files=BASE, banner=b"Linux version 6.18.55 (test) #0 SMP\n", dt=None, conf_fdt=b"fdt-1\0", ts=1, comp="xz"):
    k = kernel(files, banner, comp)
    d = dt if dt is not None else dtb()
    return fdt(("", {"timestamp": struct.pack(">I", ts), "description": b"ramtest\0"}, [
        ("images", {}, [
            ("kernel-1", {"data": k, "compression": b"lzma\0", "type": b"kernel\0"},
             [("hash-1", {"value": b"k" * 20, "algo": b"sha1\0"}, [])]),
            ("fdt-1", {"data": d, "type": b"flat_dt\0"}, [("hash-1", {"value": b"d" * 20, "algo": b"sha1\0"}, [])])]),
        ("configurations", {"default": b"config-1\0"}, [("config-1", {"kernel": b"kernel-1\0", "fdt": conf_fdt}, [])])]))


class CompareFits(unittest.TestCase):
    def run_pair(self, off, on, *extra):
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td) / "off.itb", Path(td) / "on.itb"
            a.write_bytes(off)
            b.write_bytes(on)
            j = Path(td) / "r.json"
            r = subprocess.run([sys.executable, str(TOOL), str(a), str(b), "--json", str(j), *extra],
                               capture_output=True, text=True, timeout=120)
            rep = json.loads(j.read_text()) if j.exists() else None
            return r, rep

    def test_identical_pair_notes_missing_overlay(self):
        r, rep = self.run_pair(fit(), fit(ts=2))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("NOTE: no allowed (overlay) difference", r.stdout)
        self.assertTrue(rep["image_prefix_identical"])
        self.assertEqual(rep["initramfs"]["kind"], ["xz", "xz"])

    def test_arm_overlay_only_is_equivalent_and_previewed(self):
        on = dict(BASE, **{"etc/uci-defaults/99-ax23-wifi-nss-arm": (0o100644, ARM)})
        r, rep = self.run_pair(fit(), fit(on))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("ALLOWED added: etc/uci-defaults/99-ax23-wifi-nss-arm", r.stdout)
        self.assertIn("| uci set nss.general.wifi_offload=1", r.stdout)
        self.assertIn("RESULT: EQUIVALENT", r.stdout)
        self.assertNotIn("preview", json.dumps(rep))

    def test_change_outside_overlay_fails(self):
        on = dict(BASE, **{"etc/uci-defaults/99-arm": (0o100644, ARM),
                           "usr/sbin/nss-dwmac-up": (0o100755, b"#!/bin/sh\necho patched\n")})
        r, rep = self.run_pair(fit(), fit(on))
        self.assertEqual(r.returncode, 1)
        self.assertIn("DISALLOWED changed: usr/sbin/nss-dwmac-up", r.stdout)
        on2 = dict(BASE)
        on2["etc/config/nss"] = (0o100600, BASE["etc/config/nss"][1])  # mode only
        r, _ = self.run_pair(fit(), fit(on2))
        self.assertEqual(r.returncode, 1)
        self.assertIn("DISALLOWED changed: etc/config/nss", r.stdout)

    def test_custom_allowance(self):
        on = dict(BASE, **{"etc/nss/gate": (0o100644, b"gate\n")})
        self.assertEqual(self.run_pair(fit(), fit(on))[0].returncode, 1)
        r, _ = self.run_pair(fit(), fit(on), "--allow", "etc/nss/*")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_dtb_banner_and_fit_tree_differences_fail(self):
        r, _ = self.run_pair(fit(), fit(dt=dtb(extra=b"\1")))
        self.assertEqual(r.returncode, 1)
        self.assertIn("/images/fdt-1 data differs", r.stdout)
        r, _ = self.run_pair(fit(), fit(banner=b"Linux version 6.18.56 (test) #0 SMP\n"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("banner differs", r.stdout)
        r, _ = self.run_pair(fit(), fit(conf_fdt=b"fdt-2\0"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("FIT difference outside kernel data: /configurations/config-1:fdt", r.stdout)
        r, _ = self.run_pair(fit(dt=dtb(marker=False)), fit(dt=dtb(marker=False)))
        self.assertEqual(r.returncode, 0)
        self.assertIn("RAM-test marker", r.stdout)

    def test_unparsable_and_usage(self):
        r, _ = self.run_pair(b"not a fit", fit())
        self.assertEqual(r.returncode, 2)
        self.assertIn("UNKNOWN", r.stdout)
        self.assertEqual(subprocess.run([sys.executable, str(TOOL), "x"], capture_output=True).returncode, 64)

    @unittest.skipUnless(shutil.which("zstd"), "zstd CLI not installed")
    def test_zstd_initramfs_like_openwrt(self):
        on = dict(BASE, **{"etc/uci-defaults/99-arm": (0o100644, ARM)})
        r, rep = self.run_pair(fit(comp="zstd"), fit(on, comp="zstd"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(rep["initramfs"]["kind"], ["zstd", "zstd"])
        r, _ = self.run_pair(fit(comp="zstd"), fit(comp="zstd"), "--zstd", "/nonexistent/zstd")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
