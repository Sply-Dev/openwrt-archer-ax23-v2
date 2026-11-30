#!/usr/bin/env python3
"""Host unit tests for Archer AX23 v2 event-driven WAN LED (white:wan / amber:wan)."""

from pathlib import Path
import os
import stat
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
PATCH_PATH = REPO_ROOT / "patches" / "0023-add-tplink-archer-ax23-v2-wan-led-hotplug.patch"


def extract_new_files(patch_path: Path) -> dict[str, str]:
    files: dict[str, list[str]] = {}
    current: str | None = None
    in_hunk = False
    for raw_line in patch_path.read_text().splitlines():
        if raw_line.startswith("+++ b/"):
            current = raw_line[len("+++ b/") :]
            files[current] = []
            in_hunk = False
        elif raw_line.startswith("@@ "):
            in_hunk = True
        elif in_hunk and current is not None:
            if raw_line.startswith("+"):
                files[current].append(raw_line[1:])
            elif raw_line.startswith("diff --git "):
                current = None
                in_hunk = False
    return {k: "\n".join(v) + "\n" for k, v in files.items()}


class TestAx23WanLed(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.extracted = extract_new_files(PATCH_PATH)
        cls.wan_led_src = cls.extracted[
            "target/linux/qualcommax/ipq50xx/base-files/usr/libexec/ax23-wan-led"
        ]
        cls.hotplug_src = cls.extracted[
            "target/linux/qualcommax/ipq50xx/base-files/etc/hotplug.d/iface/95-ax23-wan-led"
        ]
        cls.init_src = cls.extracted[
            "target/linux/qualcommax/ipq50xx/base-files/etc/init.d/ax23-wan-led"
        ]
        cls.migrate_src = cls.extracted[
            "target/linux/qualcommax/ipq50xx/base-files/etc/uci-defaults/99-ax23-migrate-wan-led"
        ]

    def _make_executable(self, path: Path, content: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def _setup_env(
        self,
        tmp: Path,
        *,
        board_name: str = "tplink,archer-ax23-v2",
        carrier: str | None = "1",
        wan_up: bool = False,
        wan6_up: bool = False,
        ubus_fail: bool = False,
        system_leds: list[str] | None = None,
        white_trigger: str = "[none] netdev",
        amber_trigger: str = "[none] netdev",
        white_brightness: str = "0",
        amber_brightness: str = "0",
    ) -> tuple[Path, dict[str, str], Path]:
        sysfs = tmp / "sys"
        net_dir = sysfs / "class" / "net" / "wan"
        net_dir.mkdir(parents=True, exist_ok=True)
        if carrier is not None:
            (net_dir / "carrier").write_text(carrier + "\n")
        for name, trig, bright in (
            ("white:wan", white_trigger, white_brightness),
            ("amber:wan", amber_trigger, amber_brightness),
        ):
            led_dir = sysfs / "class" / "leds" / name
            led_dir.mkdir(parents=True, exist_ok=True)
            (led_dir / "trigger").write_text(trig + "\n")
            (led_dir / "brightness").write_text(bright + "\n")
            (led_dir / "max_brightness").write_text("255\n")

        board_file = tmp / "board_name"
        board_file.write_text(board_name + "\n")

        leds_list = " ".join(system_leds or [])
        functions_sh = tmp / "functions.sh"
        functions_sh.write_text(
            "config_load() { :; }\n"
            "config_get() {\n"
            "  eval \"$1=\\$2\"\n"
            "}\n"
            "config_foreach() {\n"
            "  local cb=\"$1\"\n"
            f"  for _l in {leds_list}; do\n"
            "    \"$cb\" \"$_l\"\n"
            "  done\n"
            "}\n"
        )

        bin_dir = tmp / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        if ubus_fail:
            ubus_body = "#!/bin/sh\nexit 1\n"
        else:
            wan_val = "true" if wan_up else "false"
            wan6_val = "true" if wan6_up else "false"
            ubus_body = (
                "#!/bin/sh\n"
                "case \"$2\" in\n"
                f"  network.interface.wan) printf '{{\"up\": {wan_val}}}\\n' ;;\n"
                f"  network.interface.wan6) printf '{{\"up\": {wan6_val}}}\\n' ;;\n"
                "  *) exit 1 ;;\n"
                "esac\n"
            )
        self._make_executable(bin_dir / "ubus", ubus_body)

        jsonfilter_body = (
            "#!/bin/sh\n"
            "python3 -c 'import json, sys; d = json.load(sys.stdin); "
            "print(str(d.get(\"up\", False)).lower())'\n"
        )
        self._make_executable(bin_dir / "jsonfilter", jsonfilter_body)

        script = self._make_executable(tmp / "ax23-wan-led", self.wan_led_src)
        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
        env["AX23_SYSFS_ROOT"] = str(sysfs)
        env["AX23_BOARD_NAME_FILE"] = str(board_file)
        env["AX23_FUNCTIONS_SH"] = str(functions_sh)
        return script, env, sysfs

    def test_shell_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for name, src in (
                ("ax23-wan-led", self.wan_led_src),
                ("95-ax23-wan-led", self.hotplug_src),
                ("ax23-wan-led.init", self.init_src),
                ("99-ax23-migrate-wan-led", self.migrate_src),
            ):
                p = Path(td) / name
                p.write_text(src)
                res = subprocess.run(["sh", "-n", str(p)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"{name}: {res.stderr}")

    def test_no_carrier_turns_both_leds_off(self) -> None:
        for carrier_val in ("0", None):
            with tempfile.TemporaryDirectory() as td:
                script, env, sysfs = self._setup_env(
                    Path(td),
                    carrier=carrier_val,
                    wan_up=True,
                    wan6_up=True,
                    white_brightness="255",
                    amber_brightness="255",
                )
                res = subprocess.run([str(script)], env=env, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual((sysfs / "class/leds/white:wan/brightness").read_text().strip(), "0")
                self.assertEqual((sysfs / "class/leds/amber:wan/brightness").read_text().strip(), "0")

    def test_wan_down_lights_amber_and_clears_white(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script, env, sysfs = self._setup_env(
                Path(td),
                wan_up=False,
                wan6_up=False,
                white_trigger="none [netdev]",
                white_brightness="255",
                amber_brightness="0",
            )
            res = subprocess.run([str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual((sysfs / "class/leds/white:wan/trigger").read_text().strip(), "none")
            self.assertEqual((sysfs / "class/leds/white:wan/brightness").read_text().strip(), "0")
            self.assertEqual((sysfs / "class/leds/amber:wan/brightness").read_text().strip(), "255")

    def test_wan_ipv4_up_lights_white_and_clears_amber(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script, env, sysfs = self._setup_env(
                Path(td),
                wan_up=True,
                wan6_up=False,
                white_brightness="0",
                amber_brightness="255",
            )
            res = subprocess.run([str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual((sysfs / "class/leds/amber:wan/brightness").read_text().strip(), "0")
            self.assertEqual((sysfs / "class/leds/white:wan/brightness").read_text().strip(), "255")

    def test_wan_ipv6_only_up_lights_white(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script, env, sysfs = self._setup_env(
                Path(td),
                wan_up=False,
                wan6_up=True,
                white_brightness="0",
                amber_brightness="255",
            )
            res = subprocess.run([str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual((sysfs / "class/leds/amber:wan/brightness").read_text().strip(), "0")
            self.assertEqual((sysfs / "class/leds/white:wan/brightness").read_text().strip(), "255")

    def test_ubus_unavailable_defaults_to_amber(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script, env, sysfs = self._setup_env(
                Path(td),
                ubus_fail=True,
                white_brightness="255",
                amber_brightness="0",
            )
            res = subprocess.run([str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual((sysfs / "class/leds/white:wan/brightness").read_text().strip(), "0")
            self.assertEqual((sysfs / "class/leds/amber:wan/brightness").read_text().strip(), "255")

    def test_respects_system_uci_override_for_either_led(self) -> None:
        for override in (["white:wan"], ["amber:wan"]):
            with tempfile.TemporaryDirectory() as td:
                script, env, sysfs = self._setup_env(
                    Path(td),
                    wan_up=True,
                    system_leds=override,
                    white_brightness="0",
                    amber_brightness="255",
                )
                res = subprocess.run([str(script)], env=env, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual((sysfs / "class/leds/white:wan/brightness").read_text().strip(), "0")
                self.assertEqual((sysfs / "class/leds/amber:wan/brightness").read_text().strip(), "255")

    def test_ignores_other_boards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script, env, sysfs = self._setup_env(
                Path(td),
                board_name="mercusys,mr80x-v2",
                wan_up=True,
                white_brightness="0",
                amber_brightness="0",
            )
            res = subprocess.run([str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual((sysfs / "class/leds/white:wan/brightness").read_text().strip(), "0")
            self.assertEqual((sysfs / "class/leds/amber:wan/brightness").read_text().strip(), "0")

    def test_hotplug_filters_interface_and_action(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            marker = tmp / "called"
            stub = self._make_executable(tmp / "stub", f"#!/bin/sh\necho called >> {marker}\n")
            hp = self._make_executable(
                tmp / "95-ax23-wan-led",
                self.hotplug_src.replace("/usr/libexec/ax23-wan-led", str(stub)),
            )

            for iface, action, expect in (
                ("wan", "ifup", 1),
                ("wan", "ifdown", 1),
                ("wan6", "ifupdate", 1),
                ("wan", "iflink", 1),
                ("lan", "ifup", 0),
                ("Homelab", "ifup", 0),
                ("wan", "free", 0),
            ):
                if marker.exists():
                    marker.unlink()
                env = os.environ.copy()
                env["INTERFACE"] = iface
                env["ACTION"] = action
                res = subprocess.run([str(hp)], env=env, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
                count = len(marker.read_text().splitlines()) if marker.exists() else 0
                self.assertEqual(count, expect, f"iface={iface} action={action}")

    def test_migration_removes_only_default_v07_wan_led(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            board_file = tmp / "board_name"
            board_file.write_text("tplink,archer-ax23-v2\n")
            uci_log = tmp / "uci.log"

            functions_sh = tmp / "functions.sh"
            functions_sh.write_text(
                "config_load() { :; }\n"
                "config_get() {\n"
                "  local out=\"$1\" sec=\"$2\" key=\"$3\" val=''\n"
                "  case \"$sec:$key\" in\n"
                "    led_wan:sysfs) val='white:wan' ;;\n"
                "    led_wan:trigger) val='netdev' ;;\n"
                "    led_wan:dev) val='wan' ;;\n"
                "    led_wan:mode) val='link' ;;\n"
                "    led_wan_custom:sysfs) val='white:wan' ;;\n"
                "    led_wan_custom:trigger) val='netdev' ;;\n"
                "    led_wan_custom:dev) val='wan' ;;\n"
                "    led_wan_custom:mode) val='link tx rx' ;;\n"
                "    led_lan:sysfs) val='white:lan' ;;\n"
                "    led_lan:trigger) val='netdev' ;;\n"
                "    led_lan:dev) val='br-lan' ;;\n"
                "    led_lan:mode) val='link' ;;\n"
                "  esac\n"
                "  eval \"$out=\\$val\"\n"
                "}\n"
                "config_foreach() {\n"
                "  local cb=\"$1\"\n"
                "  \"$cb\" led_lan\n"
                "  \"$cb\" led_wan\n"
                "  \"$cb\" led_wan_custom\n"
                "}\n"
            )

            bin_dir = tmp / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            self._make_executable(
                bin_dir / "uci",
                f"#!/bin/sh\necho \"$*\" >> {uci_log}\n",
            )

            mig = self._make_executable(
                tmp / "99-ax23-migrate-wan-led",
                self.migrate_src.replace("/tmp/sysinfo/board_name", str(board_file)).replace(
                    "/lib/functions.sh", str(functions_sh)
                ),
            )
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
            res = subprocess.run([str(mig)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            ops = uci_log.read_text().splitlines()
            self.assertEqual(ops, ["-q delete system.led_wan", "-q commit system"])


if __name__ == "__main__":
    unittest.main()
