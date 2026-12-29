#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline provenance gate for a packaged AX23 v2 NAND sysupgrade image.

  check_nand_image.py <sysupgrade.bin> --sha256 HEX --pbuf-init FILE
                      --expect lib/upgrade/platform.sh=FILE|HEX
                      --expect lib/upgrade/nand.sh=FILE|HEX
                      --expect ath11k_ahb.ko=FILE|HEX
                      --expect lib/firmware/ath11k/IPQ5018/hw1.0/board-2.bin=FILE|HEX
                      --expect lib/firmware/ath11k/QCN6122/hw1.0/board-2.bin=FILE|HEX
                      [--keep DIR]

Reads the exact file that would be flashed: tar layout, CONTROL, sysupgrade
metadata, the squashfs root and the kernel FIT with its DTB. The image's own NSS
uci-defaults run here in a sandbox directory with a stub uci, to see what the
first boot commits. It proves package contents only, never that the image boots.

The installed boot scripts' failure paths have their own test:
  AX23_ROOTFS=<DIR>/rootfs package/nss/nss-tools/tests/ax23-boot-paths.test.py

--expect ath11k_ahb.ko takes the module from the build whose mac80211 source was
checked for 999-999-06; the binary alone does not show that patch.

Exit: 0 every check passed, 1 a check failed, 2 an input was not given
(UNVERIFIED; do not flash on it), 64 usage. Needs unsquashfs.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
BOARD_DIR = "sysupgrade-tplink_archer-ax23-v2"
BOARD = "tplink,archer-ax23-v2"
BOARD_FILES = tuple(f"lib/firmware/ath11k/{radio}/hw1.0/board-2.bin" for radio in ("IPQ5018", "QCN6122"))
REQUIRED_EXPECT = ("lib/upgrade/platform.sh", "lib/upgrade/nand.sh", "ath11k_ahb.ko", *BOARD_FILES)
BUILTIN = ("rtl8365mb.ko", "realtek_dsa.ko", "tag_rtl8365mb_8021q.ko")
MODULES = ("qca-dwmac-nss", "qca-nss-drv", "qca-dsa-nss", "qca-nss-vlan", "ecm", "ath11k", "ath11k_ahb")
FORBIDDEN = ("etc/uci-defaults/zz-*", "etc/nss/wifi-stage4a-gates", "etc/nss/wifi-experiment-config.backup",
             "etc/nss/takeover-attempts", "etc/ax23-boot-confirmed")
WATCHDOG = ("etc/init.d/ax23-boot-watchdog", "etc/rc.d/S15ax23-boot-watchdog", "usr/libexec/ax23-boot-watchdog",
            "usr/sbin/ax23-confirm-boot")


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, TOP / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


inputs = load("check_build_inputs", "tools/ramtest/check_build_inputs.py")
refb = load("check_refb_ramtest", "tools/ramtest/check-refb-ramtest.py")
fits = load("compare_ramtest_fits", "tools/ramtest/compare_ramtest_fits.py")
check = refb.check  # one PASS/FAIL list for this tool and the reused checks
UNVERIFIED = []


def sha(data):
    return hashlib.sha256(data).hexdigest()


def metadata(blob):
    """fwtool trailer: 16 bytes 'FWx0', crc32, type, pad, size (8-byte header included); type 1 is JSON."""
    end = len(blob)
    while end >= 16 and blob[end - 16:end - 12] == b"FWx0":
        size = int.from_bytes(blob[end - 4:end], "big")
        if size < 24 or size > end:
            break
        if blob[end - 8] == 1:
            return json.loads(blob[end - size + 8:end - 16])
        end -= size
    return None


def container(image, out):
    with tarfile.open(image) as t:
        members = t.getmembers()
        names = sorted(m.name.rstrip("/") for m in members)
        want = sorted([BOARD_DIR] + [f"{BOARD_DIR}/{n}" for n in ("CONTROL", "kernel", "root")])
        ok = names == want and all(m.isdir() if m.name.rstrip("/") == BOARD_DIR else m.isreg() for m in members)
        check(ok, f"tar holds exactly {BOARD_DIR}/{{CONTROL,kernel,root}} (found {names})")
        if not ok:
            return None
        parts = {n: t.extractfile(f"{BOARD_DIR}/{n}").read() for n in ("CONTROL", "kernel", "root")}
    check(parts["CONTROL"].decode(errors="replace").strip() == f"BOARD={BOARD_DIR[len('sysupgrade-'):]}",
          f"CONTROL names the board ({parts['CONTROL']!r})")
    try:
        meta = metadata(Path(image).read_bytes()) or {}
    except ValueError:
        meta = {}
    check(meta.get("supported_devices") == [BOARD], f"metadata supported_devices is only {BOARD} ({meta.get('supported_devices')})")
    print(f"INFO metadata version {meta.get('version')}")
    (out / "root.sqfs").write_bytes(parts["root"])
    return parts


def unsquash(out):
    root = out / "rootfs"
    r = subprocess.run(["unsquashfs", "-no-progress", "-d", str(root), str(out / "root.sqfs")], text=True, capture_output=True)
    # Without root the only expected error is the /dev/console device node.
    errors = [l for l in r.stderr.splitlines() if l.strip() and "/dev/console" not in l]
    ok = r.returncode in (0, 2) and not errors and (root / "etc/openwrt_release").is_file()
    check(ok, f"squashfs root unpacks completely ({errors[:2] or 'no errors'})")
    return root if ok else None


def nss_autoload(root):
    """modules.d files whose modules depend, directly or not, on the NSS driver or its glue."""
    def name(s):
        return s.replace("-", "_")
    deps = {}
    for p in root.glob("lib/modules/*/*.ko"):
        m = re.search(rb"\0depends=([^\0]+)", p.read_bytes())
        deps[name(p.stem)] = [name(d) for d in m[1].decode().split(",")] if m else []
    hits = []
    for f in sorted([*root.glob("etc/modules-boot.d/*"), *root.glob("etc/modules.d/*")]):
        todo, seen = [name(l.split()[0]) for l in f.read_text().splitlines() if l.strip()], set()
        while todo:
            m = todo.pop()
            if m not in seen:
                seen.add(m)
                todo += deps.get(m, [])
        if seen & {"qca_nss_drv", "qca_dwmac_nss"}:
            hits.append(f.name)
    return hits


# uci with a staged and a committed copy, one file per option.
UCI_STUB = r'''
uci() {
	[ "$1" != -q ] || shift
	case "$1" in
	get) if [ -e "$U/staged/$2" ]; then cat "$U/staged/$2"; else cat "$U/committed/$2" 2>/dev/null; fi ;;
	set) echo "${2#*=}" | sed "s/^'//;s/'\$//" > "$U/staged/${2%%=*}" ;;
	commit) for f in "$U/staged/${2:-}"*; do [ ! -e "$f" ] || mv "$f" "$U/committed/"; done ;;
	esac
}
board_name() { echo tplink,archer-ax23-v2; }
logger() { :; }
'''


def first_boot(root):
    """What wifi_autoload/wifi_offload are committed to after the image's first-boot scripts."""
    scripts = [p for p in sorted((root / "etc/uci-defaults").glob("*"))
               if p.is_file() and "nss.general." in p.read_text(errors="replace")]
    for name, bound, saved in (("switch bound", True, ""), ("switch not bound", False, ""),
                               ("topology already saved", False, "dsa")):
        with tempfile.TemporaryDirectory() as td:
            box = Path(td)
            for d in ("staged", "committed", "sys/bus/mdio_bus/drivers/rtl8365mb-mdio", "etc", "tmp", "proc"):
                (box / d).mkdir(parents=True)
            if bound:
                (box / "sys/bus/mdio_bus/drivers/rtl8365mb-mdio/90000.mdio-1:1d").touch()
            if saved:
                (box / "committed/nss.general.topology").write_text(saved + "\n")
            for p in scripts:
                text = re.sub(r"(?m)^\s*\. /lib/\S+$", ":", p.read_text(errors="replace"))
                text = re.sub(r"(?<![\w./}])/(sys|etc|tmp|proc)/", rf"{box}/\1/", text)
                result = subprocess.run(["sh"], input=UCI_STUB + text, text=True, capture_output=True, timeout=30, cwd=box,
                                        env={"PATH": os.environ["PATH"], "U": str(box), "AX23_NSS_INIT": "/bin/true"})
                # The committed AX23 topology script deliberately returns 1
                # when the switch has not bound, so UCI defaults retries it.
                deferred = p.name == "99-nss-topology" and name == "switch not bound" and result.returncode == 1
                check(result.returncode == 0 or deferred,
                      f"first-boot script failed: {p.name} ({name}, exit {result.returncode})")
            got = {k: (box / f"committed/nss.general.{k}").read_text().strip()
                   if (box / f"committed/nss.general.{k}").exists() else None for k in ("wifi_autoload", "wifi_offload")}
            check(got["wifi_autoload"] == "0" and got["wifi_offload"] in (None, "0"), f"first boot, {name}: commits wifi_autoload=0 and no wifi_offload=1 ({got})")


def rootfs(root, pbuf_init, expect):
    for name in BOARD_FILES:
        p = root / name
        data = p.read_bytes() if p.is_file() else b""
        check(len(data) > 32 and data.startswith(b"QCA-ATH11K-BOARD\0"),
              f"{name.split('/')[3]} board container is present with ath11k magic")
    if pbuf_init:
        check(inputs.cmd_rootfs(root, pbuf_init) == 0, "installed scripts equal the committed sources and the staged pbuf init")
    else:
        check(inputs.cmd_rootfs(root) == 0, "installed scripts equal the committed sources")
        UNVERIFIED.append("--pbuf-init (staged qca-nss-pbuf init)")

    for name in REQUIRED_EXPECT:
        if name not in expect:
            UNVERIFIED.append(f"--expect {name}=")
    for name, want in expect.items():
        found = list(root.glob(f"lib/modules/*/{name}")) if name.endswith(".ko") else [root / name]
        have = sha(found[0].read_bytes()) if len(found) == 1 and found[0].is_file() else None
        check(have == want, f"/{name} sha256 {have and have[:12]} == expected {want[:12]}")

    refb.ath11k_load_safety(root)
    refb.ath11k_early_userspace_load_safety(root)
    refb.check(*refb.wifi_offload_default(root))
    # The glue writes a GMAC bus register when it loads. init.d/nss loads it with eth0 down; kmodloader runs with
    # eth0 still up from preinit, an order no hardware run has covered.
    early = nss_autoload(root)
    check(not early, f"no autoloaded module pulls in the NSS driver before init.d/nss ({early or 'none'})")
    first_boot(root)
    hits = sorted(str(p.relative_to(root)) for pattern in FORBIDDEN for p in root.glob(pattern))
    check(not hits, f"no RAM-test overlay, gate record, NSS start record or pre-set watchdog confirmation ({hits or 'none'})")

    builtin = {Path(l).name for f in root.glob("lib/modules/*/modules.builtin") for l in f.read_text().split()}
    missing = [m for m in BUILTIN if m not in builtin]
    check(not missing, f"switch driver and 8021q tagger are built in (missing: {missing or 'none'})")
    absent = [m for m in MODULES if len(list(root.glob(f"lib/modules/*/{m}.ko"))) != 1]
    check(not absent, f"NSS, ECM and ath11k modules present once (missing: {absent or 'none'})")
    kernels = [p.name for p in (root / "lib/modules").iterdir()] if (root / "lib/modules").is_dir() else []
    check(len(kernels) == 1, f"one module tree ({kernels})")

    env = root / "etc/uci-defaults/30_uboot-envtools"
    check(env.is_file() and re.search(r"tplink,archer-ax23-v2", env.read_text(errors="replace")) is not None
          or "0:APPSBLENV" in "".join(p.read_text() for p in root.glob("etc/fw_env.config")),
          "fw_printenv/fw_setenv are configured for the AX23 v2")
    lost = [w for w in WATCHDOG if not (root / w).exists() and not (root / w).is_symlink()]
    check(not lost, f"boot watchdog is installed and enabled (missing: {lost or 'none'})")
    return kernels[0] if len(kernels) == 1 else None


def u32(b):
    return int.from_bytes(b, "big")


def kernel(blob, release):
    try:
        nodes, _ = fits.parse_fdt(blob)
        conf = nodes["/configurations"]["default"].rstrip(b"\0").decode()
        fdt, _ = fits.parse_fdt(nodes["/images/" + nodes[f"/configurations/{conf}"]["fdt"].rstrip(b"\0").decode()]["data"])
        knode = nodes["/images/" + nodes[f"/configurations/{conf}"]["kernel"].rstrip(b"\0").decode()]
        image = fits.decompress_kernel(knode)[1]
    except Exception as e:  # any parse error is a failed artifact
        check(False, f"kernel FIT and DTB parse ({type(e).__name__}: {e})")
        return
    for path, props in nodes.items():
        m = re.match(r"(/images/[^/]+)/hash", path)
        if m and props.get("algo", b"").rstrip(b"\0") == b"sha1":
            check(hashlib.sha1(nodes[m[1]]["data"]).digest() == props["value"], f"FIT {m[1]} sha1 matches its data")
    banner = re.search(rb"Linux version (\S+) [^\n\0]*", image)
    check(banner is not None and banner[1].decode() == release, f"kernel release {banner and banner[1].decode()} == module tree {release}")
    check(BOARD.encode() in fdt["/"].get("compatible", b"").split(b"\0"), "DTB compatible names the board")
    check("ax23,ram-test-read-only" not in fdt["/"], "DTB is not a RAM-test DTB")
    have = {k for props in fdt.values() for k in props}
    caps = {"qcom,wlanredirect-enabled", "qcom,wlan-dataplane-offload-enabled"}
    check(caps <= have, f"DTB has both NSS capability properties (missing: {sorted(caps - have) or 'none'})")
    modes = [u32(p["qcom,ath11k-fw-memory-mode"]) for p in fdt.values()
             if "qcom,ath11k-fw-memory-mode" in p and p.get("status", b"okay\0") == b"okay\0"]
    check(modes == [2, 2], f"both radios use firmware memory mode 2 ({modes})")
    # Candidate A: one gap-free, no-map 48 MiB WCSS window.
    res = sorted((u32(p["reg"][4:8]), u32(p["reg"][12:16]), "no-map" in p, n) for n, p in fdt.items()
                 if n.startswith("/reserved-memory/") and len(p.get("reg", b"")) == 16)
    overlap = [b[3] for a, b in zip(res, res[1:]) if a[0] + a[1] > b[0]]
    check(res and not overlap, f"reserved-memory regions do not overlap ({overlap or 'none'})")
    pos = 0x4b000000
    for base, size, nomap, _ in res:
        if base == pos and nomap and pos < 0x4e000000:
            pos += size
    check(pos == 0x4e000000, f"WCSS window 0x4b000000-0x4e000000 is gap-free and no-map (reached {pos:#x})")
    q6 = [p for n, p in fdt.items() if n.endswith("/remoteproc@cd00000")]
    check(len(q6) == 1 and q6[0].get("compatible") == b"qcom,ipq5018-wcss-sec-pil\0", "Q6 root PD uses wcss-sec-pil")
    labels = [p["label"].rstrip(b"\0").decode() for n, p in fdt.items() if "/partitions/partition@" in n and "label" in p]
    check(len(labels) == 16 and {"rootfs", "rootfs_1", "0:APPSBLENV"} <= set(labels), f"16 NAND partitions ({len(labels)})")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--sha256", required=True)
    ap.add_argument("--pbuf-init")
    ap.add_argument("--expect", action="append", default=[], metavar="PATH=FILE|HEX")
    ap.add_argument("--keep", help="unpack here (must not exist) and keep the files")
    try:
        a = ap.parse_args(argv)
        expect = {}
        for item in a.expect:
            name, _, want = item.partition("=")
            if not re.fullmatch(r"[0-9a-f]{64}", want):
                want = sha(Path(want).read_bytes())
            expect[name.lstrip("/")] = want
    except (OSError, SystemExit) as e:
        if isinstance(e, SystemExit) and e.code == 0:
            raise
        print(f"usage error: {e}", file=sys.stderr)
        return 64
    refb.FAIL.clear()
    UNVERIFIED.clear()
    with tempfile.TemporaryDirectory(prefix="ax23-nand-") as td:
        out = Path(td)
        if a.keep:
            out = Path(a.keep)
            out.mkdir(parents=True)
        have = sha(Path(a.image).read_bytes())
        check(have == a.sha256.lower(), f"image sha256 {have}")
        parts = root = None
        try:
            parts = container(a.image, out)
        except tarfile.TarError as e:
            check(False, f"image is a readable sysupgrade tar ({e})")
        if parts:
            root = unsquash(out)
        if root:
            kernel(parts["kernel"], rootfs(root, a.pbuf_init, expect))
    for u in UNVERIFIED:
        print(f"UNVERIFIED {u} was not given")
    if refb.FAIL:
        print(f"RESULT: FAIL ({len(refb.FAIL)} checks)")
        return 1
    if UNVERIFIED:
        print("RESULT: INCOMPLETE")
        return 2
    print("RESULT: PASS (package contents only; not evidence that the image boots)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
