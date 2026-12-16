#!/usr/bin/env python3
"""TP-Link A/B sysupgrade (tplink,archer-ax23-v2) on a simulated MTD/UBI tree.

The pinned scripts in tests/fixtures/sysupgrade get patches/0029 and 0030 and
run platform_do_upgrade under BusyBox ash (OpenWrt's shell; the scripts use
ash substring expansion, so dash does not apply). Every device command is a
shell-function mock writing to a scratch tree, so no real MTD, UBI or U-Boot
environment is ever touched. AX23_SYSUPGRADE_UNPATCHED=1 runs the unpatched
scripts: the safety tests must then fail (negative control).
AX23_SYSUPGRADE_SKIP=0029 or 0030 leaves just that patch out.
"""
import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIX = REPO / "tests/fixtures/sysupgrade"
PATCHES = [REPO / "patches/0029-qualcommax-ipq50xx-ax23-ab-sysupgrade-fail-closed.patch",
           REPO / "patches/0030-base-files-nand-fail-tar-upgrade-on-write-error.patch"]
UNPATCHED = os.environ.get("AX23_SYSUPGRADE_UNPATCHED") == "1"
PLATFORM = "target/linux/qualcommax/ipq50xx/base-files/lib/upgrade/platform.sh"
UPG = "package/base-files/files/lib/upgrade"
# /proc/mtd of the AX23 v2 DTS (ipq5018-archer-ax23-v2.dts), names quoted as the kernel prints them
MTD = ["0:SBL1", "0:MIBIB", "0:BOOTCONFIG", "0:BOOTCONFIG1", "0:QSEE", "0:DEVCFG", "0:CDT", "0:APPSBLENV",
       "0:APPSBL", "0:ART", "0:TRAINING", "rootfs", "rootfs_1", "tp_data", "radio", "data"]

# Mocks: each records what it did in $AXR/log; reboot ends the run like reboot -f does.
MOCKS = r'''
slot_of() { local n; n=$(cat "$AXR/sys/class/ubi/$1/mtd_num"); sed -n "s/^mtd$n: [0-9a-f]* [0-9a-f]* \"\(.*\)\"$/\1/p" "$AXR/proc/mtd"; }
ubi_of() { local d; d=${1##*/}; echo "${d%%_*}"; }
log() { echo "$*" >> "$AXR/log"; }
reboot() { log REBOOT; exit 0; }
umount() {
	[ "$1" = -a ] && { log "UMOUNT -a"; return 0; }
	[ -f "$AXR/state/mounted" ] || return 1
	mkdir -p "$AXR/saved/$(cat "$AXR/state/mounted")"; mv "$1"/* "$AXR/saved/$(cat "$AXR/state/mounted")/" 2>/dev/null
	rm -f "$AXR/state/mounted"
}
mount() {
	[ -e "$AXR/state/mount_fail" ] && return 1
	local dev; eval "dev=\${$(($# - 1))}"; local u; u=$(ubi_of "$dev")
	echo "$(slot_of "$u")" > "$AXR/state/mounted"; log "MOUNT $(slot_of "$u") ${dev##*/}"
}
mknod() { :; }
ubiblock() { :; }
ubiformat() { log "UBIFORMAT $*"; }
fw_printenv() {
	[ "$1" = -n ] && shift
	[ "$1" = tp_boot_idx ] || return 1
	[ -e "$AXR/state/env_fail" ] && return 1
	[ -f "$AXR/state/tp" ] || return 1
	cat "$AXR/state/tp"
}
fw_setenv() {
	[ -e "$AXR/state/setenv_fail" ] && return 1
	log "SETENV $1=$2"
	[ -e "$AXR/state/setenv_lost" ] || echo "$2" > "$AXR/state/tp"
}
mkvoldir() { # ubiN id name
	mkdir -p "$AXR/sys/class/ubi/$1_$2"; echo "$3" > "$AXR/sys/class/ubi/$1_$2/name"; echo "1:1" > "$AXR/sys/class/ubi/$1_$2/dev"
}
ubiattach() {
	local m n=0
	case "$1" in -m) m=$2 ;; --mtdn=*) m=${1#--mtdn=} ;; *) return 1 ;; esac
	while [ -d "$AXR/sys/class/ubi/ubi$n" ]; do n=$((n + 1)); done
	mkdir -p "$AXR/sys/class/ubi/ubi$n"; echo "$m" > "$AXR/sys/class/ubi/ubi$n/mtd_num"; echo "1:1" > "$AXR/sys/class/ubi/ubi$n/dev"
	mkvoldir "ubi$n" 0 kernel; mkvoldir "ubi$n" 1 rootfs; mkvoldir "ubi$n" 2 rootfs_data
	log "ATTACH $(slot_of "ubi$n")"
}
ubirmvol() {
	local u; u=$(ubi_of "$1"); shift
	local name; case "$1" in -N) name=$2 ;; --name=*) name=${1#--name=} ;; esac
	local v; for v in "$AXR/sys/class/ubi/${u}"_*; do [ "$(cat "$v/name")" = "$name" ] && rm -rf "$v"; done
	log "RMVOL $(slot_of "$u") $name"
}
ubimkvol() {
	local u; u=$(ubi_of "$1"); local name=$3 id=0
	while [ -d "$AXR/sys/class/ubi/${u}_$id" ]; do id=$((id + 1)); done
	mkvoldir "$u" "$id" "$name"; log "MKVOL $(slot_of "$u") $name"
}
ubiupdatevol() {
	local v=${1##*/} u; u=$(ubi_of "$1"); local name; name=$(cat "$AXR/sys/class/ubi/$v/name")
	local got; got=$(wc -c | tr -d ' ')
	log "WRITE $(slot_of "$u") $name $got"
	[ "$(cat "$AXR/state/update_fail" 2>/dev/null)" = "$name" ] && return 1
	[ "$got" = "$3" ]
}
'''


def sysupgrade_tar(root_bytes=b"hsqs" + b"R" * 2000, kernel=b"\xd0\x0d\xfe\xed" + b"K" * 1000, board=True):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        d = "sysupgrade-tplink_archer-ax23-v2/" if board else "x/"
        di = tarfile.TarInfo(d); di.type = tarfile.DIRTYPE; di.mode = 0o755; t.addfile(di)
        for name, data in (("CONTROL", b"BOARD=tplink_archer-ax23-v2\n"), ("kernel", kernel), ("root", root_bytes)):
            ti = tarfile.TarInfo(d + name); ti.size = len(data); t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def bootconfig(primaryboot):
    b = bytearray(336)
    b[0:4] = bytes.fromhex("a0a1a2a3"); b[332:336] = bytes.fromhex("b0b1b2b3"); b[8] = 1
    b[12:12 + 6] = b"rootfs"; b[12 + 16] = primaryboot
    return bytes(b)


class AbSysupgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sums = (FIX / "SHA256SUMS").read_text().split("\n")
        for line in filter(None, sums):
            h, name = line.split(maxsplit=1)
            assert hashlib.sha256((FIX / name.lstrip("*")).read_bytes()).hexdigest() == h, name
        cls.ash = shutil.which("busybox")
        if not cls.ash:
            raise unittest.SkipTest("BusyBox is required: the upgrade scripts are ash scripts")
        cls.src = Path(tempfile.mkdtemp())
        shutil.copytree(FIX, cls.src / "s")
        if not UNPATCHED:
            for p in PATCHES:  # AX23_SYSUPGRADE_SKIP=0030 leaves one patch out (negative control)
                if os.environ.get("AX23_SYSUPGRADE_SKIP") and p.name.startswith(os.environ["AX23_SYSUPGRADE_SKIP"]):
                    continue
                subprocess.run(["patch", "-s", "-p1", "-i", str(p)], cwd=cls.src / "s", check=True)
        lib = cls.src / "lib"; (lib / "functions").mkdir(parents=True)
        rew = [(". /lib/functions/bootconfig.sh", '. "$AXR/lib/functions/bootconfig.sh"'),
               (". /lib/functions.sh", '. "$AXR/lib/functions.sh"'), ("/proc/", "$AXR/proc/"),
               ("/sys/class/ubi", "$AXR/sys/class/ubi"), ("/dev/mtd", "$AXR/dev/mtd"), ("/dev/$", "$AXR/dev/$"),
               ("/tmp/", "$AXR/tmp/")]
        for src, dst in ((PLATFORM, "platform.sh"), (f"{UPG}/nand.sh", "nand.sh"), (f"{UPG}/common.sh", "common.sh"),
                         ("lib/functions.sh", "functions.sh"), ("lib/functions/bootconfig.sh", "functions/bootconfig.sh")):
            t = (cls.src / "s" / src).read_text()
            for a, b in rew:
                t = t.replace(a, b)
            (lib / dst).write_text(t)

    def run_upgrade(self, tp="0", active="rootfs", attached=None, root_ubi=0, cmdline=None, flags=(), bc=None,
                    tar=None, env=None, board="tplink,archer-ax23-v2"):
        r = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, r, True)
        shutil.copytree(self.src / "lib", r / "lib")
        for d in ("proc", "dev", "tmp", "state", "sys/class/ubi"):
            (r / d).mkdir(parents=True, exist_ok=True)
        # MR80X v2 takes its table from SMEM: the kernel parser lower-cases every name
        names = [n.lower() for n in MTD] if board == "mercusys,mr80x-v2" else MTD
        (r / "proc/mtd").write_text("dev:    size   erasesize  name\n" + "".join(
            f'mtd{i}: 00040000 00020000 "{n}"\n' for i, n in enumerate(names) if n not in (env or {}).get("drop_mtd", ())))
        (r / "proc/cmdline").write_text(cmdline if cmdline is not None else
                                        f"console=ttyMSM0,115200n8 root=/dev/ubiblock{root_ubi}_1 coherent_pool=2M\n")
        if tp is not None:
            (r / "state/tp").write_text(tp + "\n")
        for f in flags:
            k, _, v = f.partition("=")
            (r / "state" / k).write_text(v)
        if bc is not None:
            (r / f"dev/mtd{MTD.index('0:BOOTCONFIG')}").write_bytes(bc)
        (r / "fw.bin").write_bytes(tar if tar is not None else sysupgrade_tar())
        (r / "tmp/sysupgrade.tgz").write_bytes(b"settings")
        attached = [active] if attached is None else attached
        script = ['AXR="$1"', MOCKS, '. "$AXR/lib/functions.sh"', '. "$AXR/lib/common.sh"',
                  '. "$AXR/lib/nand.sh"', '. "$AXR/lib/platform.sh"', f'board_name() {{ echo {board}; }}']
        for slot in attached:  # running slot(s) first, then the auto-attached "data"
            script.append(f'ubiattach -m {MTD.index(slot)} >/dev/null; : > "$AXR/log"')
        if root_ubi is not None and attached and root_ubi != 0:
            script.append(f'mv "$AXR/sys/class/ubi/ubi0" "$AXR/sys/class/ubi/ubi{root_ubi}"')
        script.append(f'ubiattach -m {MTD.index("data")} >/dev/null; : > "$AXR/log"')
        script.append('[ -n "${UPGRADE_ENV:-}" ] && export $UPGRADE_ENV')
        script.append('platform_do_upgrade "$AXR/fw.bin"; log FELL-THROUGH')
        (r / "run.sh").write_text("\n".join(script) + "\n")
        e = dict(os.environ, UPGRADE_ENV=" ".join((env or {}).get("vars", ())))
        p = subprocess.run([self.ash, "ash", str(r / "run.sh"), str(r)], capture_output=True, text=True, env=e,
                           timeout=60)
        log = (r / "log").read_text().splitlines() if (r / "log").exists() else []
        tp_after = (r / "state/tp").read_text().strip() if (r / "state/tp").exists() else None
        saved = sorted(x.name for x in (r / "saved").iterdir()) if (r / "saved").exists() else []
        return p.stdout + p.stderr, log, tp_after, saved

    def assert_untouched(self, log, active, out):
        for verb in ("WRITE", "RMVOL", "MKVOL", "UBIFORMAT", "MOUNT"):
            self.assertFalse([l for l in log if l.startswith(f"{verb} {active} ")], f"{verb} on running {active}\n{out}")

    def assert_failed_safely(self, res, tp_before, active):
        out, log, tp, _ = res
        self.assert_untouched(log, active, out)
        self.assertEqual(tp, tp_before, out)
        self.assertIn("sysupgrade failed", out)
        self.assertNotIn("FELL-THROUGH", log)

    # --- normal A/B operation ---
    def test_active_slot0_writes_slot1(self):
        out, log, tp, saved = self.run_upgrade(tp="0", active="rootfs")
        self.assert_untouched(log, "rootfs", out)
        self.assertIn("WRITE rootfs_1 rootfs 2004", log, out)
        self.assertIn("WRITE rootfs_1 kernel 1004", log, out)
        self.assertEqual((tp, saved), ("1", ["rootfs_1"]), out)
        self.assertIn("sysupgrade successful", out)

    def test_active_slot1_writes_slot0(self):
        out, log, tp, saved = self.run_upgrade(tp="1", active="rootfs_1")
        self.assert_untouched(log, "rootfs_1", out)
        self.assertIn("WRITE rootfs rootfs 2004", log, out)
        self.assertEqual((tp, saved), ("0", ["rootfs"]), out)

    def test_settings_saved_before_slot_flip(self):
        out, log, _, _ = self.run_upgrade(tp="0", active="rootfs")
        self.assertLess(log.index("MOUNT rootfs_1 ubi2_2"), log.index("SETENV tp_boot_idx=1"), out)

    def test_bootconfig_primaryboot0_proceeds(self):
        out, log, tp, _ = self.run_upgrade(tp="0", bc=bootconfig(0))
        self.assertEqual(tp, "1", out)

    # --- active-slot identity ---
    def test_missing_environment_on_slot1_never_writes_slot1(self):
        self.assert_failed_safely(self.run_upgrade(tp="1", active="rootfs_1", flags=("env_fail",)), "1", "rootfs_1")

    def test_absent_variable_aborts(self):
        self.assert_failed_safely(self.run_upgrade(tp=None, active="rootfs_1"), None, "rootfs_1")

    def test_env_disagrees_with_attached_slot(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", active="rootfs_1"), "0", "rootfs_1")

    def test_both_slots_attached_is_ambiguous(self):
        res = self.run_upgrade(tp="0", attached=["rootfs", "rootfs_1"])
        self.assert_failed_safely(res, "0", "rootfs")
        self.assert_untouched(res[1], "rootfs_1", res[0])

    def test_no_slot_attached_is_ambiguous(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", attached=[], root_ubi=None), "0", "rootfs")

    def test_root_on_other_ubi_device(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", cmdline="root=/dev/ubiblock3_1\n"), "0", "rootfs")

    def test_malformed_tp_boot_idx(self):
        for bad in ("2", "", "01", "1 0", "x"):
            with self.subTest(tp=bad):
                self.assert_failed_safely(self.run_upgrade(tp=bad, active="rootfs"), bad, "rootfs")

    def test_missing_target_mtd(self):
        res = self.run_upgrade(tp="0", active="rootfs", env={"drop_mtd": ("rootfs_1",)})
        self.assert_failed_safely(res, "0", "rootfs")

    def test_use_current_partition_refused(self):
        res = self.run_upgrade(tp="1", active="rootfs_1", env={"vars": ("UPGRADE_OPT_USE_CURR_PART=1",)})
        self.assert_failed_safely(res, "1", "rootfs_1")

    def test_bootconfig_primaryboot1_aborts(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", bc=bootconfig(1)), "0", "rootfs")

    # --- board-specific partition names ---
    def test_mr80x_lowercase_primaryboot1_aborts(self):
        res = self.run_upgrade(tp="0", bc=bootconfig(1), board="mercusys,mr80x-v2")
        self.assert_failed_safely(res, "0", "rootfs")
        self.assertIn("primaryboot=1 in 0:bootconfig", res[0])

    def test_mr80x_lowercase_primaryboot0_proceeds(self):
        out, log, tp, _ = self.run_upgrade(tp="0", bc=bootconfig(0), board="mercusys,mr80x-v2")
        self.assertIn("WRITE rootfs_1 rootfs 2004", log, out)
        self.assertEqual(tp, "1", out)
        self.assertNotIn("WARNING", out)

    def test_ax23_uppercase_primaryboot0_is_checked(self):
        out = self.run_upgrade(tp="0", bc=bootconfig(0))[0]
        self.assertNotIn("WARNING", out)
        out = self.run_upgrade(tp="0", bc=b"\0" * 336)[0]
        self.assertIn("0:BOOTCONFIG is not a valid bootconfig", out)

    # --- write, restore and selector failures (incl. interruption at each stage) ---
    def test_rootfs_write_failure_keeps_selector(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", flags=("update_fail=rootfs",)), "0", "rootfs")

    def test_kernel_write_failure_keeps_selector(self):
        self.assert_failed_safely(self.run_upgrade(tp="1", active="rootfs_1", flags=("update_fail=kernel",)),
                                  "1", "rootfs_1")

    def test_truncated_image_fails(self):
        full = sysupgrade_tar()
        self.assert_failed_safely(self.run_upgrade(tp="0", tar=full[:len(full) // 2]), "0", "rootfs")

    def test_image_without_board_directory_fails(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", tar=sysupgrade_tar(board=False)), "0", "rootfs")

    def test_settings_restore_failure_keeps_selector(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", flags=("mount_fail",)), "0", "rootfs")

    def test_selector_write_failure(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", flags=("setenv_fail",)), "0", "rootfs")

    def test_selector_readback_mismatch(self):
        self.assert_failed_safely(self.run_upgrade(tp="0", flags=("setenv_lost",)), "0", "rootfs")

    # --- other boards are not routed through this branch ---
    def test_other_board_unaffected(self):
        out, log, tp, _ = self.run_upgrade(tp="1", board="tplink,archer-ax55-v1",
                                           cmdline="ubi.mtd=rootfs_1 root=/dev/ubiblock0_1\n", active="rootfs_1")
        self.assertIn("WRITE rootfs rootfs 2004", log, out)


if __name__ == "__main__":
    unittest.main()
