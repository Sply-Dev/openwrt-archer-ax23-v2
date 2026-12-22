#!/usr/bin/env python3
"""Exercise the shipped NSS init script with stub UCI/procd dependencies."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

INIT = Path(__file__).resolve().parents[1] / "files" / "nss.init"
DWMAC = Path(__file__).resolve().parents[1] / "files" / "nss-dwmac.init"


class WifiAutoloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sh = shutil.which("sh")
        if not cls.sh:
            raise unittest.SkipTest("POSIX sh is required")

    def run_init(self, *, wifi_autoload=None, manual_activation="0", enabled="0", init=INIT,
                 command="start_service", fail_set=False, no_wireless=False,
                 expect_success=True, source_override=None, pending_defaults=False,
                 board="", topology=""):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            log = root / "calls"
            script = root / "nss.init"
            source = (source_override if source_override is not None else init.read_text()).replace("\r\n", "\n")
            source = source.replace("/etc/uci-defaults/zz-stage4a-manual", "./stage4a-pending")
            if pending_defaults:
                (root / "stage4a-pending").touch()
            lint = subprocess.run([self.sh, "-n"], input=source, text=True, capture_output=True)
            self.assertEqual(lint.returncode, 0, lint.stderr)
            if init == DWMAC:
                # Exercise the actual service entry point without executing its
                # OpenWrt-only helper include or continuing into hardware setup.
                if command == "start_service":
                    helpers = source[source.index("manual_activation_enabled() {"):source.index("\nwifi_load() {")]
                    start = source.index("start_service() {")
                    body = source[start:source.index("\n}\n\nstop_service", start) + 2]
                    stubs = (
                        "switch_to_trunk() { echo switch_to_trunk >> \"$CALL_LOG\"; return 1; }\n"
                        "switch_to_8021q() { echo switch_to_8021q >> \"$CALL_LOG\"; return 1; }\n"
                        "wifi_load() { echo wifi_load:$1 >> \"$CALL_LOG\"; return 0; }\n"
                        "board_name() { echo \"$TEST_BOARD\"; }\n"
                    )
                    source = stubs + helpers + "\n" + body
                else:
                    source = "NSSOFF=/nonexistent\nFRAMEMODE=/nonexistent\n" + source.split("wifi_load() {", 1)[1].split("\n}", 1)[0].join(("wifi_load() {", "\n}"))
            script.write_text(source)
            (root / "uci").write_text(
                "#!/bin/sh\n"
                "case \"$*\" in\n"
                "  *nss.general.manual_activation*) [ \"$TEST_MANUAL\" = 1 ] && echo 1 ;;\n"
                "  *nss.general.wifi_autoload*) [ -n \"$TEST_AUTOLOAD\" ] && echo \"$TEST_AUTOLOAD\" ;;\n"
                "  *nss.general.topology*) echo \"$TEST_TOPOLOGY\" ;;\n"
                "  *nss.general.enabled*) echo \"$TEST_ENABLED\" ;;\n"
                "  *show\\ wireless*) [ \"$TEST_NO_WIRELESS\" = 1 ] || printf '%s\\n' wireless.radio0=wifi-device wireless.default_radio0=wifi-iface ;;\n"
                "  *set*) echo uci \"$*\" >> \"$CALL_LOG\"; [ \"$TEST_FAIL_SET\" != 1 ] ;;\n"
                "esac\n"
            )
            (root / "logger").write_text("#!/bin/sh\necho logger \"$*\" >> \"$CALL_LOG\"\n")
            (root / "modprobe").write_text("#!/bin/sh\necho modprobe \"$*\" >> \"$CALL_LOG\"\n")
            for name in ("uci", "logger", "modprobe"):
                (root / name).chmod(0o755)
            env = os.environ.copy()
            env.update(PATH=f"{root}{os.pathsep}{env['PATH']}", CALL_LOG=str(log), TEST_ENABLED=enabled,
                       TEST_MANUAL=manual_activation or "0", TEST_NO_WIRELESS="1" if no_wireless else "0",
                       TEST_FAIL_SET="1" if fail_set else "0", TEST_BOARD=board, TEST_TOPOLOGY=topology)
            if wifi_autoload is not None:
                env["TEST_AUTOLOAD"] = wifi_autoload
            p = subprocess.run([self.sh, "-c", '. "$1"; ' + command, "sh", str(script)],
                               cwd=root, env=env, text=True, capture_output=True)
            self.assertEqual(p.returncode == 0, expect_success, p.stderr)
            return (log.read_text() if log.exists() else "", p.returncode)

    def test_diagnostic_mode_suppresses_every_nss_host_wifi_load_path(self):
        calls, _ = self.run_init(wifi_autoload="0", enabled="0")
        self.assertNotIn("modprobe", calls)
        self.assertIn("wireless.radio0.disabled=1", calls)
        self.assertIn("wireless.default_radio0.disabled=1", calls)
        self.assertNotIn("uci -q commit", calls)

    def test_manual_mode_suppresses_nss_init_and_quarantines_preserved_radios(self):
        calls, _ = self.run_init(manual_activation="1", wifi_autoload=None, enabled="1")
        self.assertNotIn("modprobe", calls)
        self.assertIn("wireless.radio0.disabled=1", calls)
        self.assertIn("wireless.default_radio0.disabled=1", calls)
        self.assertIn("manual diagnostic mode", calls)

    def test_manual_mode_suppresses_dwmac_before_switch_or_firmware_probe(self):
        calls, _ = self.run_init(init=DWMAC, command="start_service", manual_activation="1")
        self.assertNotIn("modprobe", calls)
        self.assertNotIn("switch_to_trunk", calls)
        self.assertNotIn("switch_to_8021q", calls)
        self.assertIn("wireless.radio0.disabled=1", calls)

    def test_ax23_without_dsa_topology_refuses_before_any_switch_helper(self):
        source = DWMAC.read_text().replace("\r\n", "\n").replace("\t. /lib/nss/functions.sh", "\t:", 1)
        for topology in ("", "vlan-trunk"):
            with self.subTest(topology=topology):
                calls, rc = self.run_init(init=DWMAC, enabled="1", board="tplink,archer-ax23-v2",
                                          topology=topology, source_override=source,
                                          expect_success=False)
                self.assertEqual(rc, 1)
                self.assertNotIn("switch_to", calls)
                self.assertIn("refusing NSS takeover", calls)
        calls, _ = self.run_init(init=DWMAC, enabled="1", board="tplink,archer-ax23-v2",
                                 topology="dsa", source_override=source, expect_success=False)
        self.assertIn("switch_to_8021q", calls)

    def test_pending_stage4a_defaults_fails_closed_in_both_service_variants(self):
        for init in (INIT, DWMAC):
            with self.subTest(init=init.name):
                calls, _ = self.run_init(init=init, command="start_service", manual_activation="0",
                                         enabled="0", wifi_autoload="0", pending_defaults=True,
                                         expect_success=True)
                self.assertNotIn("modprobe", calls)
                self.assertNotIn("switch_to_trunk", calls)
                self.assertNotIn("switch_to_8021q", calls)

    def test_explicit_volatile_manual_clear_reaches_dwmac_start_gate_after_defaults_succeed(self):
        # A successful uci-defaults run removes its script. Clearing only the
        # volatile manual flag must then let explicit start reach topology
        # setup; no UCI commit is needed or issued by the service.
        source = DWMAC.read_text().replace("\r\n", "\n").replace(
            "\t. /lib/nss/functions.sh", "\t:", 1
        )
        calls, rc = self.run_init(init=DWMAC, command="start_service",
                                  manual_activation="0", enabled="1",
                                  source_override=source, expect_success=False)
        self.assertIn("switch_to_trunk", calls)
        self.assertNotIn("manual diagnostic mode", calls)
        self.assertEqual(rc, 1)  # instrumented topology helper deliberately refuses

    def test_explicit_volatile_manual_clear_reaches_generic_nss_start_after_defaults_succeed(self):
        # The ipq807x service uses the same manual gate. A missing successful
        # defaults script plus manual_activation=0 must reach its module path.
        source = INIT.read_text().replace("\r\n", "\n").replace(
            "\t. /lib/nss/functions.sh", "\t:", 1
        )
        calls, _ = self.run_init(init=INIT, command="start_service",
                                 manual_activation="0", enabled="1",
                                 wifi_autoload=None, source_override=source)
        self.assertIn("modprobe qca-ppe-nss", calls)
        self.assertNotIn("manual diagnostic mode", calls)

    def test_negative_control_pending_defaults_without_guard_reaches_old_start_path(self):
        guard = '\t[ -e /etc/uci-defaults/zz-stage4a-manual ] && return 0\n'
        source = INIT.read_text().replace("\r\n", "\n").replace(guard, "", 1)
        calls, _ = self.run_init(init=INIT, command="start_service", manual_activation="0",
                                 enabled="0", wifi_autoload=None, pending_defaults=True,
                                 source_override=source)
        self.assertIn("modprobe ath11k", calls)

    def test_negative_control_reproduces_early_switch_takeover(self):
        text = DWMAC.read_text()
        start = text.index("\t# This check must precede tagger/fabric handling:", text.index("start_service() {"))
        end = text.index("\t. /lib/nss/functions.sh", start)
        # The test harness provides instrumented switch helpers, so replace
        # the OpenWrt-only include while restoring the original service order.
        without_gate = (text[:start] + text[end:]).replace(
            "\t. /lib/nss/functions.sh", "\t:", 1
        )
        calls, _ = self.run_init(init=DWMAC, command="start_service", manual_activation="1",
                                 enabled="0", source_override=without_gate,
                                 expect_success=False)
        self.assertIn("switch_to_trunk", calls)

    def test_manual_mode_does_not_require_a_preserved_wireless_config(self):
        calls, _ = self.run_init(manual_activation="1", no_wireless=True)
        self.assertNotIn("modprobe", calls)
        self.assertNotIn("uci -q set", calls)

    def test_diagnostic_mode_suppresses_wifi_load_after_nss_arm_fallback_decision(self):
        # The guard is deliberately the first action, before NSS or ath11k probes.
        text = INIT.read_text()
        body = text.split("start_service() {", 1)[1].split("\n}", 1)[0]
        self.assertLess(body.index("wifi_autoload_enabled"), body.index("modprobe"))

    def test_unset_mode_preserves_existing_production_host_fallback(self):
        calls, _ = self.run_init(wifi_autoload=None, enabled="0")
        self.assertIn("modprobe ath11k", calls)
        self.assertIn("modprobe ath11k_ahb", calls)

    def test_dwmac_manual_mode_suppresses_failure_fallback_load(self):
        calls, _ = self.run_init(wifi_autoload="0", init=DWMAC, command="wifi_load 0")
        self.assertNotIn("modprobe", calls)

    def test_dwmac_unset_mode_preserves_production_load(self):
        calls, _ = self.run_init(wifi_autoload=None, init=DWMAC, command="wifi_load 0")
        self.assertIn("modprobe ath11k", calls)
        self.assertIn("modprobe ath11k_ahb", calls)

    def test_quarantine_failure_fails_closed(self):
        calls, status = self.run_init(wifi_autoload="0", enabled="0", fail_set=True, expect_success=False)
        self.assertEqual(1, status)
        self.assertNotIn("modprobe", calls)

    def test_negative_control_detects_original_unconditional_load(self):
        text = INIT.read_text()
        start = text.index("\tif manual_activation_enabled; then", text.index("start_service() {"))
        end = text.index("\tif ! wifi_autoload_enabled; then", start)
        original_without_manual_gate = text[:start] + text[end:]
        calls, _ = self.run_init(manual_activation="1", wifi_autoload=None,
                                 source_override=original_without_manual_gate)
        self.assertIn("modprobe ath11k", calls)


if __name__ == "__main__":
    unittest.main()
