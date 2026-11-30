"""Exercise the shipped shell entry point with fake OF, sysfs, procfs and UCI."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "package/ax23-radio/files"


SHELL_CMD = ["busybox", "sh"] if shutil.which("busybox") else ["sh"]


@unittest.skipUnless(os.name == "posix" and all(shutil.which(cmd) for cmd in
                     ("flock", "hexdump")), "requires Linux host utilities")
class RadioService(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.state = self.root / "run"
        self.board = self.put("board", "tplink,archer-ax23-v2")
        self.uci_log = self.root / "uci-log"
        self.put("bin/uci", """#!/bin/sh
printf '%s\\n' "$*" >> "$TEST_ROOT/uci-log"
[ "$1" = -q ] && [ "$2" = get ] || exit 77
cat "$TEST_ROOT/uci/$3" 2>/dev/null
""").chmod(0o755)
        self.put("bin/iw", """#!/bin/sh
[ "$1" = dev ] || exit 77
cat "$TEST_ROOT/wifi-devices" 2>/dev/null
""").chmod(0o755)
        self.put("functions.sh", """config_load() { :; }
config_foreach() { [ ! -f "$TEST_ROOT/override" ] || "$1" test; }
config_get() { led=$(cat "$TEST_ROOT/override"); }
""")
        service = (FILES / "ax23-radio").read_text()
        service = service.replace("sys=/sys", 'sys="$TEST_ROOT/sys"')
        service = service.replace("proc=/proc", 'proc="$TEST_ROOT/proc"')
        service = service.replace("state=/var/run/ax23-radio", 'state="$TEST_ROOT/run"')
        service = service.replace("/tmp/sysinfo/board_name", "$TEST_ROOT/board")
        service = service.replace(". /lib/functions.sh", '. "$TEST_ROOT/functions.sh"')
        # Emulate kernel -EIO for a managed IRQ while still allowing reads.
        service = service.replace("write_affinity() {", """write_affinity() {
		if [ "$1" = 1 ] && [ -f "$TEST_ROOT/managed" ]; then
			return 1
		fi""")
        self.script = self.put("script", service)
        self.env = dict(os.environ, TEST_ROOT=str(self.root),
                        PATH=f"{self.root / 'bin'}:{os.environ['PATH']}")
        self.dt = "sys/firmware/devicetree/base"
        self.node5 = f"{self.dt}/soc/wifi@b00a040"
        self.node2 = f"{self.dt}/soc/wifi@c000000"
        self.put(f"{self.dt}/aliases/ax23-wifi-5g", b"/soc/wifi@b00a040\x00")
        self.put(f"{self.dt}/aliases/ax23-wifi-2g", b"/soc/wifi@c000000\x00")
        self.put(f"{self.node5}/compatible", b"qcom,qcn6122-wifi\x00")
        self.put(f"{self.node2}/compatible", b"qcom,ipq5018-wifi\x00")
        self.put(f"{self.node5}/interrupts",
                 b"".join(struct.pack(">III", 0, n, 1) for n in range(416, 429)))
        self.put("sys/devices/system/cpu/online", "0-1\n")
        self.put("proc/irq/default_smp_affinity", "3\n")
        self.uci("irq_enabled", "1")
        self.uci("irq_cpu", "1")

    def put(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, bytes):
            path.write_bytes(value)
        else:
            path.write_text(value)
        return path

    def uci(self, option, value):
        return self.put(f"uci/ax23_radio.tuning.{option}", f"{value}\n")

    def irq(self, irq=97, intid=453, action="DP_EXT_IRQ", chip="GIC-0", mask="3"):
        self.put(f"sys/kernel/irq/{irq}/actions", action)
        self.put(f"sys/kernel/irq/{irq}/chip_name", chip)
        self.put(f"sys/kernel/irq/{irq}/hwirq", str(intid))
        self.put(f"proc/irq/{irq}/affinity_hint", "0\n")
        self.put(f"proc/irq/{irq}/smp_affinity", f"{mask}\n")
        return self.put(f"proc/irq/{irq}/smp_affinity_list", "0-1\n")

    def interrupts_line(self, irq, intid, chip, action):
        path = self.root / "proc/interrupts"
        lines = path.read_text().splitlines() if path.exists() else []
        lines.append(f" {irq}: 10 0 {chip} {intid} Edge {action}")
        path.write_text("\n".join(lines) + "\n")

    def phy(self, phy, node):
        link = self.root / f"sys/class/ieee80211/{phy}/device/of_node"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.root / node)

    def interface(self, name, phy):
        link = self.root / f"sys/class/net/{name}/phy80211"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.root / f"sys/class/ieee80211/{phy}")

    def led(self, band):
        path = f"sys/class/leds/white:wlan{band}"
        self.put(f"{path}/trigger", "[none] netdev\n")
        self.put(f"{path}/device_name", "\n")
        for mode in ("link", "rx", "tx"):
            self.put(f"{path}/{mode}", "0\n")
        return self.root / path

    def run_service(self, action):
        subprocess.run([*SHELL_CMD, self.script, action], check=True,
                       env=self.env, capture_output=True, text=True)
        if self.uci_log.exists():
            self.assertTrue(all(line.startswith("-q get ") for line in
                                self.uci_log.read_text().splitlines()))

    def test_start_event_restart_and_stop(self):
        target = self.irq()
        self.run_service("event")
        self.assertEqual(target.read_text(), "0-1\n")
        self.run_service("start")
        journal = self.state / "irq.97"
        self.assertEqual(journal.read_text(), "453 0-1 1\n")
        for _ in range(3):
            self.run_service("event")
            self.assertEqual(target.read_text(), "1\n")
            self.assertEqual(journal.read_text(), "453 0-1 1\n")
        self.run_service("stop")
        self.assertEqual(target.read_text(), "0-1\n")
        self.assertFalse(journal.exists())
        self.run_service("event")
        self.assertEqual(target.read_text(), "0-1\n")
        self.run_service("start")
        self.assertEqual(target.read_text(), "1\n")

    def test_reprobe_new_virq_and_reboot(self):
        first = self.irq()
        self.run_service("start")
        (self.root / "sys/kernel/irq/97/actions").unlink()
        second = self.irq(117)
        self.run_service("event")
        self.assertEqual(first.read_text(), "1\n")
        self.assertEqual(second.read_text(), "1\n")
        self.assertFalse((self.state / "irq.97").exists())
        shutil.rmtree(self.state)
        second.write_text("0-1\n")
        self.run_service("start")
        self.assertEqual(second.read_text(), "1\n")

    def test_missing_renamed_shared_non_gic_or_other_irq(self):
        others = [self.irq(96, intid=330), self.irq(97, action="renamed"),
                  self.irq(98, action="DP_EXT_IRQ,eth0"), self.irq(99, chip="GPIO"),
                  self.irq(101, mask="1")]
        missing = self.irq(111)
        (self.root / "sys/kernel/irq/111/actions").unlink()
        self.run_service("start")
        for path in [missing, *others]:
            self.assertEqual(path.read_text(), "0-1\n")

    def test_wrong_board_malformed_of_single_core_and_disabled(self):
        target = self.irq()
        self.board.write_text("tplink,other")
        self.run_service("start")
        self.assertFalse(self.state.exists())
        self.board.write_text("tplink,archer-ax23-v2")
        online = self.put("sys/devices/system/cpu/online", "0\n")
        self.run_service("start")
        self.assertEqual(target.read_text(), "0-1\n")
        online.write_text("0,2-3\n")
        self.run_service("event")
        self.assertEqual(target.read_text(), "0-1\n")
        online.write_text("0-1\n")
        of_irq = self.root / self.node5 / "interrupts"
        good = of_irq.read_bytes()
        of_irq.write_bytes(good[:-4])
        self.run_service("event")
        self.assertEqual(target.read_text(), "0-1\n")
        of_irq.write_bytes(good)
        self.uci("irq_enabled", "0")
        self.run_service("event")
        self.assertEqual(target.read_text(), "0-1\n")

    def test_kernel_rejection_affinity_hint_and_external_override(self):
        target = self.irq()
        managed = self.put("managed", "")
        self.run_service("start")
        self.assertEqual(target.read_text(), "0-1\n")
        self.assertFalse((self.state / "irq.97").exists())
        managed.unlink()
        hint = self.put("proc/irq/97/affinity_hint", "2\n")
        self.run_service("event")
        self.assertEqual(target.read_text(), "0-1\n")
        hint.write_text("00000000,00000000\n")
        self.run_service("event")
        self.assertEqual(target.read_text(), "1\n")
        target.write_text("0\n")
        self.put("proc/irq/97/smp_affinity", "1\n")
        self.run_service("event")
        self.run_service("stop")
        self.assertEqual(target.read_text(), "0\n")

    def test_hotplug_dispatch_uses_cfg80211_device_type(self):
        hotplug = (FILES / "ax23-radio.hotplug").read_text()
        hotplug = self.put("hotplug", hotplug.replace("/usr/libexec/ax23-radio", "echo"))
        for subsystem, action, device_type, expected in (
            ("net", "add", "", ""),
            ("net", "add", "wlan", "event\n"),
            ("net", "move", "wlan", "event\n"),
            ("net", "remove", "wlan", "event\n"),
            ("ieee80211", "add", "", "event\n"),
        ):
            with self.subTest(subsystem=subsystem, action=action, device_type=device_type):
                env = dict(self.env, SUBSYSTEM=subsystem, ACTION=action, DEVTYPE=device_type)
                result = subprocess.run([*SHELL_CMD, hotplug], check=True,
                                        env=env, capture_output=True, text=True)
                self.assertEqual(result.stdout, expected)

    def test_radio_aliases_and_existing_led_configuration(self):
        self.phy("phy7", self.node2)
        self.phy("phy2", self.node5)
        self.interface("scan5", "phy2")
        self.interface("z5-main", "phy2")
        self.interface("a5-guest", "phy2")
        self.interface("a2-sta", "phy7")
        self.interface("z2-main", "phy7")
        inventory = self.put("wifi-devices", """phy#2
    Interface scan5
        type monitor
    Interface z5-main
        type AP
    Interface a5-guest
        type AP
phy#7
    Interface a2-sta
        type managed
    Interface z2-main
        type AP
""")
        led2 = self.led("2g")
        led5 = self.led("5g")
        self.run_service("start")
        self.assertEqual((led2 / "device_name").read_text(), "z2-main\n")
        self.assertEqual((led5 / "device_name").read_text(), "a5-guest\n")
        for led in (led2, led5):
            self.assertEqual((led / "trigger").read_text(), "netdev\n")
            self.assertEqual((led / "link").read_text(), "1\n")
            self.assertEqual((led / "rx").read_text(), "0\n")
            self.assertEqual((led / "tx").read_text(), "0\n")
            (led / "trigger").write_text("[netdev] none\n")

        self.uci("led_mode", "activity")
        self.run_service("event")
        for led in (led2, led5):
            for mode in ("link", "rx", "tx"):
                self.assertEqual((led / mode).read_text(), "1\n")
        self.uci("led_mode", "link")
        self.run_service("event")
        for led in (led2, led5):
            self.assertEqual((led / "link").read_text(), "1\n")
            self.assertEqual((led / "rx").read_text(), "0\n")
            self.assertEqual((led / "tx").read_text(), "0\n")

        (self.root / "sys/class/net/a5-guest/phy80211").unlink()
        self.run_service("event")
        self.assertEqual((led5 / "device_name").read_text(), "z5-main\n")
        inventory.write_text("phy#7\n    Interface a2-sta\n        type managed\n")
        self.put("override", "white:wlan5g")
        (led5 / "trigger").write_text("[timer] netdev\n")
        self.put("uci/system.@system[-1].leds_off", "1\n")
        self.run_service("event")
        self.assertEqual((led2 / "device_name").read_text(), "z2-main\n")
        self.put("uci/system.@system[-1].leds_off", "0\n")
        self.run_service("event")
        self.assertEqual((led2 / "device_name").read_text(), "a2-sta\n")
        self.assertEqual((led5 / "trigger").read_text(), "[timer] netdev\n")
        inventory.write_text("")
        self.run_service("event")
        self.assertEqual((led2 / "device_name").read_text(), "\n")

    def test_ce_irq_opt_in_and_rollback(self):
        dp = self.irq(97, intid=453, action="DP_EXT_IRQ")
        ce1_5g = self.irq(64, intid=449, action="ce1")
        ce2_5g = self.irq(65, intid=450, action="ce2")
        ce1_2g = self.irq(40, intid=330, action="ce1")  # not in QCN6122 DT
        self.uci("irq_include_ce", "0")
        self.run_service("start")
        self.assertEqual(dp.read_text(), "1\n")
        self.assertEqual(ce1_5g.read_text(), "0-1\n")
        self.assertEqual(ce2_5g.read_text(), "0-1\n")
        self.assertEqual(ce1_2g.read_text(), "0-1\n")

        self.uci("irq_include_ce", "1")
        self.run_service("event")
        self.assertEqual(dp.read_text(), "1\n")
        self.assertEqual(ce1_5g.read_text(), "1\n")
        self.assertEqual(ce2_5g.read_text(), "1\n")
        self.assertEqual(ce1_2g.read_text(), "0-1\n")

        self.uci("irq_include_ce", "0")
        self.run_service("event")
        self.assertEqual(dp.read_text(), "1\n")
        self.assertEqual(ce1_5g.read_text(), "0-1\n")
        self.assertEqual(ce2_5g.read_text(), "0-1\n")
        self.assertFalse((self.state / "irq.64").exists())
        self.assertFalse((self.state / "irq.65").exists())

    def test_empty_chip_name_falls_back_to_proc_interrupts(self):
        # Linux 6.18 GIC-400 uses irq_print_chip(), leaving /sys/kernel/irq/*/chip_name empty.
        gic_irq = self.irq(70, intid=455, action="DP_EXT_IRQ", chip="")
        gpio_irq = self.irq(71, intid=456, action="DP_EXT_IRQ", chip="")
        self.interrupts_line(70, 455, "GIC-0", "DP_EXT_IRQ")
        self.interrupts_line(71, 456, "GPIO", "DP_EXT_IRQ")
        self.run_service("start")
        self.assertEqual(gic_irq.read_text(), "1\n")
        self.assertEqual(gpio_irq.read_text(), "0-1\n")

    def test_gic_range_rollback_falls_back_to_first_cpu(self):
        # GIC-400 rejects multi-CPU masks like '0-1' on write, accepting single CPU '0'.
        ce1 = self.irq(64, intid=449, action="ce1")
        service = self.script.read_text().replace(
            'write_affinity() {',
            'write_affinity() {\n\t\t[ "$1" != "0-1" ] || return 1',
        )
        self.script.write_text(service)
        self.uci("irq_include_ce", "1")
        self.run_service("start")
        self.assertEqual(ce1.read_text(), "1\n")
        self.uci("irq_include_ce", "0")
        self.run_service("event")
        self.assertEqual(ce1.read_text(), "0\n")
        self.assertFalse((self.state / "irq.64").exists())

    def test_v071_led_migration_preserves_custom_entries(self):
        mig_src = (FILES / "99-ax23-migrate-wifi-leds").read_text()
        mig_src = mig_src.replace("/tmp/sysinfo/board_name", "$TEST_ROOT/board")
        mig_src = mig_src.replace(". /lib/functions.sh", '. "$TEST_ROOT/mig_funcs.sh"')
        mig = self.put("migrate", mig_src)
        self.put("mig_funcs.sh", """config_load() { :; }
config_foreach() {
    for sec in led_wlan2g_def led_wlan5g_custom led_lan_def; do
        "$1" "$sec"
    done
}
config_get() {
    case "$2:$3" in
        led_wlan2g_def:sysfs) eval "$1='white:wlan2g'" ;;
        led_wlan2g_def:trigger) eval "$1='netdev'" ;;
        led_wlan2g_def:dev) eval "$1='phy0-ap0'" ;;
        led_wlan2g_def:mode) eval "$1='link'" ;;
        led_wlan5g_custom:sysfs) eval "$1='white:wlan5g'" ;;
        led_wlan5g_custom:trigger) eval "$1='netdev'" ;;
        led_wlan5g_custom:dev) eval "$1='phy1-ap0'" ;;
        led_wlan5g_custom:mode) eval "$1='link tx rx'" ;;
        led_lan_def:sysfs) eval "$1='white:lan'" ;;
        led_lan_def:trigger) eval "$1='netdev'" ;;
        led_lan_def:dev) eval "$1='br-lan'" ;;
        led_lan_def:mode) eval "$1='link'" ;;
    esac
}
""")
        self.put("bin/uci", """#!/bin/sh
printf '%s\\n' "$*" >> "$TEST_ROOT/mig-uci-log"
""").chmod(0o755)
        subprocess.run([*SHELL_CMD, mig], check=True, env=self.env,
                       capture_output=True, text=True)
        ops = (self.root / "mig-uci-log").read_text().splitlines()
        self.assertEqual(ops, ["-q delete system.led_wlan2g_def", "-q commit system"])


class BuildProfile(unittest.TestCase):
    def test_required_services_and_target_are_selected(self):
        profile = set((ROOT / "configs/v07-validation.diffconfig").read_text().splitlines())
        self.assertTrue({
            "CONFIG_TARGET_qualcommax_ipq50xx_DEVICE_tplink_archer-ax23-v2=y",
            "CONFIG_TARGET_ROOTFS_INITRAMFS=y",
            "CONFIG_PACKAGE_luci=y", "CONFIG_PACKAGE_rpcd=y",
            "CONFIG_PACKAGE_uhttpd=y", "CONFIG_PACKAGE_dropbear=y",
        }.issubset(profile))
        self.assertFalse(any("=n" in option for option in profile))
        config = (FILES / "ax23_radio.config").read_text()
        self.assertIn("option led_mode 'link'", config)
        self.assertIn("option irq_enabled '1'", config)
        self.assertIn("option irq_cpu '1'", config)
        self.assertIn("option irq_include_ce '1'", config)
