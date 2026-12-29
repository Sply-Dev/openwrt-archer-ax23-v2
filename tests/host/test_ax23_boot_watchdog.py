#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the real ax23-boot-watchdog with stubbed OpenWrt commands and no waiting.

AX23_ROOTFS=<dir> tests the script of an unpacked image instead of the repo's.
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
ROOTFS = Path(os.environ.get("AX23_ROOTFS", TOP / "target/linux/qualcommax/ipq50xx/base-files"))
SCRIPT = ROOTFS / "usr/libexec/ax23-boot-watchdog"

# The neighbour table is a file. Only a ping to a client that answers creates a REACHABLE entry.
# Real kernel ARP behaviour needs root and namespaces: tests/ax23-watchdog-arp.test.sh.
STUBS = r'''
sleep() { :; }
sync() { :; }
date() { echo now; }
logger() { shift 2; echo "log $*" >> "$B/calls"; }
pidof() { return 0; }
ubus() { echo '{}'; }
jsonfilter() { case "$*" in *l3_device*) echo br-lan ;; *) echo "$LAN_UP" ;; esac; }
uclient_fetch() { return 0; }
ip() { case "$*" in "-4 neigh show to "*)
    if [ "$DISAPPEAR" = 1 ] && [ ! -e "$B/disappeared" ]; then
        sed -i "/^$5 /d" "$B/neigh"; touch "$B/disappeared"
    fi
    if [ -e "$B/deleted" ] && [ "$5" = "$EXTRA_REACHABLE" ]; then
        echo "$5 lladdr 02:00:00:00:00:02 REACHABLE"
    fi
    grep "^$5 " "$B/neigh" || : ;;
    "neigh del "*) [ "$FAIL_DELETE" != 1 ] && grep -q "^$3 " "$B/neigh" || return 1; sed -i "/^$3 /d" "$B/neigh"; touch "$B/deleted" ;; *)
    cat "$B/neigh"; [ ! -f "$B/deleted" ] || [ -z "$EXTRA_REACHABLE" ] || echo "$EXTRA_REACHABLE lladdr 02:00:00:00:00:02 REACHABLE" ;; esac; }
ping() { case " $ANSWERS " in *" ${*##* } "*) echo "${*##* } lladdr 02:00:00:00:00:01 REACHABLE" >> "$B/neigh" ;; esac; return 1; }
fw_printenv() { echo 1; }
fw_setenv() { echo "setenv $*" >> "$B/calls"; }
reboot() { echo "reboot $*" >> "$B/calls"; exit 0; }
'''


class Watchdog(unittest.TestCase):
    def run_wd(self, neigh="192.168.1.100 lladdr 02:00:00:00:00:01 STALE\n", answers="192.168.1.100", lan="true", confirmed=False, env_config="x", require="1", fail_delete="0", extra_reachable="", disappear="0"):
        with tempfile.TemporaryDirectory() as td:
            b = Path(td)
            (b / "proc/net").mkdir(parents=True)
            (b / "proc/net/tcp").write_text("  sl local rem st\n   0: 00000000:0016 00000000:0000 0A\n")
            (b / "proc/meminfo").write_text("MemAvailable:   40000 kB\n")
            (b / "neigh").write_text(neigh)
            (b / "calls").touch()
            (b / "fw_env.config").write_text(env_config)
            if confirmed:
                (b / "confirmed").touch()
            text = re.sub(r"/proc/(net|meminfo)", rf"{b}/proc/\1", SCRIPT.read_text(encoding="utf-8"))
            text = text.replace("uclient-fetch", "uclient_fetch")  # no "-" in a dash function name
            r = subprocess.run(["sh"], input=STUBS + text, text=True, timeout=60, cwd=b, capture_output=True, env={
                "PATH": os.environ["PATH"], "B": str(b), "LAN_UP": lan, "AX23_WD_REQUIRE_LAN_CLIENT": require, "ANSWERS": answers, "FAIL_DELETE": fail_delete, "EXTRA_REACHABLE": extra_reachable, "DISAPPEAR": disappear, "AX23_WD_CONFIRM_FILE": str(b / "confirmed"),
                "AX23_WD_STATE_FILE": str(b / "state"), "AX23_WD_FW_ENV_CONFIG": str(b / "fw_env.config")})
            self.assertEqual(r.stderr, "")
            return (b / "confirmed").exists(), (b / "calls").read_text()

    def assertReverted(self, result):
        confirmed, calls = result
        self.assertFalse(confirmed, calls)
        self.assertIn("setenv tp_boot_idx 0\nreboot", calls)

    def test_healthy_boot_with_a_client_confirms(self):
        confirmed, calls = self.run_wd()
        self.assertTrue(confirmed, calls)
        self.assertNotIn("setenv", calls)
        self.assertIn("LAN client answered", calls)

    def test_an_old_reachable_entry_is_not_evidence(self):
        self.assertReverted(self.run_wd(neigh="192.168.1.100 lladdr 02:00:00:00:00:01 REACHABLE\n", answers=""))

    def test_failed_neighbour_deletion_cannot_confirm(self):
        self.assertReverted(self.run_wd(neigh="192.168.1.100 lladdr 02:00:00:00:00:01 REACHABLE\n",
                                        answers="", fail_delete="1"))

    def test_unrelated_reachable_neighbour_cannot_confirm(self):
        self.assertReverted(self.run_wd(answers="", extra_reachable="192.168.1.101"))

    def test_disappeared_neighbour_can_be_reprobed(self):
        confirmed, calls = self.run_wd(disappear="1")
        self.assertTrue(confirmed, calls)

    def test_a_static_arp_entry_is_neither_evidence_nor_deleted(self):
        self.assertReverted(self.run_wd(neigh="192.168.1.9 lladdr 02:00:00:00:00:02 PERMANENT\n", answers="192.168.1.9"))

    def test_without_the_option_no_client_is_needed_and_the_log_says_so(self):
        for require in ("", "0"):
            confirmed, calls = self.run_wd(neigh="", answers="", require=require)
            self.assertTrue(confirmed, calls)
            self.assertIn("LAN client not checked", calls)

    def test_local_checks_alone_do_not_confirm(self):
        # lan up, ssh, http and memory fine, but nothing on the wire answers: a dead data path.
        self.assertReverted(self.run_wd(answers=""))
        self.assertReverted(self.run_wd(neigh=""))

    def test_control_lan_down_reverts(self):
        self.assertReverted(self.run_wd(lan="false"))

    def test_control_manual_confirmation_disarms(self):
        confirmed, calls = self.run_wd(answers="", confirmed=True)
        self.assertTrue(confirmed)
        self.assertNotIn("setenv", calls)

    def test_control_no_env_config_never_writes_the_environment(self):
        _, calls = self.run_wd(lan="false", env_config="")
        self.assertNotIn("setenv", calls)


if __name__ == "__main__":
    unittest.main()
