#!/usr/bin/env python3
"""Exercise the guarded fw4 shell path against its exact pinned source."""

import hashlib
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[2]
SOURCE_BLOB = "d9ac8a19fb6247661b5b8bc73e8c73fb91c6b826"
PATCH = ROOT / "package/patches/firewall4/100-nss-ecm-flowtable-guard.patch"
EXPERIMENT = ROOT / "package/nss/nss-tools/files/nss-wifi-experiment"
FLOWTABLE_RULESET = "table inet fw4 {\n flowtable ft { hook ingress priority 0; }\n}\n"
EMPTY_RULESET = "table inet fw4 {\n}\n"


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


class Fw4OwnershipGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = os.environ.get("AX23_FW4_SOURCE")
        if not source:
            raise unittest.SkipTest("set AX23_FW4_SOURCE to the pinned firewall4 root/sbin/fw4")
        cls.source = Path(source)
        data = cls.source.read_bytes()
        if git_blob_sha(data) != SOURCE_BLOB:
            raise AssertionError("fw4 source does not match OpenWrt 98b1185's pinned b6e5157 blob")
        cls.source_bytes = data

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ax23-fw4-guard-"))
        self.root = self.tmp / "root"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.fw4_path = self.root / "sbin/fw4"
        self.fw4_path.parent.mkdir(parents=True)
        self.fw4_path.write_bytes(self.source_bytes)
        result = subprocess.run(
            ["patch", "-p1", "-d", str(self.tmp), "-i", str(PATCH)],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        replacements = {
            "MAIN=/usr/share/firewall4/main.uc": f"MAIN={self.tmp}/main.uc",
            "LOCK=/var/run/fw4.lock": f"LOCK={self.root}/var/run/fw4.lock",
            "STATE=/var/run/fw4.state": f"STATE={self.root}/var/run/fw4.state",
            "NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner": f"NSS_ECM_FLOW_OWNER={self.root}/run/nss-ecm-flow-owner",
            "NSS_ECM_DEBUGFS=/sys/kernel/debug/ecm": f"NSS_ECM_DEBUGFS={self.tmp}/ecm",
        }
        text = self.fw4_path.read_text()
        for old, new in replacements.items():
            if old.startswith("NSS_ECM_DEBUGFS=") and old not in text:
                continue  # patches before the wired hand-over (negative control)
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        self.fw4_path.write_text(text)
        self.assertEqual(subprocess.run(["busybox", "ash", "-n", str(self.fw4_path)]).returncode, 0)

        self.state = self.root / "var/run/fw4.state"
        self.lock = self.root / "var/run/fw4.lock"
        self.marker = self.root / "run/nss-ecm-flow-owner"
        self.live = self.tmp / "live-flowtables"
        self.rules = self.tmp / "ruleset.nft"
        self.apply_log = self.tmp / "nft-apply.log"
        self.check_log = self.tmp / "nft-check.log"
        self.delete_log = self.tmp / "nft-delete.log"
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.live.write_text("")
        self.rules.write_text(EMPTY_RULESET)
        self._write_helpers()
        self.env = os.environ.copy()
        self.env.update({
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "NSS_TEST_RULESET": str(self.rules),
            "NSS_TEST_LIVE_FLOWTABLES": str(self.live),
            "NSS_TEST_APPLY_LOG": str(self.apply_log),
            "NSS_TEST_CHECK_LOG": str(self.check_log),
            "NSS_TEST_DELETE_LOG": str(self.delete_log),
            "NSS_TEST_STATE_PATH": str(self.state),
        })

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _write_helpers(self):
        utpl = self.bin / "utpl"
        utpl.write_text("""#!/bin/sh
set -eu
case "${ACTION:-}" in
  includes)
    # A firewall script include that creates its own flowtable.
    if [ "${NSS_TEST_SCRIPT_ADDS_FLOWTABLE:-0}" = 1 ]; then
      printf 'table inet custom {\n\tflowtable ft2 {\n\t}\n}\n' > "$NSS_TEST_LIVE_FLOWTABLES"
    fi
    exit 0 ;;
  start|print)
    if [ "${ACTION:-}" = start ] && [ "${NSS_TEST_CREATE_STATE:-0}" = 1 ]; then
      : > "$NSS_TEST_STATE_PATH"
    fi
    if [ -n "${NSS_TEST_HOLD_FILE:-}" ]; then
      : > "$NSS_TEST_HOLD_FILE"
      while [ ! -e "$NSS_TEST_RELEASE_FILE" ]; do sleep 0.02; done
    fi
    cat "$NSS_TEST_RULESET"
    ;;
esac
""")
        nft = self.bin / "nft"
        nft.write_text("""#!/bin/sh
set -eu
case "$1" in
  list)
    cat "$NSS_TEST_LIVE_FLOWTABLES"
    ;;
  -c)
    cat > "$NSS_TEST_CHECK_LOG"
    ;;
  -f)
    cat > "$NSS_TEST_APPLY_LOG"
    if grep -Eq '(^|[[:space:]])flowtable[[:space:]]' "$NSS_TEST_APPLY_LOG"; then
      printf 'table inet fw4 {\\n flowtable ft { hook ingress priority 0; }\\n}\\n' > "$NSS_TEST_LIVE_FLOWTABLES"
    else
      : > "$NSS_TEST_LIVE_FLOWTABLES"
    fi
    ;;
  delete)
    printf 'delete\\n' >> "$NSS_TEST_DELETE_LOG"
    : > "$NSS_TEST_LIVE_FLOWTABLES"
    ;;
  *) exit 2 ;;
esac
""")
        uci = self.bin / "uci"
        uci.write_text("""#!/bin/sh
set -eu
if [ "$1" = -q ]; then shift; fi
cmd="$1"; shift
# NSS_TEST_SCRIPT_INCLUDE=1: one include of type script. NSS_TEST_INCLUDE_TYPE:
# one anonymous include with that type, or with no type option when "none".
case "$cmd" in
  show)
    if [ "${NSS_TEST_SCRIPT_INCLUDE:-0}" = 1 ]; then printf 'firewall.custom=include\\n'; fi
    if [ -n "${NSS_TEST_INCLUDE_TYPE:-}" ]; then printf 'firewall.@include[0]=include\\nfirewall.@include[0].path=/etc/x\\n'; fi
    ;;
  get)
    if [ "${NSS_TEST_SCRIPT_INCLUDE:-0}" = 1 ] && [ "$1" = firewall.custom.type ]; then printf 'script\\n'
    elif [ "$1" = 'firewall.@include[0].type' ] && [ -n "${NSS_TEST_INCLUDE_TYPE:-}" ] && [ "$NSS_TEST_INCLUDE_TYPE" != none ]; then printf '%s\\n' "$NSS_TEST_INCLUDE_TYPE"
    else exit 1; fi
    ;;
  *) exit 2 ;;
esac
""")
        for path in (utpl, nft, uci):
            path.chmod(0o755)

    def run_fw4(self, action):
        return subprocess.run(
            ["busybox", "ash", str(self.fw4_path), action],
            env=self.env, text=True, capture_output=True, timeout=5,
        )

    def test_negative_control_flowtable_allowed_without_owner_marker(self):
        self.rules.write_text(FLOWTABLE_RULESET)
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("flowtable ft", self.apply_log.read_text())

    def test_owner_marker_blocks_flowtable_start(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.rules.write_text(FLOWTABLE_RULESET)
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NSS ECM owns flow acceleration", result.stderr)
        self.assertFalse(self.apply_log.exists())

    def test_owner_marker_blocks_existing_nft_flowtable(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.live.write_text("table ip existing { flowtable fast { hook ingress priority 0; } }\n")
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.apply_log.exists())

    def test_owner_marker_rejects_firewall_script_includes(self):
        self.marker.write_text("mode=experimental-wifi-nss\\n")
        self.state.write_text("previous-state\\n")
        self.env["NSS_TEST_SCRIPT_INCLUDE"] = "1"
        result = self.run_fw4("reload")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("type=script include can issue unguarded nft changes", result.stderr)
        self.assertFalse(self.apply_log.exists())

    def test_reload_refusal_restores_fw4_state(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.rules.write_text(FLOWTABLE_RULESET)
        self.state.write_text("previous-state\n")
        result = self.run_fw4("reload")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.state.read_text(), "previous-state\n")
        self.assertFalse(self.apply_log.exists())

    def test_restart_refusal_does_not_delete_active_firewall(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.rules.write_text(FLOWTABLE_RULESET)
        self.state.write_text("previous-state\n")
        result = self.run_fw4("restart")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.state.read_text(), "previous-state\n")
        self.assertFalse(self.delete_log.exists())
        self.assertFalse(self.apply_log.exists())

    def test_restart_with_owner_and_no_flowtable_keeps_atomic_check(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.state.write_text("previous-state\n")
        self.env["NSS_TEST_CREATE_STATE"] = "1"
        result = self.run_fw4("restart")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.check_log.exists())
        self.assertTrue(self.apply_log.exists())
        self.assertTrue(self.state.exists())
        self.assertFalse(self.delete_log.exists())

    def test_owner_marker_blocks_stop_and_flush(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.state.write_text("previous-state\n")
        for action in ("stop", "flush"):
            with self.subTest(action=action):
                result = self.run_fw4(action)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("NSS ECM flow ownership is armed", result.stderr)
                self.assertEqual(self.state.read_text(), "previous-state\n")
                self.assertFalse(self.delete_log.exists())

    def test_start_rechecks_owner_after_waiting_for_activation_lock(self):
        self.rules.write_text(FLOWTABLE_RULESET)
        with self.lock.open("w") as lock_file:
            fcntl.flock(lock_file, fcntl.LOCK_EX)
            process = subprocess.Popen(
                ["busybox", "ash", str(self.fw4_path), "start"],
                env=self.env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            time.sleep(0.15)
            self.assertIsNone(process.poll(), "fw4 should wait behind the activation lock")
            self.marker.write_text("mode=experimental-wifi-nss\n")
            fcntl.flock(lock_file, fcntl.LOCK_UN)
        stdout, stderr = process.communicate(timeout=3)
        self.assertNotEqual(process.returncode, 0, stdout + stderr)
        self.assertIn("NSS ECM owns flow acceleration", stderr)
        self.assertFalse(self.apply_log.exists())

    def test_restart_rechecks_owner_before_its_stop_and_start_sequence(self):
        self.rules.write_text(FLOWTABLE_RULESET)
        self.state.write_text("previous-state\n")
        with self.lock.open("w") as lock_file:
            fcntl.flock(lock_file, fcntl.LOCK_EX)
            process = subprocess.Popen(
                ["busybox", "ash", str(self.fw4_path), "restart"],
                env=self.env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            time.sleep(0.15)
            self.assertIsNone(process.poll(), "fw4 restart should wait behind the activation lock")
            self.marker.write_text("mode=experimental-wifi-nss\n")
            fcntl.flock(lock_file, fcntl.LOCK_UN)
        stdout, stderr = process.communicate(timeout=3)
        self.assertNotEqual(process.returncode, 0, stdout + stderr)
        self.assertIn("NSS ECM owns flow acceleration", stderr)
        self.assertEqual(self.state.read_text(), "previous-state\n")
        self.assertFalse(self.delete_log.exists())
        self.assertFalse(self.apply_log.exists())

    def test_reload_and_wifi_activation_serialize_on_the_same_lock(self):
        repo_run = self.root / "usr/sbin/nss-wifi-experiment"
        repo_run.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(EXPERIMENT, repo_run)
        (self.root / "lib/nss").mkdir(parents=True, exist_ok=True)
        (self.root / "lib/nss/functions.sh").write_text("nss_fw_version() { echo NSS.FW.12.2-156-MP.R; }\n")
        (self.root / "tmp").mkdir(exist_ok=True)
        (self.root / "tmp/uci.db").write_text(
            "firewall.@defaults[0].flow_offloading=0\n"
            "firewall.@defaults[0].flow_offloading_hw=0\n"
        )
        uci = self.bin / "uci"
        uci.write_text("""#!/bin/sh
set -eu
[ "$1" = -q ] && shift
cmd="$1"; shift
case "$cmd" in
  show) if [ "${NSS_TEST_SCRIPT_INCLUDE:-0}" = 1 ]; then printf 'firewall.custom=include\\n'; fi ;;
  get)
    if [ "${NSS_TEST_SCRIPT_INCLUDE:-0}" = 1 ] && [ "$1" = firewall.custom.type ]; then
      printf 'script\\n'
    else
      awk -F= -v key="$1" '$1 == key {sub(/^[^=]*=/, ""); print; found=1; exit} END {if (!found) exit 1}' "$NSS_WIFI_ROOT/tmp/uci.db"
    fi
    ;;
  *) exit 2 ;;
esac
""")
        uci.chmod(0o755)
        # Validate the installed fw4 guard marker while executing the same pinned
        # patched script with only the owner-marker path redirected into the fixture.
        fw4_process_path = self.tmp / "fw4-process"
        shutil.copy2(self.fw4_path, fw4_process_path)
        fw4_text = self.fw4_path.read_text()
        fixture_marker = f"NSS_ECM_FLOW_OWNER={self.root}/run/nss-ecm-flow-owner"
        self.assertEqual(fw4_text.count(fixture_marker), 1)
        self.fw4_path.write_text(fw4_text.replace(fixture_marker, "NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner"))
        hold = self.tmp / "utpl-entered"
        release = self.tmp / "utpl-release"
        self.rules.write_text(FLOWTABLE_RULESET)
        env_fw = self.env.copy()
        env_fw.update({"NSS_TEST_HOLD_FILE": str(hold), "NSS_TEST_RELEASE_FILE": str(release), "NSS_TEST_CREATE_STATE": "1"})
        fw = subprocess.Popen(["busybox", "ash", str(fw4_process_path), "start"], env=env_fw, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        deadline = time.time() + 3
        while not hold.exists() and time.time() < deadline:
            time.sleep(0.02)
        self.assertTrue(hold.exists(), "fw4 did not enter its locked render")
        env_arm = self.env.copy()
        env_arm["NSS_WIFI_ROOT"] = str(self.root)
        arm = subprocess.Popen(["sh", str(repo_run), "flow-arm"], env=env_arm, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(0.15)
        arm_status = arm.poll()
        if arm_status is not None:
            release.touch()
            fw_out, fw_err = fw.communicate(timeout=3)
            arm_out, arm_err = arm.communicate(timeout=3)
            self.fail(
                "flow-arm should wait for fw4's lock; "
                f"status={arm_status}; fw={fw_out!r}/{fw_err!r}; "
                f"arm={arm_out!r}/{arm_err!r}"
            )
        release.touch()
        fw_out, fw_err = fw.communicate(timeout=3)
        arm_out, arm_err = arm.communicate(timeout=3)
        self.assertEqual(fw.returncode, 0, fw_out + fw_err)
        self.assertNotEqual(arm.returncode, 0, arm_out + arm_err)
        self.assertIn("active nft flowtables detected", arm_out + arm_err)
        self.assertFalse(self.marker.exists())

    def test_flow_arm_refuses_preexisting_script_include(self):
        repo_run = self.root / "usr/sbin/nss-wifi-experiment"
        repo_run.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(EXPERIMENT, repo_run)
        (self.root / "lib/nss").mkdir(parents=True, exist_ok=True)
        (self.root / "lib/nss/functions.sh").write_text("nss_fw_version() { echo NSS.FW.12.2-156-MP.R; }\n")
        (self.root / "tmp").mkdir(exist_ok=True)
        (self.root / "tmp/uci.db").write_text(
            "firewall.@defaults[0].flow_offloading=0\n"
            "firewall.@defaults[0].flow_offloading_hw=0\n"
        )
        (self.root / "sbin/fw4").parent.mkdir(parents=True, exist_ok=True)
        (self.root / "sbin/fw4").write_text(
            "NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner\nguarded_start_locked() {\nserialized_restart() {\n"
        )
        self.env["NSS_TEST_SCRIPT_INCLUDE"] = "1"
        uci = self.bin / "uci"
        uci.write_text("""#!/bin/sh
set -eu
[ "$1" = -q ] && shift
cmd="$1"; shift
case "$cmd" in
  get)
    if [ "$1" = firewall.custom.type ]; then printf 'script\\n'; else awk -F= -v key="$1" '$1 == key {sub(/^[^=]*=/, ""); print; found=1; exit} END {if (!found) exit 1}' "$NSS_WIFI_ROOT/tmp/uci.db"; fi
    ;;
  show) printf 'firewall.custom=include\\n' ;;
  *) exit 2 ;;
esac
""")
        uci.chmod(0o755)
        result = subprocess.run(
            ["sh", str(repo_run), "flow-arm"], env={**self.env, "NSS_WIFI_ROOT": str(self.root)},
            text=True, capture_output=True, timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("type=script", result.stdout + result.stderr)
        self.assertFalse(self.marker.exists())


    # --- include bypasses (Dec 15 review) ---
    # F2: wired-only ECM (nss-dwmac-up writes mode=wired-ecm) refuses only flowtables.
    def test_wired_owner_refuses_luci_flow_offloading_reload(self):
        self.marker.write_text("mode=wired-ecm\n")
        self.rules.write_text(FLOWTABLE_RULESET)
        self.state.write_text("previous-state\n")
        result = self.run_fw4("reload")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("takes effect after a reboot, when ECM stays unloaded", result.stderr)
        self.assertEqual(self.state.read_text(), "previous-state\n")
        self.assertFalse(self.apply_log.exists())

    def test_wired_owner_refuses_flowtable_in_nftables_d(self):
        self.marker.write_text("mode=wired-ecm\n")
        d = self.nft_dir({"20-ft.nft": "flowtable ft { hook ingress priority 0; }\n"})
        self.rules.write_text(self.include_ruleset(f"{d}/*.nft"))
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.apply_log.exists())

    def test_wired_owner_keeps_script_includes_stop_and_flush(self):
        self.marker.write_text("mode=wired-ecm\n")
        self.env["NSS_TEST_SCRIPT_INCLUDE"] = "1"
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.apply_log.exists())
        for action in ("stop", "flush"):
            with self.subTest(action=action):
                self.state.write_text("previous-state\n")
                result = self.run_fw4(action)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unknown_owner_marker_keeps_strict_checks(self):
        self.marker.write_text("mode=wired-ecm-but-not-quite\n")
        self.env["NSS_TEST_SCRIPT_INCLUDE"] = "1"
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("type=script include", result.stderr)

    # Wired mode: a script include that creates a flowtable after the ruleset check.
    def ecm_debugfs(self, ipv6=True):
        d = self.tmp / "ecm"
        (d / "ecm_db").mkdir(parents=True)
        names = ["front_end_ipv4_stop", "ecm_db/defunct_all"] + (["front_end_ipv6_stop"] if ipv6 else [])
        for n in names:
            (d / n).write_text("0\n")
        return d

    def hand_over(self, ipv6):
        d = self.ecm_debugfs(ipv6)
        self.marker.write_text("mode=wired-ecm\n")
        self.env["NSS_TEST_SCRIPT_INCLUDE"] = "1"
        self.env["NSS_TEST_SCRIPT_ADDS_FLOWTABLE"] = "1"
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("handed flow acceleration to it until reboot", result.stderr)
        for n in ["front_end_ipv4_stop", "ecm_db/defunct_all"] + (["front_end_ipv6_stop"] if ipv6 else []):
            self.assertEqual((d / n).read_text().strip(), "1", n)
        self.assertFalse(self.marker.exists())

    def test_wired_script_flowtable_hands_ownership_to_the_flowtable(self):
        self.hand_over(ipv6=True)

    def test_wired_script_flowtable_hand_over_without_ipv6_front_end(self):
        self.hand_over(ipv6=False)

    def test_wired_script_flowtable_without_ecm_control_is_reported(self):
        self.marker.write_text("mode=wired-ecm\n")
        self.env["NSS_TEST_SCRIPT_INCLUDE"] = "1"
        self.env["NSS_TEST_SCRIPT_ADDS_FLOWTABLE"] = "1"
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("both own flow acceleration", result.stderr)
        self.assertTrue(self.marker.exists())

    def test_wired_script_without_flowtable_leaves_ecm_alone(self):
        d = self.ecm_debugfs()
        self.marker.write_text("mode=wired-ecm\n")
        self.env["NSS_TEST_SCRIPT_INCLUDE"] = "1"
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((d / "front_end_ipv4_stop").read_text(), "0\n")
        self.assertEqual(self.marker.read_text(), "mode=wired-ecm\n")

    def test_experimental_owner_never_hands_over(self):
        d = self.ecm_debugfs()
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.env["NSS_TEST_SCRIPT_ADDS_FLOWTABLE"] = "1"
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((d / "front_end_ipv4_stop").read_text(), "0\n")
        self.assertTrue(self.marker.exists())

    def include_ruleset(self, *paths):
        return "table inet fw4 {\n" + "".join(f'\tinclude "{p}"\n' for p in paths) + "}\n"

    def nft_dir(self, files):
        d = self.tmp / "nftables.d"
        d.mkdir(exist_ok=True)
        for name, body in files.items():
            (d / name).write_text(body)
        return d

    def test_owner_marker_rejects_include_without_type(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.env["NSS_TEST_INCLUDE_TYPE"] = "none"
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("type=script include", result.stderr)
        self.assertFalse(self.apply_log.exists())

    def test_owner_marker_allows_nftables_include_without_flowtable(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.env["NSS_TEST_INCLUDE_TYPE"] = "nftables"
        d = self.nft_dir({"10-custom.nft": "chain user_pre_input {\n type filter hook input priority -1;\n}\n"})
        self.rules.write_text(self.include_ruleset(f"{d}/*.nft"))
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.apply_log.exists())

    def test_owner_marker_blocks_flowtable_in_nftables_d(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        d = self.nft_dir({"10-custom.nft": "# example\n", "20-ft.nft": "flowtable ft {\n hook ingress priority 0; devices = { lan1 };\n}\n"})
        self.rules.write_text(self.include_ruleset(f"{d}/*.nft"))
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("20-ft.nft defines a flowtable", result.stderr)
        self.assertFalse(self.apply_log.exists())

    def test_negative_control_included_flowtable_allowed_without_owner_marker(self):
        d = self.nft_dir({"20-ft.nft": "flowtable ft { hook ingress priority 0; }\n"})
        self.rules.write_text(self.include_ruleset(f"{d}/*.nft"))
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_commented_flowtable_in_include_is_not_a_conflict(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        d = self.nft_dir({"10-custom.nft": "## no flowtable here\n# flowtable ft { hook ingress priority 0; }\n# include \"/x\"\n"})
        self.rules.write_text(self.include_ruleset(f"{d}/*.nft"))
        result = self.run_fw4("start")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_owner_marker_blocks_nested_include(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        d = self.nft_dir({"10-nest.nft": 'include "/tmp/elsewhere/*.nft"\n'})
        self.rules.write_text(self.include_ruleset(f"{d}/*.nft"))
        result = self.run_fw4("start")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("includes another file", result.stderr)

    def test_owner_marker_blocks_unverifiable_include_line(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        for line in ('include "/etc/my dir/*.nft"', "include /etc/x.nft", 'include "/a.nft" ; include "/b.nft"'):
            self.rules.write_text("table inet fw4 {\n\t" + line + "\n}\n")
            result = self.run_fw4("start")
            self.assertNotEqual(result.returncode, 0, line)
            self.assertIn("could not be verified", result.stderr, line)
        self.assertFalse(self.apply_log.exists())

    def test_reload_refused_by_included_flowtable_keeps_state(self):
        self.marker.write_text("mode=experimental-wifi-nss\n")
        self.state.write_text("previous-state\n")
        d = self.nft_dir({"20-ft.nft": "flowtable ft { hook ingress priority 0; }\n"})
        self.rules.write_text(self.include_ruleset(f"{d}/*.nft"))
        result = self.run_fw4("reload")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.state.read_text(), "previous-state\n")
        self.assertFalse(self.apply_log.exists())

    def test_flow_arm_refuses_include_without_type(self):
        repo_run = self.root / "usr/sbin/nss-wifi-experiment"
        repo_run.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(EXPERIMENT, repo_run)
        (self.root / "lib/nss").mkdir(parents=True, exist_ok=True)
        (self.root / "lib/nss/functions.sh").write_text("nss_fw_version() { echo NSS.FW.12.2-156-MP.R; }\n")
        (self.root / "sbin/fw4").write_text(
            "NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner\nguarded_start_locked() {\nserialized_restart() {\n"
        )
        uci = self.bin / "uci"
        uci.write_text("""#!/bin/sh
set -eu
[ "$1" = -q ] && shift
cmd="$1"; shift
case "$cmd" in
  get) case "$1" in firewall.@defaults*) printf '0\\n' ;; *) exit 1 ;; esac ;;
  show) printf 'firewall.@include[0]=include\\nfirewall.@include[0].path=/etc/firewall.custom\\n' ;;
  *) exit 2 ;;
esac
""")
        uci.chmod(0o755)
        result = subprocess.run(
            ["sh", str(repo_run), "flow-arm"], env={**self.env, "NSS_WIFI_ROOT": str(self.root)},
            text=True, capture_output=True, timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("script (default)", result.stdout + result.stderr)
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
