#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# AX21/AX23 final validation toolkit - on-router part. READ-ONLY.
#
#   sh ax23-validate.sh PROFILE [LABEL]     gate check + evidence snapshot
#   sh ax23-validate.sh soak INTERVAL COUNT [FLOOR_KIB]   read-only sampler
#   sh ax23-validate.sh steps PROFILE       print the operator commands only
#
# PROFILE: A wired NSS baseline | B radios loaded, APs off, Wi-Fi NSS off
#          C AP-only, Wi-Fi NSS off | D Wi-Fi NSS on (separate guarded RAM boot)
#          E OFF/ON comparison snapshot (use B/C or D gates first)
#          F AX23 family-C boot investigation | G release candidate (installed)
#
# The tool never loads/unloads modules, starts/stops services, runs uci set/
# commit, wifi, nft, sysctl -w, mtd/ubi/nand commands, writes debugfs, or
# starts traffic. Operator actions are only printed by "steps". It reuses
# ../ramtest/ax23-stage-capture.sh for the staged gates and
# ../ramtest/ax23-ramboot-check.sh for the per-radio ath11k log verdict when
# those files are next to it (or AX23_TOOLS points at their directory).
# Exit: 0 PASS, 1 FAIL (stop), 2 UNKNOWN (gate not satisfied, stop), 64 usage.
# Output can contain addresses; run ax23_report.py redact before sharing.
set -u
ROOT=${AX23_STAGE_ROOT:-}
ROOT=${ROOT%/}
HERE=$(cd "$(dirname "$0")" 2>/dev/null && pwd)
# When the validation tools are copied together directly into /tmp, the
# ramtest helpers are siblings. AX23_TOOLS can still override this explicitly.
if [ -n "${AX23_TOOLS:-}" ]; then
	TOOLS=$AX23_TOOLS
elif [ -r "$HERE/../ramtest/ax23-ramboot-check.sh" ]; then
	TOOLS=$HERE/../ramtest
else
	TOOLS=$HERE
fi
FAILS=0; UNKNOWNS=0
p() { printf '%s%s' "$ROOT" "$1"; }
rd() { cat "$(p "$1")" 2>/dev/null; }
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*"; FAILS=$((FAILS + 1)); }
unknown() { echo "UNKNOWN: $*"; UNKNOWNS=$((UNKNOWNS + 1)); }
sec() { echo; echo "### $*"; }
kv() { printf '%s=%s\n' "$1" "$2"; }
dump_file() {
	local rel=$1 label=${2:-$1} src
	src=$(p "$rel")
	if [ -r "$src" ]; then
		echo "[$label]"
		cat "$src" 2>/dev/null || echo "UNAVAILABLE: read failed: $label"
	else
		echo "UNAVAILABLE: $label"
	fi
}
dump_ethtool_stats() {
	local dev=$1 out rc
	if [ -n "$ROOT" ]; then
		dump_file "/ethtool/$dev.txt" "ethtool -S $dev"
		return
	fi
	if ! command -v ethtool >/dev/null 2>&1; then
		echo "UNAVAILABLE: ethtool command (ethtool -S $dev)"
		return
	fi
	if out=$(ethtool -S "$dev" 2>&1); then
		echo "[ethtool -S $dev]"
		printf '%s\n' "$out"
	else
		rc=$?
		echo "UNAVAILABLE: ethtool -S $dev (exit $rc)"
		[ -n "$out" ] && printf '%s\n' "$out"
	fi
}
# dump_cmd FIXTURE LABEL CMD...: a read-only command's output under [LABEL];
# under a fixture root the FIXTURE file stands in for it. A failing or
# missing command is UNAVAILABLE, never an empty or zero section.
dump_cmd() {
	local fixture=$1 label=$2 out rc
	shift 2
	if [ -n "$ROOT" ]; then
		if [ -n "$fixture" ]; then dump_file "$fixture" "$label"; else echo "UNAVAILABLE: $label"; fi
		return
	fi
	if ! command -v "$1" >/dev/null 2>&1; then
		echo "UNAVAILABLE: $1 command ($label)"
		return
	fi
	if out=$("$@" 2>&1); then
		echo "[$label]"
		printf '%s\n' "$out"
	else
		rc=$?
		echo "UNAVAILABLE: $label (exit $rc)"
	fi
}
# kernel log source: live dmesg, or a fixture file under the fixture root
klog() { if [ -n "$ROOT" ]; then cat "$(p /dmesg.txt)" 2>/dev/null; else dmesg 2>/dev/null; fi; }
cfg() {
	if [ -n "$ROOT" ]; then sed -n "s|^$1=||p" "$(p /uci.txt)" 2>/dev/null | head -1; return; fi
	command -v uci >/dev/null 2>&1 && uci -q get "$1" 2>/dev/null
}
mod_loaded() { grep -q "^$1 " "$(p /proc/modules)" 2>/dev/null; }
mem() { awk -v k="$1:" '$1 == k { print $2; exit }' "$(p /proc/meminfo)" 2>/dev/null; }
phys() { n=0; for d in "$(p /sys/class/ieee80211)"/*; do [ -e "$d" ] && n=$((n + 1)); done; echo $n; }
param() { rd "/sys/module/ath11k/parameters/$1"; }

usage() { sed -n '4,8p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 64; }

result() {
	echo
	if [ "$FAILS" -gt 0 ]; then echo "PROFILE RESULT: FAIL (stop; do not proceed to the next profile)"; exit 1; fi
	if [ "$UNKNOWNS" -gt 0 ]; then echo "PROFILE RESULT: UNKNOWN (gate not satisfied; do not proceed)"; exit 2; fi
	echo "PROFILE RESULT: PASS"; exit 0
}

# ---------------------------------------------------------------- evidence
evidence() {
	local f z t
	sec "evidence identity"
	kv capture_schema_version 2
	kv capture_started_utc "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo UNAVAILABLE)"
	kv label "${LABEL:-none}"
	kv board "$(rd /tmp/sysinfo/board_name || echo UNAVAILABLE)"
	kv model "$(rd /tmp/sysinfo/model || echo UNAVAILABLE)"
	kv source_revision "$(sed -n "s/^DISTRIB_REVISION=['\"]\{0,1\}\([^'\"]*\).*/\1/p" "$(p /etc/openwrt_release)" 2>/dev/null || true)"
	kv fit_sha256 "${AX23_TEST_IMAGE_SHA256:-OPERATOR-SUPPLIED-MISSING}"
	kv hardware_family "${AX23_HARDWARE_REVISION:-OPERATOR-SUPPLIED-MISSING}"
	kv kernel "$(rd /proc/sys/kernel/osrelease || uname -r 2>/dev/null)"
	kv switch "$(klog | sed -n 's/.*found an \(RTL[0-9A-Za-z-]*\) switch.*/\1/p' | head -1)"
	kv rootfs "$(awk '$2=="/"{t=$3} END{print t}' "$(p /proc/mounts)" 2>/dev/null)"
	kv uptime_s "$(cut -d' ' -f1 "$(p /proc/uptime)" 2>/dev/null)"
	sec "firmware versions (kernel log)"
	klog | grep -E 'firmware NSS\.FW|fw_build_id|Booting fw image' | sed 's/^\[[^]]*\] //' | sort -u || true
	sec "module parameters"
	for f in nss_offload debug_mask frame_mode; do kv "ath11k.$f" "$(param $f || echo UNAVAILABLE)"; done
	for f in n2h_empty_pool_buf_core0 n2h_low_water_core0 n2h_high_water_core0 n2h_wifi_pool_buf extra_pbuf_core0; do
		t=$(rd "/proc/sys/dev/nss/n2hcfg/$f")
		[ -n "$t" ] || t=UNAVAILABLE
		kv "n2hcfg.$f" "$t"
	done
	kv modules "$(awk '$1 ~ /^(ath11k|ath11k_ahb|ath11k_pci|qca_nss_drv|qca_dwmac_nss|qca_dsa_nss|qca_nss_vlan|ecm|qca_nss_pbuf)$/ {printf "%s ", $1}' "$(p /proc/modules)" 2>/dev/null)"
	sec "MTD and UBI"
	for f in "$(p /sys/class/mtd)"/mtd[0-9]*; do
		[ -r "$f/name" ] || continue
		kv "${f##*/}" "$(cat "$f/name") flags=$(cat "$f/flags" 2>/dev/null)"
	done
	for f in "$(p /sys/class/ubi)"/ubi[0-9]*; do
		case "${f##*/}" in *_*) continue ;; esac
		[ -e "$f" ] && kv "${f##*/}" "mtd_num=$(cat "$f/mtd_num" 2>/dev/null) ro_mode=$(cat "$f/ro_mode" 2>/dev/null || echo UNAVAILABLE)"
	done
	sec "UCI (selected keys only)"
	for f in nss.general.enabled nss.general.wifi_offload nss.general.wifi_activation nss.general.manual_activation \
		nss.general.wifi_autoload nss.general.mem_profile pbuf.opt.memory_profile firewall.@defaults[0].flow_offloading \
		firewall.@defaults[0].flow_offloading_hw network.@globals[0].packet_steering; do
		kv "$f" "$(cfg "$f" || true)"
	done
	for f in radio0 radio1; do
		for t in disabled country channel htmode band; do kv "wireless.$f.$t" "$(cfg "wireless.$f.$t" || true)"; done
	done
	sec "memory"
	awk '/^(MemTotal|MemFree|MemAvailable|Cached|Shmem|Slab|SReclaimable|SUnreclaim|KernelStack|PageTables|VmallocUsed|AnonPages|Percpu):/ {print}' "$(p /proc/meminfo)" 2>/dev/null
	echo "buddyinfo: $(cat "$(p /proc/buddyinfo)" 2>/dev/null || echo UNAVAILABLE)"
	sec "cpu, softirq, irq"
	grep -E '^cpu[0-9]* ' "$(p /proc/stat)" 2>/dev/null || echo "UNAVAILABLE: /proc/stat"
	grep -E '^ *(NET_RX|NET_TX|TASKLET|TIMER|RCU):' "$(p /proc/softirqs)" 2>/dev/null || echo "UNAVAILABLE: /proc/softirqs"
	grep -Ei 'ath11k|wcss|q6|nss|ce[0-9]|eth0|dp[0-9]|wbm|reo|tcl' "$(p /proc/interrupts)" 2>/dev/null || echo "UNAVAILABLE: relevant /proc/interrupts rows"
	sec "thermal"
	z=0
	for f in "$(p /sys/class/thermal)"/thermal_zone*; do
		[ -r "$f/temp" ] || continue; z=1
		kv "${f##*/}" "$(cat "$f/type" 2>/dev/null):$(cat "$f/temp" 2>/dev/null)"
	done
	[ $z = 1 ] || echo "UNAVAILABLE: thermal zones"
	sec "NSS / ECM status (complete output)"
	if [ -x "$(p /usr/sbin/nss-status)" ]; then
		"$(p /usr/sbin/nss-status)" 2>&1 || echo "UNAVAILABLE: nss-status exited unsuccessfully"
	elif [ -z "$ROOT" ] && command -v nss-status >/dev/null 2>&1; then
		nss-status 2>&1 || echo "UNAVAILABLE: nss-status exited unsuccessfully"
	else echo "UNAVAILABLE: nss-status"; fi
	for f in /sys/kernel/debug/qca-dwmac-nss/status /sys/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count \
		/sys/kernel/debug/ecm/ecm_nss_ipv6/accelerated_count /sys/kernel/debug/ecm/ecm_db/connection_count; do
		dump_file "$f"
	done
	# Preserve full driver output. It contains SoC/PDEV identities and counters
	# not safely enumerable by a narrow grep; never cap before the attached-radio block.
	for f in drv n2h ipv4 ipv6 wifili cpu_load_ubi; do
		dump_file "/sys/kernel/debug/qca-nss-drv/stats/$f"
	done
	sec "read-only Ethernet and switch MIB statistics"
	for f in eth0 wan lan1; do dump_ethtool_stats "$f"; done
	for f in eth0 wan lan1; do dump_cmd "/ip-link-$f.txt" "ip -s -s link show dev $f" ip -s -s link show dev "$f"; done
	sec "Wi-Fi stations (addresses: redact before sharing)"
	if [ -n "$ROOT" ]; then
		dump_file "/iw-station-dump.txt" "iw station dump"
	elif command -v iw >/dev/null 2>&1; then
		z=0
		for f in $(iw dev 2>/dev/null | awk '$1 == "Interface" { print $2 }'); do
			z=1
			dump_cmd "" "iw dev $f station dump" iw dev "$f" station dump
		done
		[ "$z" = 1 ] || echo "UNAVAILABLE: no Wi-Fi interfaces (iw dev)"
	else
		echo "UNAVAILABLE: iw command (station dump)"
	fi
	sec "flowtables and routing"
	if [ -n "$ROOT" ]; then cat "$(p /nft-flowtables.txt)" 2>/dev/null || echo "UNAVAILABLE: nft"
	elif command -v nft >/dev/null 2>&1; then echo "flowtables=$(nft list flowtables 2>/dev/null | grep -c '^[[:space:]]*flowtable ')"
	else echo "UNAVAILABLE: nft"; fi
	if [ -z "$ROOT" ]; then
		ip -4 route show 2>/dev/null | head -20; ip -6 route show 2>/dev/null | head -20
		bridge vlan show 2>/dev/null | head -30
		ip -br link 2>/dev/null | head -30
	fi
	sec "ath11k SoC datapath, TX resources and recovery"
	z=0
	for f in "$(p /sys/kernel/debug/ath11k)"/*; do
		[ -d "$f" ] || continue
		z=1
		t=$(basename "$f")
		dump_file "/sys/kernel/debug/ath11k/$t/soc_dp_stats"
		dump_file "/sys/kernel/debug/ath11k/$t/tx_resource_stats"
	done
	[ "$z" = 1 ] || echo "UNAVAILABLE: ath11k debugfs device directories"
	for f in "$(p /sys/class/remoteproc)"/remoteproc*; do
		[ -r "$f/state" ] && kv "${f##*/}" "$(cat "$f/name" 2>/dev/null) $(cat "$f/state")"
	done
	kv fw_recovery_events "$(klog | grep -Eic 'firmware crashed|crash dump|start recovery|recovery started|q6v5.*fatal|wdog bite|watchdog bite' || true)"
	kv completion_errors "$(klog | grep -Eic 'tx_compl.*err|completion.*(err|fail)|wbm.*err|dropped tx compl' || true)"
	kv alloc_failures "$(klog | grep -Eic 'page allocation failure|out of memory|oom-kill|failed to allocate' || true)"
	sec "kernel log excerpt (all matching lines)"
	klog | grep -Ei 'ath11k|qmi|remoteproc|q6|wcss|nss|ecm|dsa|rtl83|wifili|warn|error|fail|oops|bug:|panic|watchdog|oom' || echo "UNAVAILABLE: matching kernel log lines"
	kv capture_finished_utc "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo UNAVAILABLE)"
}

# ------------------------------------------------------------------- gates
need_ram_root() {
	case "$(awk '$2=="/"{t=$3} END{print t}' "$(p /proc/mounts)" 2>/dev/null)" in
		rootfs|tmpfs|ramfs) pass "root filesystem is in RAM" ;;
		'') unknown "root filesystem type unavailable" ;;
		*) fail "root is not RAM: this profile is RAM-test only" ;;
	esac
}
mtd_readonly_all() {
	local f n=0 w
	for f in "$(p /sys/class/mtd)"/mtd[0-9]*; do
		[ -r "$f/flags" ] || continue
		n=$((n + 1)); w=$(( $(cat "$f/flags") & 0x400 ))
		[ "$w" -eq 0 ] || fail "$(cat "$f/name" 2>/dev/null) is writable"
	done
	[ "$n" -eq 16 ] && pass "16 MTD partitions present, none writable" || { [ "$n" -eq 0 ] && unknown "no MTD sysfs" || fail "expected 16 MTD partitions, found $n"; }
}
radio_verdict() {
	local v n
	if [ -r "$TOOLS/ax23-ramboot-check.sh" ]; then
		klog > "${TMPDIR:-/tmp}/ax23-validate-klog.$$" 2>/dev/null
		v=$(sh "$TOOLS/ax23-ramboot-check.sh" logcheck "${TMPDIR:-/tmp}/ax23-validate-klog.$$"); n=$?
		rm -f "${TMPDIR:-/tmp}/ax23-validate-klog.$$"
		printf '%s\n' "$v" | grep -E '^(PASS|FAIL|UNKNOWN|NOTE):'
		case $n in 0) pass "per-radio ath11k load verdict" ;; 2) unknown "no ath11k debug lines (set debug_mask=0x60 before ath11k_ahb)" ;; *) fail "per-radio ath11k load verdict" ;; esac
	else
		unknown "ax23-ramboot-check.sh not found in $TOOLS"
	fi
}
radio_verdict_profile_d() {
	local v n log
	[ "$(param debug_mask)" = 0 ] || { radio_verdict; return; }
	if [ ! -r "$TOOLS/ax23-ramboot-check.sh" ]; then
		unknown "ax23-ramboot-check.sh not found in $TOOLS"
		return
	fi
	log="${TMPDIR:-/tmp}/ax23-validate-klog.$$"
	klog > "$log" 2>/dev/null
	v=$(sh "$TOOLS/ax23-ramboot-check.sh" logcheck "$log"); n=$?
	rm -f "$log"
	printf '%s\n' "$v" | grep -E '^(PASS|FAIL|UNKNOWN|NOTE):'
	case $n in
		0) pass "per-radio ath11k load verdict from available kernel-log evidence" ;;
		1) fail "per-radio ath11k load failure reported in kernel log" ;;
		2) echo "NOT APPLICABLE: per-radio debug-log verdict (intentional debug_mask=0; no ath11k device log lines); this is neither a radio failure nor proof of initialization"
		   echo "NOTE: Profile D still requires two registered PHYs and ath11k_ahb below; missing debug logs are not treated as success" ;;
		*) unknown "per-radio ath11k logcheck returned unexpected status $n" ;;
	esac
}
two_radios() {
	[ "$(phys)" -eq 2 ] && pass "two wiphys registered" || fail "expected 2 wiphys, found $(phys)"
	mod_loaded ath11k_ahb && pass "ath11k_ahb loaded" || fail "ath11k_ahb not loaded"
}
wifi_nss_off() {
	[ "$(param nss_offload)" = 0 ] && pass "ath11k nss_offload=0" || fail "ath11k nss_offload is '$(param nss_offload)', expected 0"
	[ "$(cfg nss.general.wifi_offload)" = 0 ] && pass "nss.general.wifi_offload=0" || fail "nss.general.wifi_offload must be 0"
}
debug_mask_ok() {
	local m; m=$(param debug_mask)
	case "$m" in
		96) pass "debug_mask readback 96 (0x60)" ;;
		'') unknown "debug_mask unavailable" ;;
		*) [ $(( m & 1 )) -ne 0 ] && fail "debug_mask=$m has bit 0x01 (ATH11K_DBG_AHB): root-PD NULL oops risk on ramtest-2" || unknown "debug_mask=$m, profile expects 96" ;;
	esac
}
m2_floor() {
	local a; a=$(mem MemAvailable)
	[ -n "$a" ] || { unknown "MemAvailable unavailable"; return; }
	[ "$a" -ge 16384 ] && pass "MemAvailable $a kB >= 16 MiB diagnostic floor (not a stability guarantee)" || fail "MemAvailable $a kB below 16 MiB diagnostic floor"
}
no_alloc_fail() {
	klog | grep -Eqi 'page allocation failure|out of memory|oom-kill' && fail "allocation failure / OOM in kernel log" || pass "no allocation failure or OOM in kernel log"
	klog | grep -Eqi 'Oops|BUG:|Kernel panic|Call trace' && fail "oops/BUG/call trace in kernel log" || pass "no oops/BUG/call trace"
}
aps_state() { # $1 = expected: off | on
	local any=0 f
	for f in "$(p /sys/class/net)"/*/phy80211; do [ -e "$f" ] && any=1; done
	if [ "$1" = off ]; then [ $any = 0 ] && pass "no wireless netdev (APs disabled)" || fail "a wireless netdev exists; APs must be disabled for this profile"
	else [ $any = 1 ] && pass "wireless netdev present (AP started by operator)" || fail "no wireless netdev; start the AP first (operator action)"; fi
}
stage() { # reuse the staged collector: stage <X>
	if [ -r "$TOOLS/ax23-stage-capture.sh" ]; then
		local out rc
		echo "--- ax23-stage-capture.sh $1 ---"
		out=$(sh "$TOOLS/ax23-stage-capture.sh" "$1" 2>&1); rc=$?
		printf '%s\n' "$out" | grep -E '^(PASS|FAIL|UNKNOWN|NOT APPLICABLE|STAGE RESULT):' | sed 's/^/  /'
		case $rc in 0) pass "stage $1 gate" ;; 2) unknown "stage $1 gate" ;; *) fail "stage $1 gate" ;; esac
	else unknown "ax23-stage-capture.sh not found in $TOOLS"; fi
}

profile() {
	case "$1" in
	A) need_ram_root; mtd_readonly_all; stage B; stage C; stage D; no_alloc_fail ;;
	B) need_ram_root; mtd_readonly_all; debug_mask_ok; two_radios; wifi_nss_off; aps_state off; radio_verdict; m2_floor; no_alloc_fail ;;
	C) need_ram_root; mtd_readonly_all; debug_mask_ok; two_radios; wifi_nss_off; aps_state on; radio_verdict; m2_floor; no_alloc_fail ;;
	D) need_ram_root; mtd_readonly_all; two_radios; radio_verdict_profile_d; m2_floor; no_alloc_fail
	   [ "$(param nss_offload)" = 1 ] && pass "ath11k nss_offload=1" || fail "ath11k nss_offload must be 1 in profile D"
	   [ "$(cfg nss.general.wifi_activation)" = experimental ] && pass "experimental activation marker" || fail "wifi_activation=experimental missing"
	   [ "$(rd /proc/sys/dev/nss/n2hcfg/extra_pbuf_core0)" = 802816 ] && pass "extra_pbuf_core0=802816 (ALIGN(800000,4096))" || fail "extra_pbuf_core0 is not the verified 4 KiB-aligned 256 MiB value (expected 802816)"
	   [ -e "$(p /run/nss-ecm-flow-owner)" ] && pass "ECM flow-ownership guard armed" || fail "ECM flow-ownership guard not armed"
	   echo "NOTE: OFFLOAD ACTIVE or nss_offload=1 is not datapath proof; use E with before/after counters under identified Wi-Fi WAN flows" ;;
	E) two_radios; no_alloc_fail
	   echo "NOTE: E is a snapshot for one side of a matched OFF/ON pair; ax23_report.py offload compares two snapshots" ;;
	F) mtd_readonly_all; no_alloc_fail
	   kv switch_variant "$(klog | sed -n 's/.*found an \(RTL[0-9A-Za-z-]*\) switch.*/\1/p' | head -1)"
	   klog | grep -Ei 'qcom_scm|qseecom|qsee|scm_call|-95|remoteproc|q6v5|wcss|rtl8365mb|DSA:|watchdog|reset|reboot|panic|procd: - ' || echo "UNAVAILABLE: family-C boot markers"
	   echo "NOTE: family-C needs the full UART capture from U-Boot onward; this snapshot cannot see a reset that already happened" ;;
	G) case "$(awk '$2=="/"{t=$3} END{print t}' "$(p /proc/mounts)" 2>/dev/null)" in rootfs|tmpfs|ramfs) fail "profile G is for an installed image; this is a RAM boot" ;; *) pass "installed root filesystem" ;; esac
	   two_radios; radio_verdict; no_alloc_fail; m2_floor ;;
	*) usage ;;
	esac
}

steps() {
	case "$1" in
	A) cat <<'EOF'
# Operator (UART console, RAM boot only, never 'uci commit'):
uci -q set nss.general.manual_activation='0'
/etc/init.d/nss start
/etc/init.d/network restart
sleep 20
EOF
	;;
	B) cat <<'EOF'
modprobe ath11k
echo 0x60 > /sys/module/ath11k/parameters/debug_mask
cat /sys/module/ath11k/parameters/debug_mask     # must print 96
cat /sys/module/ath11k/parameters/nss_offload    # must print 0
modprobe ath11k_ahb
sleep 60
EOF
	;;
	C) cat <<'EOF'
# Use the tester's legal country; one band at a time first. Example for radio0 (2.4 GHz):
uci set wireless.radio0.country='<CC>'; uci set wireless.radio0.channel='<legal channel>'
uci set wireless.radio0.disabled='0'; uci set wireless.default_radio0.disabled='0'
uci set wireless.default_radio0.encryption='sae-mixed'; uci set wireless.default_radio0.key='<test key>'
wifi up radio0
# 5 GHz alone: same with radio1 after 'wifi down radio0'; then both together.
EOF
	;;
	D) echo "# Separate guarded RAM boot (ramtest-3, Sply). See AX23-WIFI-NSS-AB-RUNBOOK.md; this tool never arms it." ;;
	*) echo "# No operator command for profile $1; it is observation only." ;;
	esac
}

soak() { # soak INTERVAL COUNT [FLOOR_KIB]: read-only sampling with stop conditions
	local iv=$1 cnt=$2 floor=${3:-16384} i=0 low=0 a rec0 rec t
	case "$iv:$cnt:$floor" in *[!0-9:]*|:*|*::*) usage ;; esac
	rec0=$(klog | grep -Eic 'firmware crashed|start recovery|recovery started|wdog bite' || true)
	echo "utc,uptime_s,MemAvailable,MemFree,Shmem,Slab,SReclaimable,SUnreclaim,VmallocUsed,order10_free,temp_max_mC"
	while [ "$i" -lt "$cnt" ]; do
		a=$(mem MemAvailable)
		t=$(cat "$(p /sys/class/thermal)"/thermal_zone*/temp 2>/dev/null | sort -n | tail -1)
		echo "$(date -u '+%H:%M:%S' 2>/dev/null),$(cut -d' ' -f1 "$(p /proc/uptime)" 2>/dev/null),$a,$(mem MemFree),$(mem Shmem),$(mem Slab),$(mem SReclaimable),$(mem SUnreclaim),$(mem VmallocUsed),$(awk '{print $NF; exit}' "$(p /proc/buddyinfo)" 2>/dev/null),${t:-NA}"
		[ -n "$a" ] && [ "$a" -lt "$floor" ] && low=$((low + 1)) || low=0
		[ "$low" -ge 3 ] && { echo "STOP: MemAvailable below $floor kB for 3 consecutive samples"; exit 1; }
		klog | grep -Eqi 'out of memory|oom-kill|page allocation failure' && { echo "STOP: OOM or allocation failure in kernel log"; exit 1; }
		rec=$(klog | grep -Eic 'firmware crashed|start recovery|recovery started|wdog bite' || true)
		[ "$((rec - rec0))" -ge 2 ] && { echo "STOP: repeated firmware recovery ($((rec - rec0)) new events)"; exit 1; }
		[ -n "$t" ] && [ "$t" -ge "${AX23_TEMP_STOP_MC:-95000}" ] && { echo "STOP: temperature $t mC >= ${AX23_TEMP_STOP_MC:-95000}"; exit 1; }
		i=$((i + 1)); [ "$i" -lt "$cnt" ] && sleep "$iv"
	done
	echo "SOAK: $cnt samples completed without a stop condition"
}

[ "$#" -ge 1 ] || usage
case "$1" in
	soak) [ "$#" -ge 3 ] || usage; soak "$2" "$3" "${4:-16384}"; exit 0 ;;
	steps) [ "$#" -eq 2 ] || usage; steps "$(printf '%s' "$2" | tr a-z A-Z)"; exit 0 ;;
esac
P=$(printf '%s' "$1" | tr a-z A-Z); LABEL=${2:-}
case "$P" in A|B|C|D|E|F|G) ;; *) usage ;; esac
case "$LABEL" in *[!A-Za-z0-9._-]*) usage ;; esac
echo "AX23 validation profile=$P label=${LABEL:-none} (read-only)"
profile "$P"
evidence
result
