#!/bin/sh
# AX23 V2 RAM-boot verification. READ-ONLY: no flash, UCI, U-Boot env or MTD writes.
# Run on the router (BusyBox ash) after a TFTP RAM boot, e.g. from the PC:
#   ssh root@192.168.1.1 'sh -s' < ax23-ramboot-check.sh > ramboot-check.txt
#   ssh root@192.168.1.1 'sh -s' early < ax23-ramboot-check.sh   # pre-/init flash checks only
# MAC addresses are masked in the output. Keep the output private anyway.
MODE=${1:-full}

# Per-radio ath11k load verdict (reads a kernel log on stdin, prints PASS/NOTE/FAIL
# lines, exits with the FAIL count). Two pinned fallbacks are accepted ONLY with
# later evidence on the same device (backports-7.2 fw.c / qmi.c):
#  - "failed to load firmware-2.bin: -12|-2": the user-helper fallback aborts for
#    an absent file (fallback.c returns -ENOMEM); needs "using fw api 1".
#  - "failed to load calibration data from nvmem-cell: N, try file next": needs
#    "firmware request .../cal-<bus>-<dev>.bin size >0" and "caldata type: N".
# Either fallback also needs "qmi firmware init done" for that device later.
# "BDF download sequence completed" is printed on failure too: never evidence.
ath11k_load_verdict() {
	awk '
	function dev(  m) { if (match($0, /ath11k [^ ]+: /)) { m = substr($0, RSTART + 7, RLENGTH - 9); return m } return "" }
	function bad(d, why) { print "FAIL: ath11k " d ": " why; nf++ }
	function msg(d,  i) { i = index(line, d ": "); return i ? substr(line, i + length(d) + 2) : substr(line, index(line, "]") + 2) }
	{
		sub(/\r$/, ""); d = dev(); line = $0
		fw2 = (d != "" && line ~ /failed to load firmware-2\.bin: -(12|2)$/)
		if (!fw2 && (line ~ /[:=(, ]-12([^0-9]|$)/ || line ~ /ENOMEM|Out of memory|page allocation failure|oom-kill/)) {
			bad(d == "" ? "kernel" : d, "memory allocation failure: " msg(d)); next
		}
		if (d == "") next
		seen[d] = 1
		if (line ~ /FW memory mode:/ && done[d]) {
			# a new initialisation attempt begins for this device
			if (pfw[d] || pcal[d]) bad(d, "fallback not completed before re-initialisation")
			done[d] = 0; pfw[d] = 0; pcal[d] = 0; calfile[d] = 0
		}
		if (fw2) { pfw[d] = 1; print "NOTE: ath11k " d ": firmware-2.bin absent, fw API 1 fallback pending"; next }
		if (line ~ /using fw api 1$/) { if (pfw[d]) { pfw[d] = 0; api1[d] = 1 } next }
		if (line ~ /failed to load calibration data from nvmem-cell: -[0-9]+, try file next/) { pcal[d] = 1; print "NOTE: ath11k " d ": no nvmem calibration cell, file fallback pending"; next }
		if (pcal[d] && index(line, "firmware request ") && index(line, "/cal-") && line ~ /\/cal-[a-z]+-[^ ]+\.bin size [1-9][0-9]*$/) { calfile[d] = 1; next }
		if (line ~ /caldata type: [0-9]+$/) { if (pcal[d] && calfile[d]) { pcal[d] = 0; calok[d] = 1 } next }
		if (line ~ /failed to fetch board|qmi failed to fetch board file|qmi failed to load bdf file|failed to load board data file|qmi failed to download BDF|failed to load CAL|qmi failed to load caldata|invalid calibration data length|Booting without cal data|qmi mem size is low|qmi failed to respond fw mem req|failed to get reserved memory region for q6-region|firmware image too small|failed to load firmware-2\.bin|failed to load m3 firmware|Failed to get m3 memory resource|Failed to load MDT segments|Invalid firmware size|Failed to request firmware|qmi ioremap error|failed to fetch board-2|board data not found|failed to boot|failed to power up|failed to start firmware|fail to assign memory|qmi failed to (send|wait)|firmware crashed|crash dump|failed to load %s/) {
			bad(d, msg(d)); next
		}
		if (line ~ /failed to get reserved memory region for m3-dump/) { print "NOTE: ath11k " d ": no m3-dump reservation; type-3 segment omitted (optional M3 crash dump)"; next }
		if (line ~ /qmi ignore invalid mem req type/) { print "NOTE: ath11k " d ": " substr(line, index(line, "qmi ignore")); next }
		if (line ~ /qmi firmware init done$/) {
			if (pfw[d]) bad(d, "firmware init done but the fw API 1 fallback was never confirmed")
			if (pcal[d]) bad(d, "firmware init done without file calibration evidence after the nvmem fallback")
			done[d] = 1; everdone[d] = 1; next
		}
	}
	END {
		for (d in seen) {
			if (pfw[d]) bad(d, "fw API fallback without later success (log incomplete or load failed)")
			if (pcal[d]) bad(d, "calibration fallback without a loaded cal file (log incomplete or load failed)")
			if ((api1[d] || calok[d]) && !done[d]) bad(d, "fallback taken but no later qmi firmware init done (log incomplete or load failed)")
			if (done[d] && !pfw[d] && !pcal[d]) print "PASS: ath11k " d ": firmware init done" (api1[d] ? ", fw API 1 fallback confirmed" : "") (calok[d] ? ", file calibration loaded" : "")
		}
		exit nf
	}'
}

if [ "$MODE" = logcheck ]; then
	# Replay a saved UART/dmesg log: sh ax23-ramboot-check.sh logcheck FILE
	[ -r "${2:-}" ] || { echo "usage: $0 logcheck FILE" >&2; exit 64; }
	v=$(ath11k_load_verdict < "$2"); n=$?; [ -n "$v" ] && echo "$v"
	# A verdict needs a PASS or FAIL for a device; NOTE lines alone (e.g. the
	# "qmi ignore" line that debug_mask=0 still prints) prove nothing.
	case "$v" in *"PASS: ath11k "*|*"FAIL: ath11k "*) ;; *) echo "UNKNOWN: no ath11k load verdict in $2 (debug_mask 0x60 not set, or log incomplete)"; echo "SUMMARY: failures=$n unknown=1"; exit 2;; esac
	echo "SUMMARY: failures=$n"; [ "$n" -eq 0 ] && exit 0; exit 1
fi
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
dmesg | grep -iE 'rtl8365mb|RTL8367|realtek' | head -10 | mask

sec "UBI attachment (RAM test: only read-only data/tp_data; authoritative gate is ax23-stage-capture.sh A)"
# data = kernel auto-attach (no ubi.mtd=), tp_data = preinit factory-MAC mount.
# Accepted only with the exact RAM-test marker, ro_mode=1 and a read-only MTD:
# UBI then refuses every write/erase/markbad (-EROFS) and so does the MTD layer.
MARK=$(tr -d '\000' < /proc/device-tree/ax23,ram-test-read-only 2>/dev/null)
MARK_OK=0; [ "$MARK" = "all flash partitions read-only (RAM test image, not for installation)" ] && MARK_OK=1
[ $STRICT = 1 ] && { [ $MARK_OK = 1 ] && pass "RAM-test marker value verified" || fail "RAM-test marker has an unexpected value"; }
nubi=0; used=
for u in /sys/class/ubi/*; do
  { [ -e "$u" ] || [ -L "$u" ]; } || continue
  b=${u##*/}
  case "$b" in version) continue;; ubi*_*) continue;; ubi*) ;; *) fail "unexpected UBI sysfs entry $b"; continue;; esac
  nubi=$((nubi+1)); m=$(cat $u/mtd_num 2>/dev/null); ro=$(cat $u/ro_mode 2>/dev/null)
  case "$m" in ''|*[!0-9]*) fail "$b: mtd_num missing or malformed"; continue;; esac
  n=$(cat /sys/class/mtd/mtd$m/name 2>/dev/null); f=$(cat /sys/class/mtd/mtd$m/flags 2>/dev/null)
  echo "$b mtd_num=$m name=${n:-?} ro_mode=${ro:-?} mtd_flags=${f:-?}"
  if [ $STRICT != 1 ] || [ $MARK_OK != 1 ]; then fail "$b attached without the verified RAM-test marker; do not run the RAM-test procedure"; continue; fi
  case "$n" in data|tp_data) ;; *) fail "$b attached to unexpected MTD ${n:-?}"; continue;; esac
  case " $used " in *" $n "*) fail "more than one UBI device on $n"; continue;; esac; used="$used $n"
  case "$f" in 0x|0x*[!0-9a-fA-F]*|'') fail "$b: MTD flags missing or malformed"; continue;; 0x*) ;; *) fail "$b: MTD flags malformed"; continue;; esac
  [ $(( f & 0x400 )) -eq 0 ] || { fail "$b: underlying $n is writable"; continue; }
  [ "$ro" = 1 ] || { fail "$b ($n): ro_mode is '${ro:-missing}', not 1"; continue; }
  pass "$b on $n is attached read-only (ro_mode=1, MTD read-only)"
done
[ $nubi -eq 0 ] && pass "no UBI device attached"
while read -r src mp fs opts rest; do
  case "$fs:$src" in ubifs:*|*:ubi*|*:/dev/ubi*) ;; *) continue;; esac
  case ",$opts," in *,ro,*) echo "UBI-backed mount (read-only): $src on $mp ($fs)";; *) fail "writable UBI-backed mount $src on $mp";; esac
done < /proc/mounts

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
v=$(dmesg | ath11k_load_verdict); n=$?; [ -n "$v" ] && echo "$v"
FAIL=$((FAIL+n))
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
