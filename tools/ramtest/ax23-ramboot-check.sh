#!/bin/sh
# AX23 V2 RAM-boot verification. READ-ONLY: no flash, UCI, U-Boot env or MTD writes.
# Run on the router (BusyBox ash) after a TFTP RAM boot, e.g. from the PC:
#   ssh root@192.168.1.1 'sh -s' < ax23-ramboot-check.sh > ramboot-check.txt
#   ssh root@192.168.1.1 'sh -s' early < ax23-ramboot-check.sh   # pre-/init flash checks only
# MAC addresses are masked in the output. Keep the output private anyway.
MODE=${1:-full}
mask() { sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g'; }
sec() { echo; echo "=== $*"; }
FAIL=0; fail() { echo "FAIL: $*"; FAIL=$((FAIL+1)); }
pass() { echo "PASS: $*"; }

sec "identity"
cat /tmp/sysinfo/board_name 2>/dev/null; grep -E 'DISTRIB_(REVISION|TARGET)' /etc/openwrt_release 2>/dev/null
uname -r; cat /proc/cmdline | mask

sec "root filesystem is RAM (initramfs)"
r=$(awk '$2=="/"{print $3}' /proc/mounts | tail -1); echo "rootfs type: $r"
case "$r" in rootfs|tmpfs|ramfs) pass "root is in RAM";; *) fail "root is not RAM ($r) - this is not a RAM boot";; esac

sec "MTD write protection (DT read-only flags)"
STRICT=0; [ -e /proc/device-tree/ax23,ram-test-read-only ] && STRICT=1
echo "RAM-test read-only image: $STRICT (1 = every partition must be read-only)"
# MTD_WRITEABLE = 0x400 in /sys/class/mtd/mtdN/flags
for d in /sys/class/mtd/mtd[0-9]*; do
  [ -f "$d/name" ] || continue; n=$(cat $d/name); f=$(cat $d/flags)
  w=$(( f & 0x400 )); [ $w -ne 0 ] && st=WRITABLE || st=ro
  echo "$(basename $d) $n flags=$f $st"
  if [ $STRICT = 1 ]; then [ $w -eq 0 ] || fail "$n must be read-only in the RAM-test image"; continue; fi
  case "$n" in 0:SBL1|0:MIBIB|0:BOOTCONFIG|0:BOOTCONFIG1|0:QSEE|0:DEVCFG|0:CDT|0:APPSBL|0:ART|0:TRAINING|tp_data|radio)
    [ $w -eq 0 ] || fail "$n must be read-only";;
  esac
done
cat /proc/mtd

sec "UBI / flash kernel messages"
dmesg | grep -iE 'ubi|mtd|nand|spinand|EROFS|read-only' | mask | tail -30

sec "switch family (identifies your hardware batch)"
dmesg | grep -iE 'rtl8365mb|RTL8367|realtek' | mask | head -10

sec "UBI attachment (should be none in a RAM boot)"
if ls /sys/class/ubi/ 2>/dev/null | grep -q ubi; then
  ls /sys/class/ubi/; for u in /sys/class/ubi/ubi[0-9]; do [ -d $u ] && echo "$u mtd_num=$(cat $u/mtd_num)"; done
  echo "WARN: UBI attached - ubihealthd may scrub (write) blocks. Stop it: /etc/init.d/ubihealthd stop"
else pass "no UBI device attached"; fi

[ "$MODE" = early ] && { echo; echo "early checks done, failures=$FAIL"; exit $FAIL; }

sec "board data installed"
for c in IPQ5018 QCN6122; do
  f=/lib/firmware/ath11k/$c/hw1.0/board-2.bin
  if [ -f $f ]; then echo "$c $(sha256sum $f | cut -c1-16) $(wc -c < $f) bytes"; else fail "$c board-2.bin missing"; fi
done
[ -e /lib/firmware/ath11k/AX23-V2-BOARD-DATA-MISSING ] && fail "board-data-missing marker present"
[ -n "${EXPECTED_IPQ5018_SHA:-}" ] && echo "expected IPQ5018: $EXPECTED_IPQ5018_SHA"
[ -n "${EXPECTED_QCN6122_SHA:-}" ] && echo "expected QCN6122: $EXPECTED_QCN6122_SHA"

sec "per-unit caldata extracted from 0:ART by hotplug (RAM files)"
for f in /lib/firmware/ath11k/IPQ5018/hw1.0/cal-ahb-*.bin /lib/firmware/ath11k/QCN6122/hw1.0/cal-ahb-*.bin; do
  [ -f "$f" ] && echo "$f $(wc -c < $f) bytes" || echo "absent: $f"
done

sec "ath11k / remoteproc kernel log"
dmesg | grep -iE 'ath11k|q6v5|remoteproc|wcss|qmi|bdf|board|caldata|cal data|regd|firmware' | mask | tail -80
dmesg | grep -qE 'failed to fetch board|qmi failed to load|failed to load CAL|-12$' && fail "board/cal load error in dmesg"
dmesg | grep -qiE 'crash|fatal|Oops|BUG:' && fail "crash/oops lines in dmesg (see above)"

sec "radios"
for p in /sys/class/ieee80211/*; do [ -d "$p" ] && echo "$(basename $p): $(readlink $p/device | sed 's#.*/##')"; done
cnt=$(ls /sys/class/ieee80211 2>/dev/null | wc -l); echo "phy count: $cnt"
[ "$cnt" -ge 2 ] && pass "two wiphys registered" || fail "expected 2 wiphys, found $cnt"
iw reg get 2>/dev/null | head -20
iw dev 2>/dev/null | mask
for p in $(ls /sys/class/ieee80211 2>/dev/null); do iw phy $p info 2>/dev/null | grep -E 'Band [12]:|\* [0-9]+ MHz.*dBm' | head -8; done

sec "memory"
grep -E 'MemTotal|MemAvailable' /proc/meminfo
echo; echo "SUMMARY: failures=$FAIL"
exit $FAIL
