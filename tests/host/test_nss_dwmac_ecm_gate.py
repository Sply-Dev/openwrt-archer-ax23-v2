#!/usr/bin/env python3
"""Exercise the ECM startup block of nss-dwmac-up (conntrack events, load, readiness)."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "package/nss/nss-tools/files/nss-dwmac-up"
START = "# Wired-only flow ownership: an nft flowtable takes established flows ahead"
END = "# The PPPoE manager only learns sessions that are created after it loads"
DEBUGFS_PARAMETER = "/sys/kernel/debug/ecm/ecm_classifier_default/accel_delay_pkts"
NSS_FRONT_END = "/sys/kernel/debug/ecm/ecm_nss_ipv4"
MODULE_DIR = "/sys/module/ecm"


class EcmStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = SERVICE.read_text()
        begin = source.index(START)
        end = source.index(END, begin)
        cls.source = source
        cls.block = source[begin:end]

    def run_block(self, modprobe_rc=0, ready=True, sysctl_ok=True, preloaded=False,
                  nss_front_end=True, activation="experimental", flow_offloading="0",
                  live_flowtable=False):
        with tempfile.TemporaryDirectory(prefix="ax23-ecm-start-") as temp:
            root = Path(temp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            state_log = root / "state.log"
            calls = root / "calls.log"
            param = root / "accel_delay_pkts"
            events = root / "nf_conntrack_events"
            events.write_text("2\n")
            module = root / "module-ecm"
            front = root / "ecm_nss_ipv4"
            if ready:
                param.write_text("0\n")
            if preloaded:
                module.mkdir()
            if nss_front_end:
                front.mkdir()
            (bin_dir / "modprobe").write_text(
                "#!/bin/sh\nprintf 'modprobe %s\\n' \"$*\" >> \"$NSS_TEST_CALLS\"\n"
                "[ \"$NSS_TEST_MODPROBE_RC\" = 0 ] && mkdir -p \"$NSS_TEST_MODULE\"\nexit \"$NSS_TEST_MODPROBE_RC\"\n")
            (bin_dir / "sysctl").write_text(
                "#!/bin/sh\nprintf 'sysctl %s\\n' \"$*\" >> \"$NSS_TEST_CALLS\"\n"
                "case \"$1\" in\n"
                "  -qw) [ \"$NSS_TEST_SYSCTL_OK\" = 1 ] || exit 1; printf '%s\\n' \"${2#*=}\" > \"$NSS_TEST_EVENTS\" ;;\n"
                "  -n) cat \"$NSS_TEST_EVENTS\" ;;\n"
                "esac\n")
            (bin_dir / "nss-wifi-experiment").write_text(
                "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$NSS_TEST_STATE_LOG\"\n")
            (bin_dir / "uci").write_text("#!/bin/sh\nprintf '%s\\n' \"$NSS_TEST_FLOW_OFFLOADING\"\n")
            (bin_dir / "nft").write_text(
                "#!/bin/sh\n[ \"$NSS_TEST_LIVE_FLOWTABLE\" = 1 ] && printf '\\tflowtable ft {\\n'\nexit 0\n")
            owner = root / "nss-ecm-flow-owner"
            for f in bin_dir.iterdir():
                f.chmod(0o755)
            block = (self.block.replace(DEBUGFS_PARAMETER, str(param))
                     .replace(NSS_FRONT_END, str(front))
                     .replace(MODULE_DIR, str(module))
                     .replace("/usr/sbin/nss-wifi-experiment", str(bin_dir / "nss-wifi-experiment"))
                     .replace("/run/nss-ecm-flow-owner", str(owner))
                     .replace("/var/run/fw4.lock", str(root / "fw4.lock"))
                     .replace("mkdir -p /var/run", f"mkdir -p {root}"))
            script = root / "case.sh"
            script.write_text(
                "#!/bin/sh\nset +e\n"
                f"WIFI_ACTIVATION={activation}\n"
                "poll_until() { shift; \"$@\"; }\n"
                f"{block}\n"
                "printf 'SNIPPET_DONE\\n'\n"
            )
            env = os.environ.copy()
            env.update({
                "PATH": f"{bin_dir}:{env['PATH']}",
                "NSS_TEST_MODPROBE_RC": str(modprobe_rc),
                "NSS_TEST_STATE_LOG": str(state_log),
                "NSS_TEST_CALLS": str(calls),
                "NSS_TEST_EVENTS": str(events),
                "NSS_TEST_MODULE": str(module),
                "NSS_TEST_SYSCTL_OK": "1" if sysctl_ok else "0",
                "NSS_TEST_FLOW_OFFLOADING": flow_offloading,
                "NSS_TEST_LIVE_FLOWTABLE": "1" if live_flowtable else "0",
            })
            result = subprocess.run(["sh", str(script)], env=env, text=True, capture_output=True, timeout=5)
            self.owner = owner.read_text() if owner.exists() else None
            return (
                result,
                state_log.read_text() if state_log.exists() else "",
                param.read_text() if param.exists() else "",
                calls.read_text() if calls.exists() else "",
                events.read_text(),
            )

    def test_module_load_failure_is_fatal_and_requires_reboot(self):
        result, states, _, _, _ = self.run_block(modprobe_rc=1, ready=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("failed_ecm", states)
        self.assertIn("reboot with wifi_offload=0", result.stdout)
        self.assertNotIn("SNIPPET_DONE", result.stdout)

    def test_missing_ecm_debugfs_readiness_is_fatal(self):
        result, states, _, _, _ = self.run_block(ready=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("failed_ecm", states)
        self.assertIn("ECM did not reach its ready state", result.stdout)

    def test_ready_ecm_is_configured_before_the_plane_continues(self):
        result, states, param_value, calls, events = self.run_block()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(param_value, "1\n")
        self.assertEqual(states, "")
        self.assertEqual(events, "1\n")
        self.assertIn("SNIPPET_DONE", result.stdout)

    def test_conntrack_events_are_enabled_before_ecm_loads(self):
        _, _, _, calls, _ = self.run_block()
        lines = calls.splitlines()
        self.assertEqual(lines[0], "sysctl -qw net.netfilter.nf_conntrack_events=1")
        self.assertTrue(lines[-1].startswith("modprobe ecm front_end_selection=1"), lines)

    def test_conntrack_events_failure_blocks_ecm_in_experimental_mode(self):
        result, states, _, calls, _ = self.run_block(sysctl_ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("failed_ecm", states)
        self.assertNotIn("modprobe", calls)

    def test_conntrack_events_failure_only_warns_in_wired_mode(self):
        result, states, _, calls, _ = self.run_block(sysctl_ok=False, activation="disabled")
        self.assertEqual(result.returncode, 0)
        self.assertIn("WARN: could not set net.netfilter.nf_conntrack_events=1", result.stdout)
        self.assertIn("modprobe ecm", calls)

    def test_second_run_does_not_reload_ecm(self):
        result, states, _, calls, _ = self.run_block(preloaded=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("modprobe", calls)
        self.assertEqual(states, "")

    def test_ecm_without_nss_front_end_is_fatal_in_experimental_mode(self):
        result, states, _, _, _ = self.run_block(preloaded=True, nss_front_end=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("without its NSS front end", result.stdout)
        self.assertIn("failed_ecm", states)

    def test_conntrack_flush_follows_ecm_defunct(self):
        s = self.source
        order = [s.index("net.netfilter.nf_conntrack_events=1"), s.index("modprobe ecm front_end_selection=1"),
                 s.index("ecm_db/defunct_all"), s.index("echo f > /proc/net/nf_conntrack")]
        self.assertEqual(order, sorted(order))

    # F2: wired-only ECM and nft flow offloading never both own flows.
    def test_wired_flow_offloading_keeps_ecm_unloaded(self):
        for kw in ({"flow_offloading": "1"}, {"live_flowtable": True}):
            with self.subTest(**kw):
                result, _, _, calls, events = self.run_block(activation="disabled", **kw)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("flow offloading is enabled - ECM is not loaded", result.stdout)
                self.assertNotIn("modprobe", calls)
                self.assertEqual(events, "2\n")
                self.assertIsNone(self.owner)

    def test_wired_ecm_records_its_flow_ownership(self):
        result, _, _, calls, _ = self.run_block(activation="disabled")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("modprobe ecm", calls)
        self.assertEqual(self.owner, "mode=wired-ecm\n")

    def test_wired_ecm_without_nss_front_end_records_nothing(self):
        result, _, _, _, _ = self.run_block(activation="disabled", preloaded=True, nss_front_end=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIsNone(self.owner)

    def test_experimental_mode_ignores_flow_offloading_here_and_keeps_its_marker(self):
        # flow-arm already refused flowtables; this block never writes the wired marker.
        result, _, _, calls, _ = self.run_block(flow_offloading="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("modprobe ecm", calls)
        self.assertIsNone(self.owner)


if __name__ == "__main__":
    unittest.main()
