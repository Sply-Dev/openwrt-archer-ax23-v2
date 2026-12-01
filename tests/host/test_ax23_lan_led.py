#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Host unit tests for AX23 v2 kernel ledtrig-network LAN LED setup (0025)."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

PROJ = Path(__file__).resolve().parents[2]
DTS = PROJ / "target" / "linux" / "qualcommax" / "dts" / "ipq5018-archer-ax23-v2.dts"
PATCH_0025 = PROJ / "patches" / "0025-qualcommax-ipq50xx-ax23-v2-lan-led-network-trigger.patch"


def extract_new_file(patch_path: Path, rel_path: str) -> str:
    lines: list[str] = []
    capture = False
    in_hunk = False
    for raw in patch_path.read_text().splitlines():
        if raw == f"+++ b/{rel_path}":
            capture = True
            in_hunk = False
        elif capture and raw.startswith("@@ "):
            in_hunk = True
        elif capture and raw.startswith("diff --git "):
            break
        elif capture and in_hunk and raw.startswith("+"):
            lines.append(raw[1:])
    if not lines:
        raise AssertionError(f"missing {rel_path} in {patch_path}")
    return "\n".join(lines) + "\n"


class LanLedNetworkTriggerTests(unittest.TestCase):
    def test_dts_led_lan_uses_network_trigger_link_mode(self):
        dts = DTS.read_text()
        m = re.search(r"led-lan\s*\{([^}]*)\};", dts, re.S)
        self.assertIsNotNone(m, "led-lan node missing from DTS")
        body = m.group(1)
        self.assertIn("function = LED_FUNCTION_LAN;", body)
        self.assertIn('linux,default-trigger = "network";', body)
        self.assertNotIn('family = "lan";', body)
        self.assertIn('mode = "link";', body)

    def test_device_packages_includes_kmod_ledtrig_network(self):
        patch_text = PATCH_0025.read_text()
        self.assertIn("+\t\tkmod-ledtrig-network \\", patch_text)

    def test_migration_removes_default_lan_and_keeps_custom(self):
        migrate_src = extract_new_file(
            PATCH_0025,
            "target/linux/qualcommax/ipq50xx/base-files/etc/uci-defaults/99-ax23-migrate-lan-led",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board = root / "board_name"
            board.write_text("tplink,archer-ax23-v2\n")
            funcs = root / "functions.sh"
            funcs.write_text(
                "config_load() { :; }\n"
                "config_foreach() { $1 led_default; $1 led_custom; $1 led_other; }\n"
                "config_get() {\n"
                '  local out="$1" sec="$2" opt="$3" val=""\n'
                '  case "$sec:$opt" in\n'
                '    led_default:sysfs) val="white:lan" ;;\n'
                '    led_default:trigger) val="netdev" ;;\n'
                '    led_default:dev) val="br-lan" ;;\n'
                '    led_default:mode) val="link" ;;\n'
                '    led_custom:sysfs) val="white:lan" ;;\n'
                '    led_custom:trigger) val="netdev" ;;\n'
                '    led_custom:dev) val="lan1" ;;\n'
                '    led_custom:mode) val="tx rx link" ;;\n'
                '    led_other:sysfs) val="white:power" ;;\n'
                '  esac\n'
                '  eval "$out=\\"$val\\""\n'
                "}\n"
            )
            uci_log = root / "uci.log"
            stub_uci = root / "uci"
            stub_uci.write_text(f'#!/bin/sh\necho "$@" >> "{uci_log}"\n')
            stub_uci.chmod(0o755)

            mig = root / "99-ax23-migrate-lan-led"
            mig.write_text(
                migrate_src
                .replace("/tmp/sysinfo/board_name", str(board))
                .replace("/lib/functions.sh", str(funcs))
            )
            mig.chmod(0o755)

            env = os.environ.copy()
            env["PATH"] = f"{root}:{env['PATH']}"
            res = subprocess.run(["/bin/sh", str(mig)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            log = uci_log.read_text()
            self.assertIn("-q delete system.led_default", log)
            self.assertNotIn("led_custom", log)
            self.assertNotIn("led_other", log)
            self.assertIn("-q commit system", log)


if __name__ == "__main__":
    unittest.main()
