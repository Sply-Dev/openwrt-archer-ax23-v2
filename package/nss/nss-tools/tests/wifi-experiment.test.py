#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the reboot-only AX23 Wi-Fi NSS control against realistic fixtures."""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "files" / "nss-wifi-experiment"
BOARD = "tplink,archer-ax23-v2"


class WifiExperimentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.state = self.root / "uci.json"
        self.commit_fail = self.root / "fail-next-commit"
        self.initial = {
            "nss.general.enabled": "1",
            "nss.general.wifi_offload": "0",
            "nss.general.manual_activation": "1",
            "nss.general.wifi_autoload": "0",
            "nss.general.mem_profile": "auto",
            "pbuf.opt.memory_profile": "256",
            "firewall.@defaults[0].flow_offloading": "0",
            "firewall.@defaults[0].flow_offloading_hw": "0",
        }
        self.write_state(self.initial)
        self.write_executable(
            self.bin / "uci",
            """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
if args and args[0] == '-q': args = args[1:]
state_path = Path(os.environ['NSS_TEST_STATE'])
state = json.loads(state_path.read_text())
cmd = args[0]
if cmd == 'get':
    key = args[1]
    if key not in state: raise SystemExit(1)
    print(state[key])
elif cmd == 'show':
    package = args[1] if len(args) > 1 else ''
    for key, value in state.items():
        if key.startswith(package + '.') and key.count('.') == package.count('.') + 1 and value == 'include':
            print(f'{key}=include')
elif cmd == 'set':
    key, value = args[1].split('=', 1)
    state[key] = value
    state_path.write_text(json.dumps(state, sort_keys=True))
elif cmd == 'delete':
    if (Path(os.environ['NSS_TEST_ROOT']) / 'fail-delete').exists(): raise SystemExit(1)
    state.pop(args[1], None)
    state_path.write_text(json.dumps(state, sort_keys=True))
elif cmd == 'commit':
    fail = Path(os.environ['NSS_TEST_ROOT']) / 'fail-next-commit'
    if fail.exists():
        fail.unlink()
        raise SystemExit(1)
    with (Path(os.environ['NSS_TEST_ROOT']) / 'commit.log').open('a') as f: f.write(args[1] + '\\n')
else:
    raise SystemExit(2)
""",
        )
        self.write_executable(
            self.bin / "nft",
            """#!/bin/sh
if [ -e "$NSS_TEST_ROOT/nft-wait" ]; then
    touch "$NSS_TEST_ROOT/nft-entered"
    while [ ! -e "$NSS_TEST_ROOT/nft-release" ]; do sleep 0.02; done
fi
if [ -e "$NSS_TEST_ROOT/nft-fail" ]; then exit 1; fi
if [ -e "$NSS_TEST_ROOT/nft-flowtable" ]; then
    echo ' flowtable test { hook ingress priority 0; }'
fi
exit 0
""",
        )
        self.write_executable(
            self.bin / "hexdump",
            """#!/usr/bin/env python3
import sys
from pathlib import Path
print(Path(sys.argv[-1]).read_bytes().hex(), end='')
""",
        )
        self.mkdir("lib/nss")
        self.mkdir("sbin")
        self.mkdir("usr/sbin")
        self.mkdir("run")
        self.write(
            "sbin/fw4",
            "NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner\nguarded_start_locked() {\nserialized_restart() {\n",
        )
        (self.path("lib/nss/functions.sh")).write_text(
            "nss_fw_version() { echo NSS.FW.12.2-156-MP.R; }\n"
        )
        self.write("tmp/sysinfo/board_name", BOARD + "\n")
        self.write("proc/meminfo", "MemTotal: 260000 kB\nMemAvailable: 60000 kB\n")
        self.write("proc/modules", "")
        self.write("sys/kernel/debug/qca-dwmac-nss/status", "state=started\n")
        self.write("sys/module/ath11k/parameters/nss_offload", "0\n")
        self.write("sys/firmware/devicetree/base/soc0/nss@40000000/qcom,wlanredirect-enabled", "")
        self.write("sys/firmware/devicetree/base/soc0/nss@40000000/qcom,wlan-dataplane-offload-enabled", "")
        for i in range(2):
            self.write(
                f"sys/firmware/devicetree/base/soc0/wifi@{i}/qcom,ath11k-fw-memory-mode",
                bytes((0, 0, 0, 2)),
            )
            self.mkdir(f"sys/class/ieee80211/phy{i}")
        self.write("proc/sys/dev/nss/n2hcfg/extra_pbuf_core0", "802816\n")
        self.write("proc/sys/dev/nss/n2hcfg/n2h_high_water_core0", "16336\n")
        self.write("proc/sys/dev/nss/n2hcfg/n2h_wifi_pool_buf", "0\n")
        self.write(
            "etc/nss/wifi-stage4a-gates",
            "result=PASS\nboard=" + BOARD + "\nartifact_sha256=" + "a" * 64 + "\nm1_kib=37888\nm2_kib=16384\n",
        )
        self.env = os.environ.copy()
        self.env["NSS_WIFI_ROOT"] = str(self.root)
        self.env["NSS_TEST_ROOT"] = str(self.root)
        self.env["NSS_TEST_STATE"] = str(self.state)
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env.get("PATH", "")

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, rel):
        return self.root / rel

    def mkdir(self, rel):
        self.path(rel).mkdir(parents=True, exist_ok=True)

    def write(self, rel, content):
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content)
        return p

    @staticmethod
    def write_executable(path, content):
        path.write_text(content)
        path.chmod(0o755)

    def read_state(self):
        return json.loads(self.state.read_text())

    def write_state(self, state):
        self.state.write_text(json.dumps(state, sort_keys=True))

    def set_datapath_counters(self, ipq=True, qcn=True):
        records = []
        if ipq:
            records.append('{"radio":"IPQ5018/0","tx_sent":1}')
        if qcn:
            records.append('{"radio":"QCN6122/0","rx_delivered":1}')
        self.write("usr/sbin/nss-status", "#!/bin/sh\n[ \"$1\" = -j ] || exit 2\ncat \"$NSS_TEST_ROOT/nss-status.json\"\n")
        self.path("usr/sbin/nss-status").chmod(0o755)
        self.write("nss-status.json", "[" + ",".join(records) + "]\n")
        self.write("run/nss-wifi-experiment.state", "initialized_waiting_for_traffic\n")

    def run_script(self, action, *args):
        return subprocess.run(
            [shutil.which("sh") or "sh", str(SCRIPT), action, *args],
            env=self.env,
            text=True,
            capture_output=True,
            timeout=10,
        )

    def test_prepare_explicitly_arms_next_boot_and_backs_up_user_values(self):
        result = self.run_script("prepare")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        state = self.read_state()
        self.assertEqual(state["nss.general.wifi_offload"], "1")
        self.assertEqual(state["nss.general.wifi_activation"], "experimental")
        self.assertEqual(state["nss.general.manual_activation"], "0")
        self.assertEqual(state["nss.general.wifi_autoload"], "1")
        backup = self.path("etc/nss/wifi-experiment-config.backup")
        self.assertTrue(backup.is_file())
        if os.name != "nt":
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertIn("manual_activation=1", backup.read_text())
        self.assertIn("wifi_autoload=0", backup.read_text())
        self.assertEqual(self.path("run/nss-wifi-experiment.state").read_text().strip(), "reboot-required")
        self.assertIn("reboot required", result.stdout)

    def test_disable_restores_the_original_manual_and_autoload_values(self):
        prepared = self.run_script("prepare")
        self.assertEqual(prepared.returncode, 0, prepared.stderr + prepared.stdout)
        result = self.run_script("disable")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        state = self.read_state()
        self.assertEqual(state["nss.general.wifi_offload"], "0")
        self.assertNotIn("nss.general.wifi_activation", state)
        self.assertEqual(state["nss.general.manual_activation"], "1")
        self.assertEqual(state["nss.general.wifi_autoload"], "0")
        self.assertFalse(self.path("etc/nss/wifi-experiment-config.backup").exists())

    def test_flowtable_negative_control_rejects_prepare_and_late_flow_check(self):
        self.write("nft-flowtable", "present\n")
        before = self.read_state()
        result = self.run_script("prepare")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.read_state(), before)
        self.assertFalse(self.path("etc/nss/wifi-experiment-config.backup").exists())
        self.path("nft-flowtable").unlink()
        self.assertEqual(self.run_script("prepare").returncode, 0)
        self.write("nft-flowtable", "present\n")
        late = self.run_script("flow-check")
        self.assertNotEqual(late.returncode, 0)
        self.assertIn("active nft flowtables detected", late.stdout)

    def test_pbuf_check_accepts_only_exact_page_aligned_target_readback(self):
        for args in [(), ("0",), ("pending",), ("timeout",), ("nack",)]:
            self.assertNotEqual(self.run_script("pbuf-check", *args).returncode, 0)
        result = self.run_script("pbuf-check", "1")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("extra=802816 (ALIGN(800000,4096))", result.stdout)
        for value in ("800000", "802817", "819200"):
            self.write("proc/sys/dev/nss/n2hcfg/extra_pbuf_core0", value + "\n")
            result = self.run_script("pbuf-check", "1")
            self.assertNotEqual(result.returncode, 0, f"unexpectedly accepted {value}")
            self.assertIn("expected=802816", result.stdout)

    def test_flow_guard_is_required_at_root_sbin_with_all_strict_markers(self):
        result = self.run_script("flow-arm")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.path("run/nss-ecm-flow-owner").unlink()
        fw4 = self.path("sbin/fw4")
        fw4.rename(self.path("usr/sbin/fw4"))
        result = self.run_script("flow-arm")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pinned firewall4 ECM flowtable guard is not installed", result.stdout + result.stderr)
        self.assertFalse(self.path("run/nss-ecm-flow-owner").exists())
        self.path("usr/sbin/fw4").rename(fw4)
        fw4.write_text("NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner\nguarded_start_locked() {\n")
        result = self.run_script("flow-arm")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pinned firewall4 ECM flowtable guard is not installed", result.stdout + result.stderr)
        self.assertFalse(self.path("run/nss-ecm-flow-owner").exists())

    def test_partial_legacy_arm_is_not_reported_as_prepared(self):
        state = self.read_state()
        state.update(
            {
                "nss.general.wifi_offload": "1",
                "nss.general.wifi_activation": "experimental",
            }
        )
        self.write_state(state)
        before = self.read_state()
        result = self.run_script("prepare")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("partial Wi-Fi NSS arm state", result.stderr)
        self.assertEqual(self.read_state(), before)

    def test_pending_stage4a_defaults_block_prepare_before_config_changes(self):
        self.write("etc/uci-defaults/zz-stage4a-manual", "#!/bin/sh\n")
        before = self.read_state()
        result = self.run_script("prepare")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("defaults are still pending", result.stderr)
        self.assertEqual(self.read_state(), before)
        self.assertFalse(self.path("etc/nss/wifi-experiment-config.backup").exists())

    def test_concurrent_prepare_is_rejected_while_first_transition_holds_lock(self):
        self.write("nft-wait", "1\n")
        first = subprocess.Popen(
            [shutil.which("sh") or "sh", str(SCRIPT), "prepare"],
            env=self.env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not self.path("nft-entered").exists():
                time.sleep(0.02)
            self.assertTrue(self.path("nft-entered").exists(), "first prepare never reached flowtable check")
            lock = self.path("run/nss-wifi-experiment.lock")
            self.assertTrue(lock.is_dir(), "first prepare did not hold the transition lock")
            before = self.read_state()
            second = self.run_script("prepare")
            self.assertNotEqual(second.returncode, 0)
            self.assertIn("another Wi-Fi NSS configuration transition is active", second.stderr)
            self.assertEqual(self.read_state(), before)
            self.assertFalse(self.path("etc/nss/wifi-experiment-config.backup").exists())
        finally:
            self.write("nft-release", "1\n")
            first_out, first_err = first.communicate(timeout=10)
        self.assertEqual(first.returncode, 0, first_err + first_out)
        self.assertEqual(self.read_state()["nss.general.wifi_offload"], "1")
        self.assertFalse(self.path("run/nss-wifi-experiment.lock").exists())

    def test_existing_untracked_arm_is_not_claimed_as_prepared(self):
        state = self.read_state()
        state.update(
            {
                "nss.general.wifi_offload": "1",
                "nss.general.wifi_activation": "experimental",
                "nss.general.manual_activation": "0",
                "nss.general.wifi_autoload": "1",
            }
        )
        self.write_state(state)
        result = self.run_script("prepare")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("without a valid saved configuration", result.stderr)

    def test_commit_failure_rolls_back_all_changed_values(self):
        self.write("fail-next-commit", "1\n")
        result = self.run_script("prepare")
        self.assertNotEqual(result.returncode, 0)
        state = self.read_state()
        for key, value in self.initial.items():
            self.assertEqual(state.get(key), value, key)
        self.assertNotIn("nss.general.wifi_activation", state)
        self.assertFalse(self.path("etc/nss/wifi-experiment-config.backup").exists())

    def test_failed_unset_restore_keeps_backup_and_reports_incomplete_rollback(self):
        self.write("fail-next-commit", "1\n")
        self.write("fail-delete", "1\n")
        result = self.run_script("prepare")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not be fully restored", result.stdout)
        self.assertEqual(self.read_state()["nss.general.wifi_activation"], "experimental")
        self.assertTrue(self.path("etc/nss/wifi-experiment-config.backup").is_file())

    def test_missing_stage4a_gate_does_not_change_config(self):
        self.path("etc/nss/wifi-stage4a-gates").unlink()
        before = self.read_state()
        result = self.run_script("prepare")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.read_state(), before)
        self.assertFalse(self.path("etc/nss/wifi-experiment-config.backup").exists())

    def test_low_m1_preflight_blocks_radio_probe(self):
        state = self.read_state()
        state.update(
            {
                "nss.general.wifi_offload": "1",
                "nss.general.wifi_activation": "experimental",
                "nss.general.manual_activation": "0",
                "nss.general.wifi_autoload": "1",
            }
        )
        self.write_state(state)
        self.write("proc/meminfo", "MemTotal: 260000 kB\nMemAvailable: 37887 kB\n")
        result = self.run_script("boot-preflight")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("need 37888 KiB", result.stdout)
        self.assertFalse(self.path("run/nss-wifi-experiment.state").exists())

    def test_configuration_alone_is_not_reported_as_hardware_offload(self):
        state = self.read_state()
        state.update(
            {
                "nss.general.wifi_offload": "1",
                "nss.general.wifi_activation": "experimental",
                "nss.general.manual_activation": "0",
                "nss.general.wifi_autoload": "1",
            }
        )
        self.write_state(state)
        result = self.run_script("status")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("requested_wifi_offload=1", result.stdout)
        self.assertIn("ath11k_nss_offload=0", result.stdout)
        self.assertIn("datapath_evidence=none", result.stdout)
        self.assertNotIn("verified_active_since_boot", result.stdout)

    def test_status_reports_verified_datapath_only_with_clear_flow_ownership(self):
        self.set_datapath_counters()
        result = self.run_script("status")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("ecm_flow_ownership_at_check=clear", result.stdout)
        self.assertIn("activation_state=verified_active_since_boot", result.stdout)
        self.assertIn("datapath_evidence=both_radios_packets_seen_since_boot", result.stdout)

    def test_late_flowtable_downgrades_status_without_erasing_counter_evidence(self):
        self.set_datapath_counters()
        self.write("nft-flowtable", "present\n")
        result = self.run_script("status")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("ecm_flow_ownership_at_check=conflict_or_unverified", result.stdout)
        self.assertIn("activation_state=ownership_conflict_or_unverified_reboot_required", result.stdout)
        self.assertIn("datapath_evidence=both_radios_packets_seen_since_boot", result.stdout)
        self.assertIn("no live rollback is attempted", result.stdout)
        self.assertIn("the guard serializes fw4 start/reload/restart", result.stdout)
        self.assertIn("direct nft commands can bypass it", result.stdout)
        self.assertNotIn("activation_state=verified_active_since_boot", result.stdout)

    def test_enabled_software_flow_offload_downgrades_status(self):
        self.set_datapath_counters()
        state = self.read_state()
        state["firewall.@defaults[0].flow_offloading"] = "1"
        self.write_state(state)
        result = self.run_script("status")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("ecm_flow_ownership_at_check=conflict_or_unverified", result.stdout)
        self.assertIn("activation_state=ownership_conflict_or_unverified_reboot_required", result.stdout)

    def test_enabled_hardware_flow_offload_downgrades_status(self):
        self.set_datapath_counters()
        state = self.read_state()
        state["firewall.@defaults[0].flow_offloading_hw"] = "1"
        self.write_state(state)
        result = self.run_script("status")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("ecm_flow_ownership_at_check=conflict_or_unverified", result.stdout)
        self.assertIn("activation_state=ownership_conflict_or_unverified_reboot_required", result.stdout)

    def test_unavailable_nft_state_is_not_reported_as_clear(self):
        self.set_datapath_counters()
        self.write("nft-fail", "1\n")
        result = self.run_script("status")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("ecm_flow_ownership_at_check=conflict_or_unverified", result.stdout)
        self.assertIn("activation_state=ownership_conflict_or_unverified_reboot_required", result.stdout)


if __name__ == "__main__":
    unittest.main()
