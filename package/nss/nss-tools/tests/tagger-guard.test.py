#!/usr/bin/env python3
"""Exercise the init script's actual pre-arm branch with mocked hardware."""

import os
import subprocess
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "files/nss-dwmac.init"


def prearm_script():
    text = SOURCE.read_text()
    start = text.index("start_service() {")
    end = text.index('\n\twifi_offload="$(uci -q get nss.general.wifi_offload)"', start)
    body = text[start:end].replace(". /lib/nss/functions.sh", ":")
    if os.environ.get("AX23_TAGGER_NEGATIVE") == "1":
        guard = ('if ! switch_to_8021q; then\n'
                 '\t\t\tlogger -p user.err -t nss "DSA tagger setup failed; refusing NSS takeover"\n'
                 '\t\t\twifi_load 0\n'
                 '\t\t\treturn 1\n'
                 '\t\tfi')
        body = body.replace(guard, "switch_to_8021q")
    return body + '\n\tprintf "ARM\\n"\n}\n'


class TaggerGuardTest(unittest.TestCase):
    def run_case(self, tagger_status):
        shell = ("uci() { echo dsa; }\n"
                 "logger() { :; }\n"
                 "wifi_load() { echo HOST; }\n"
                 f"switch_to_8021q() {{ return {tagger_status}; }}\n"
                 "switch_to_trunk() { return 0; }\n"
                 + prearm_script() + "start_service\n")
        result = subprocess.run(["sh"], input=shell, text=True, capture_output=True)
        return result.returncode, result.stdout.strip()

    def test_failed_tagger_never_reaches_arm(self):
        self.assertEqual(self.run_case(1), (1, "HOST"))

    def test_valid_tagger_continues(self):
        self.assertEqual(self.run_case(0), (0, "ARM"))


if __name__ == "__main__":
    unittest.main()
