#!/usr/bin/env python3
"""Host tests for tools/validation/ax23-dhcp-diag.sh (read-only DHCP capture).

Fixtures are synthetic procfs/sysfs trees plus stub ubus/ip/tcpdump/timeout
executables. Shells: AX23_VALIDATE_SHELLS (default "sh"; "dash busybox-ash").
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DIAG = REPO / "tools/validation/ax23-dhcp-diag.sh"

LAN_UP = '{\n\t"up": true,\n\t"pending": false,\n\t"uptime": 41,\n\t"l3_device": "br-lan",\n\t"proto": "static"\n}\n'
LAN_DOWN = LAN_UP.replace('"up": true', '"up": false')
WAN_UP = '{\n\t"up": true,\n\t"pending": false,\n\t"uptime": 9,\n\t"l3_device": "wan",\n\t"proto": "dhcp"\n}\n'
UDP_HDR = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode ref pointer drops\n"
UDP67 = "  12: 00000000:0043 00000000:0000 07 00000000:00000000 00:00000000 00000000     0        0 4711 2 0000000000000000 {drops}\n"
UDP53 = "  40: 0101A8C0:0035 00000000:0000 07 00000000:00000000 00:00000000 00000000   453        0 4712 2 0000000000000000 0\n"
SNMP = ("Udp: InDatagrams NoPorts InErrors OutDatagrams RcvbufErrors SndbufErrors InCsumErrors IgnoredMulti MemErrors\n"
        "Udp: 812 3 0 790 0 0 0 0 0\n")
CONF = ("dhcp-range=set:lan,192.168.1.100,192.168.1.249,255.255.255.0,12h\n"
        "no-dhcp-interface=wan\n")
GOOD_LOG = ("Sat Dec 12 17:46:35 2026 daemon.info dnsmasq-dhcp[1]: DHCPDISCOVER(br-lan) 192.168.1.152 02:00:00:00:00:01\n"
            "Sat Dec 12 17:46:35 2026 daemon.info dnsmasq-dhcp[1]: DHCPOFFER(br-lan) 192.168.1.152 02:00:00:00:00:01\n"
            "Sat Dec 12 17:46:35 2026 daemon.info dnsmasq-dhcp[1]: DHCPREQUEST(br-lan) 192.168.1.152 02:00:00:00:00:01\n"
            "Sat Dec 12 17:46:35 2026 daemon.info dnsmasq-dhcp[1]: DHCPACK(br-lan) 192.168.1.152 02:00:00:00:00:01 host\n")
REFUSED_LOG = ("Thu Jan  1 00:00:23 1970 user.notice dnsmasq: found already running DHCP-server on interface 'br-lan' "
               "refusing to start, use 'option force 1' to override\n")


def shells():
    out = []
    for s in os.environ.get("AX23_VALIDATE_SHELLS", "sh").split():
        if s == "busybox-ash" and shutil.which("busybox"):
            out.append(["busybox", "ash"])
        elif shutil.which(s):
            out.append([s])
    return out or [["sh"]]


def stub(bindir, name, body):
    f = bindir / name
    f.write_text("#!/bin/sh\n" + body)
    f.chmod(f.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def tree(root, *, lan=LAN_UP, addr="9: br-lan    inet 192.168.1.1/24 brd 192.168.1.255 scope global br-lan\n",
         ports=(("lan1", 3), ("phy0-ap0", 3)), udp67=True, drops=0, conf=CONF, stamp=None, log=GOOD_LOG,
         pid="5419", tcpdump=False):
    w = lambda rel, txt: (root / rel).parent.mkdir(parents=True, exist_ok=True) or (root / rel).write_text(txt)
    w("proc/uptime", "612.40 1000.00\n")
    w("proc/mounts", "none / tmpfs rw 0 0\n")
    w("proc/net/udp", UDP_HDR + (UDP67.format(drops=drops) if udp67 else "") + UDP53)
    w("proc/net/snmp", SNMP)
    w("tmp/sysinfo/board_name", "tplink,archer-ax23-v2\n")
    w("etc/openwrt_release", "DISTRIB_REVISION='r0+37094-98b1185d03'\n")
    w("tmp/dhcp.leases", "1797140795 02:00:00:00:00:01 192.168.1.152 * 01:02:00:00:00:00:01\n")
    w("sys/class/net/br-lan/statistics/rx_packets", "1200\n")
    w("sys/class/net/br-lan/statistics/tx_packets", "900\n")
    w("sys/class/net/br-lan/bridge/forward_delay", "1500\n")
    w("sys/class/net/br-lan/bridge/stp_state", "0\n")
    for name, state in ports:
        w(f"sys/class/net/br-lan/brif/{name}/state", f"{state}\n")
        w(f"sys/class/net/{name}/carrier", "1\n")
        w(f"sys/class/net/{name}/operstate", "up\n")
    if conf is not None:
        w("var/etc/dnsmasq.conf.cfg01411c", conf)
    if stamp is not None:
        w("var/run/dnsmasq.cfg01411c.br-lan.dhcp", f"{stamp}\n")
    w("pidof-dnsmasq.txt", f"{pid}\n" if pid else "")
    w("logread.txt", log)
    w("dmesg.txt", "[   23.678789] rtl8365mb-mdio 90000.mdio-1:1d lan1: Link is Up - 1Gbps/Full\n"
                   "[   23.686371] br-lan: port 1(lan1) entered forwarding state\n")
    w("ubus-lan.json", lan)
    w("ubus-wan.json", WAN_UP)
    w("ubus-service.json", '{\n\t"dnsmasq": {\n\t\t"instances": {\n\t\t\t"cfg01411c": {\n\t\t\t\t"running": true,\n\t\t\t\t"pid": 5419\n')
    w("ubus-events.txt", '{ "network.interface": {"action":"ifup","interface":"lan"} }\n'
                         '{ "ubus.object.add": {"id":123,"path":"dnsmasq"} }\n')
    w("ip-addr.txt", addr)
    bindir = root / "bin"
    bindir.mkdir(exist_ok=True)
    stub(bindir, "ubus", 'R="$AX23_STAGE_ROOT"\ncase "$*" in\n'
                         '*network.interface.lan*) cat "$R/ubus-lan.json" ;;\n'
                         '*network.interface.wan*) cat "$R/ubus-wan.json" ;;\n'
                         '*"service list"*|*service\\ list*) cat "$R/ubus-service.json" ;;\n'
                         '*listen*) cat "$R/ubus-events.txt" ;;\n*) exit 4 ;;\nesac\n')
    stub(bindir, "ip", 'R="$AX23_STAGE_ROOT"\ncase "$*" in\n*"addr show dev br-lan"*) cat "$R/ip-addr.txt" ;;\n'
                       '*addr*) cat "$R/ip-addr.txt" ;;\n*) : ;;\nesac\n')
    if tcpdump:
        stub(bindir, "timeout", 'shift; exec "$@"\n')
        stub(bindir, "tcpdump", 'echo "$*" > "$AX23_STAGE_ROOT/tcpdump-args.txt"\n'
                                'echo "12:00:00.1 02:00:00:00:00:01 > ff:ff:ff:ff:ff:ff, IPv4, length 342: 0.0.0.0.68 > 255.255.255.255.67: BOOTP/DHCP, Request from 02:00:00:00:00:01, length 300"\n')
    return root


def run(sh, root, *args):
    env = dict(os.environ, AX23_STAGE_ROOT=str(root), PATH=f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}")
    if sh == ["busybox", "ash"]:
        # This BusyBox build runs applets in preference to PATH commands, so
        # bare `ip` can escape the fixture and inspect the host network. Define
        # the same command stub as a shell function while sourcing the script.
        cmd = ["busybox", "ash", "-c",
               'ip() { "$AX23_STAGE_ROOT/bin/ip" "$@"; }; . "$0" "$@"',
               str(DIAG), *args]
    else:
        cmd = sh + [str(DIAG), *args]
    return subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)


def sigs(out):
    m = re.search(r"^signals=(.*)$", out, re.M)
    return set(m.group(1).split()) - {"none"} if m else None


class DhcpDiag(unittest.TestCase):
    def snap(self, expect_rc, expect, **kw):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                r = run(sh, tree(Path(td), **kw), "snapshot", "t1")
                self.assertEqual(r.returncode, expect_rc, (sh, r.stdout[-2000:], r.stderr))
                self.assertEqual(sigs(r.stdout), set(expect), (sh, r.stdout[-1500:]))
                yield r.stdout

    def test_healthy_has_no_signal(self):
        for out in self.snap(0, []):
            self.assertIn("dhcp-range=set:lan", out)
            self.assertIn("log.DHCPDISCOVER=1", out)
            self.assertIn("log.DHCPACK=1", out)
            self.assertIn("lan.up=true", out)
            self.assertIn("udp67=1 0 0", out)
            self.assertIn("snmp_udp=812 3 0 0", out)
            self.assertIn("lan1=state=3", out)

    def test_cached_dhcp_check_refusal(self):
        for out in self.snap(1, ["DHCP_CHECK_REFUSED"], stamp=1, log=REFUSED_LOG):
            self.assertIn("dnsmasq.cfg01411c.br-lan.dhcp=1", out)
            self.assertIn("log.refusing to start=1", out)

    def test_refusal_seen_only_in_log(self):
        list(self.snap(1, ["DHCP_CHECK_REFUSED_LOG"], log=REFUSED_LOG))

    def test_stamp_zero_is_not_a_refusal(self):
        list(self.snap(0, [], stamp=0))

    def test_no_dhcp_socket_and_no_range(self):
        list(self.snap(1, ["NO_UDP67_SOCKET", "NO_DHCP_RANGE"], udp67=False, conf="no-dhcp-interface=wan\n"))

    def test_bridge_excluded(self):
        list(self.snap(1, ["NO_DHCP_ON_BRIDGE"], conf=CONF + "no-dhcp-interface=br-lan\n"))

    def test_socket_drops(self):
        list(self.snap(1, ["UDP67_DROPS"], drops=7))

    def test_dnsmasq_down_and_config_missing(self):
        list(self.snap(1, ["DNSMASQ_NOT_RUNNING", "NO_DNSMASQ_CONFIG"], pid="", conf=None))

    def test_interface_and_bridge_state(self):
        list(self.snap(1, ["IFACE_DOWN", "BRIDGE_NO_IPV4", "NO_FORWARDING_PORT"], lan=LAN_DOWN, addr="",
                       ports=(("lan1", 0), ("phy0-ap0", 4))))

    def test_dnsmasq_log_errors(self):
        log = GOOD_LOG + "x dnsmasq-dhcp[1]: no address range available for DHCP request via br-lan\n"
        list(self.snap(1, ["NO_ADDRESS_RANGE_LOG"], log=log))

    def test_watch_captures_on_signal_change_only(self):
        for sh in shells():
            with tempfile.TemporaryDirectory() as td:
                root = tree(Path(td), stamp=1)
                out = root / "cap"
                r = run(sh, root, "watch", "1", "3", str(out))
                self.assertEqual(r.returncode, 0, r.stderr)
                rows = (out / "watch.csv").read_text().splitlines()
                self.assertEqual(len(rows), 4)
                self.assertEqual(len(rows[0].split(",")), len(rows[1].split(",")))
                self.assertTrue(rows[1].endswith("DHCP_CHECK_REFUSED"), rows[1])
                self.assertEqual(sorted(p.name for p in out.glob("capture-*.txt")), ["capture-1.txt"])
                self.assertIn("label=watch-1", (out / "capture-1.txt").read_text())

    def test_watch_healthy_writes_no_capture(self):
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td))
            r = run(shells()[0], root, "watch", "1", "2", str(root / "cap"))
            self.assertEqual(r.returncode, 0)
            self.assertEqual(list((root / "cap").glob("capture-*")), [])
            self.assertIn(",1,192.168.1.1/24,2,1,0,0,812,3,0,0,1200,1,1,1,none", r.stdout)

    def test_client_hostnames_masked(self):
        log = GOOD_LOG.replace(" host\n", " Alices-Phone\n")
        for out in self.snap(0, [], log=log):
            self.assertNotIn("Alices-Phone", out)
            self.assertIn("DHCPACK(br-lan) 192.168.1.152 02:00:00:00:00:01 <host>", out)
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td))
            (root / "ubus-events.txt").write_text('{ "dhcp.ack": {"mac":"02:00:00:00:00:01","ip":"192.168.1.152","name":"Alices-Phone"} }\n')
            r = run(shells()[0], root, "events", "5")
            self.assertNotIn("Alices-Phone", r.stdout)
            self.assertIn('"name":"<host>"', r.stdout)

    def test_one_log_pass_per_watch_sample(self):
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td))
            stub(root / "bin", "tail", 'echo x >> "$AX23_STAGE_ROOT/tail-calls"; exec /usr/bin/env -i PATH=/usr/bin:/bin tail "$@"\n')
            r = run(shells()[0], root, "watch", "1", "2", str(root / "cap"))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len((root / "tail-calls").read_text().split()), 2)

    def test_events_timestamped_and_bounded(self):
        with tempfile.TemporaryDirectory() as td:
            r = run(shells()[0], tree(Path(td)), "events", "5")
            self.assertEqual(r.returncode, 0)
            self.assertRegex(r.stdout, r"(?m)^612\.40 \{ \"ubus\.object\.add\": .*dnsmasq")
            self.assertIn("2000 lines", r.stdout)

    def test_pcap_requires_tcpdump_and_is_bounded(self):
        with tempfile.TemporaryDirectory() as td:
            r = run(shells()[0], tree(Path(td)), "pcap", "10")
            if shutil.which("tcpdump") is None:
                self.assertEqual(r.returncode, 2)
                self.assertIn("tcpdump not installed", r.stdout)
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td), tcpdump=True)
            r = run(shells()[0], root, "pcap", "10", "5")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("BOOTP/DHCP, Request", r.stdout)
            args = (root / "tcpdump-args.txt").read_text()
            self.assertIn("-c 5", args)
            self.assertIn("-s 342", args)
            self.assertNotRegex(args, r"-[A-Za-z]*[vwX]")

    def test_usage_errors(self):
        with tempfile.TemporaryDirectory() as td:
            root = tree(Path(td))
            for a in ([], ["bogus"], ["snapshot", "bad label"], ["watch", "0", "3"], ["watch", "1", "7201"],
                      ["watch", "x", "1"], ["events", "0"], ["events", "3601"], ["pcap", "601"], ["pcap", "5", "201"]):
                r = run(shells()[0], root, *a)
                self.assertEqual(r.returncode, 64, (a, r.stdout))

    def test_static_read_only(self):
        body = "\n".join(l for l in DIAG.read_text().splitlines() if not l.lstrip().startswith("#"))
        forbidden = (r"\b(udhcpc\s+-|uci (-q )?(set|commit|delete|add)|/etc/init\.d/|ifup|ifdown|ip (link|addr|route) "
                     r"(set|add|del|flush|replace)|brctl (add|del)|bridge link set|nft (add|delete|flush|insert|-f)|"
                     r"(?<!-)kill(all)? |sysctl -w|modprobe|rmmod|wifi (up|down|reload)|ubus call [^ ]+ (restart|reload|up|down|signal))\b")
        self.assertIsNone(re.search(forbidden, body), re.search(forbidden, body))
        self.assertNotRegex(body, r">\s*\"?\$\(p /(sys|proc|var|etc)")
        self.assertNotRegex(body, r"tcpdump[^\n]*-(w|v)")


if __name__ == "__main__":
    unittest.main()
