#!/usr/bin/env python3
"""Exercise the actual 98z script extracted from the OpenWrt patch."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


PATCH = Path(os.environ.get("AX23_DEFAULTS_PATCH", Path(__file__).resolve().parents[2] / "patches/0028-qualcommax-ipq50xx-v08-nss-config-and-defaults.patch"))


def script_from_patch():
    patch = PATCH.read_text().splitlines()
    start = next(i for i, line in enumerate(patch) if line.startswith("@@ -0,0 +1,")) + 1
    end = next(i for i in range(start, len(patch)) if patch[i].startswith("diff --git "))
    script = "\n".join(line[1:] for line in patch[start:end] if line.startswith("+")) + "\n"
    if os.environ.get("AX23_DEFAULTS_NEGATIVE") == "1":
        script = script.replace(
            '[ -n "$(uci -q get nss.general.enabled)" ] || uci -q set nss.general.enabled=\'1\'',
            "uci -q set nss.general.enabled='1'",
        )
    return script


class NssDefaultsTest(unittest.TestCase):
    def run_case(self, initial):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = root / "bin"
            bindir.mkdir()
            state = root / "state"
            state.write_text(initial)
            log = root / "enabled"
            script = root / "98z"
            script.write_text(script_from_patch())
            (bindir / "board_name").write_text("#!/bin/sh\necho tplink,archer-ax23-v2\n")
            (bindir / "uci").write_text(
                "#!/bin/sh\n"
                "case \"$*\" in\n"
                "  '-q get nss.general.enabled') cat \"$AX23_TEST_STATE\";;\n"
                "  '-q set nss.general.enabled=1') printf 1 > \"$AX23_TEST_STATE\";;\n"
                "esac\n"
            )
            init = root / "nss-init"
            init.write_text("#!/bin/sh\nprintf '%s' \"$1\" > \"$AX23_TEST_LOG\"\n")
            for path in (bindir / "board_name", bindir / "uci", init):
                path.chmod(0o755)
            env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"],
                       AX23_NSS_INIT=str(init), AX23_TEST_STATE=str(state), AX23_TEST_LOG=str(log))
            subprocess.run(["sh", str(script)], env=env, check=True)
            return state.read_text(), log.read_text() if log.exists() else None

    def test_absent_defaults_to_on(self):
        self.assertEqual(self.run_case(""), ("1", "enable"))

    def test_explicit_disabled_remains_disabled(self):
        self.assertEqual(self.run_case("0"), ("0", None))

    def test_explicit_enabled_remains_enabled(self):
        self.assertEqual(self.run_case("1"), ("1", "enable"))


if __name__ == "__main__":
    unittest.main()
