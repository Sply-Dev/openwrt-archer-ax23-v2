#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Passive, stage-aware AX23/AX21 evidence collector for RAM-test and NAND boots.
# It never starts/stops services, loads modules, changes UCI, writes flash,
# changes radio state, or stores evidence on the router. Capture stdout on the
# operator PC. AX23_STAGE_ROOT exists only for isolated host fixtures.

set -u
ROOT=${AX23_STAGE_ROOT:-}
ROOT=${ROOT%/}
FAILS=0
UNKNOWNS=0
NOTES=0

p() { printf '%s%s' "$ROOT" "$1"; }
CHECKS=''
M1=''
M2=''
jstr() { printf '%s' "$1" | tr '\t\n' '  ' | tr -cd ' -~' | sed 's/[\\"]/\\&/g'; }
record() { CHECKS="$CHECKS${CHECKS:+,}{\"status\":\"$1\",\"message\":\"$(jstr "$2")\"}"; }
pass() { echo "PASS: $*"; record PASS "$*"; }
fail() { echo "FAIL: $*"; FAILS=$((FAILS + 1)); record FAIL "$*"; }
unknown() { echo "UNKNOWN: $*"; UNKNOWNS=$((UNKNOWNS + 1)); record UNKNOWN "$*"; }
note() { echo "NOT APPLICABLE: $*"; NOTES=$((NOTES + 1)); record NOT_APPLICABLE "$*"; }
need() { [ -r "$(p "$1")" ]; }
readval() { cat "$(p "$1")" 2>/dev/null; }

# One JSON object on the line before STAGE RESULT. m1/m2 are set only by the stage that
# measured them on this boot; operator-supplied values are never repeated there.
json_result() {
	printf 'JSON: {"schema":1,"stage":"%s","phase":"%s","utc":"%s","evidence_class":"%s","board":"%s","revision":"%s","hardware":"%s","image_sha256":"%s","result":"%s","fails":%d,"unknowns":%d,"measured_m1_kib":%s,"measured_m2_kib":%s,"checks":[%s]}\n' \
		"$STAGE" "$PHASE" "$(jstr "$TS")" "$CLASS" "$(jstr "$BOARD")" "$(jstr "$RELEASE")" "$(jstr "${AX23_HARDWARE_REVISION:-}")" \
		"$(jstr "$IMAGE_SHA")" "$1" "$FAILS" "$UNKNOWNS" "${M1:-null}" "${M2:-null}" "$CHECKS"
}

status_result() {
	if [ "$FAILS" -gt 0 ]; then json_result FAIL
	elif [ "$UNKNOWNS" -gt 0 ]; then json_result UNKNOWN
	else json_result PASS; fi
	if [ "$FAILS" -gt 0 ]; then
		echo "STAGE RESULT: FAIL (stop; do not proceed)"
		exit 1
	fi
	if [ "$UNKNOWNS" -gt 0 ]; then
		echo "STAGE RESULT: UNKNOWN (gate not satisfied; do not proceed)"
		exit 2
	fi
	echo "STAGE RESULT: PASS"
	exit 0
}

usage() {
	cat <<'EOF'
Usage: ax23-stage-capture.sh A|B|C|D|E|F|G|H|I|J [before|after]

Set AX23_TEST_IMAGE_SHA256 and AX23_HARDWARE_REVISION on the operator PC.
Stages E-H also require the directly captured M1 values copied into
AX23_M1_KIB, AX23_M1_IMAGE_SHA256, AX23_M1_HARDWARE_REVISION, and
AX23_M1_CAPTURED_UTC, and the evidence class Stage D printed (RAM or NAND) in
AX23_M1_EVIDENCE_CLASS. Stage I additionally requires the corresponding M2
values. No stage is automatically advanced or activated.
EOF
}

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then usage >&2; exit 64; fi
STAGE=$(printf '%s' "$1" | tr '[:lower:]' '[:upper:]')
PHASE=${2:-snapshot}
case "$STAGE" in A|B|C|D|E|F|G|H|I|J) ;; *) usage >&2; exit 64 ;; esac
case "$PHASE" in snapshot|before|after) ;; *) usage >&2; exit 64 ;; esac

case "$PHASE" in
	snapshot) ;;
	before|after) ;;
esac
TS=$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo unknown)
BOARD=$(readval /tmp/sysinfo/board_name | tr -cd 'A-Za-z0-9,._-')
RELEASE=$(sed -n 's/^DISTRIB_REVISION="\([^"]*\)"/\1/p' "$(p /etc/openwrt_release)" 2>/dev/null | tr -cd 'A-Za-z0-9._+-')
echo "AX23 staged diagnostic: stage=$STAGE phase=$PHASE utc=$TS"
echo "identity: board=${BOARD:-UNKNOWN} revision=${RELEASE:-UNKNOWN} hardware=${AX23_HARDWARE_REVISION:-UNKNOWN}"

IMAGE_SHA=$(printf '%s' "${AX23_TEST_IMAGE_SHA256:-}" | tr '[:upper:]' '[:lower:]')
case "$IMAGE_SHA" in
	''|*[!0-9a-f]*) unknown "supply AX23_TEST_IMAGE_SHA256 from the tested artifact manifest" ;;
	*) [ "${#IMAGE_SHA}" -eq 64 ] && pass "image SHA-256 recorded: $IMAGE_SHA" || unknown "image SHA-256 must contain 64 hex digits" ;;
esac
[ -n "${AX23_HARDWARE_REVISION:-}" ] && pass "hardware revision recorded" || unknown "record the physical hardware revision/family without serial or MAC data"

# Where this boot runs from decides what it can prove. A NAND boot never counts as
# Stage 4a RAM evidence, and the two never mix within one stage sequence.
evidence_class() {
	local t marker=0
	[ -e "$(p /proc/device-tree/ax23,ram-test-read-only)" ] && marker=1
	t=$(awk '$2=="/" {t=$3} END {print t}' "$(p /proc/mounts)" 2>/dev/null)
	case "$marker:$t" in
	1:rootfs|1:tmpfs|1:ramfs) echo RAM ;;
	0:overlay) grep -q '^[^ ]* /rom squashfs ' "$(p /proc/mounts)" 2>/dev/null && echo NAND || echo UNKNOWN ;;
	*) echo UNKNOWN ;;
	esac
}
CLASS=$(evidence_class)
echo "evidence_class: $CLASS"
[ "$CLASS" != UNKNOWN ] || unknown "neither a RAM-test boot (DT marker + RAM root) nor a NAND boot (overlay on squashfs, no marker)"

module_loaded() {
	grep -q "^$1 " "$(p /proc/modules)" 2>/dev/null
}
cfg_get() {
	if [ -x "$(p /sbin/uci)" ]; then
		"$(p /sbin/uci)" -q get "$1" 2>/dev/null
	elif command -v uci >/dev/null 2>&1; then
		uci -q get "$1" 2>/dev/null
	else
		return 127
	fi
}
run_nss_status() {
	if [ -x "$(p /usr/sbin/nss-status)" ]; then
		"$(p /usr/sbin/nss-status)" 2>&1
	elif command -v nss-status >/dev/null 2>&1; then
		nss-status 2>&1
	else
		return 127
	fi
}
safe_nss_summary() {
	# Print only aggregate fields; never dump raw debugfs, addresses, SSIDs or
	# user-defined network names into an attached support log.
	printf '%s\n' "$1" | grep -E '^(NSS offload status:|  firmware:|  ECM:|  modules:|  verdict:|  Wi-Fi:|               no wifili|    \([^)]*not offloaded)' \
		| sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g; s/[0-9]{1,3}(\.[0-9]{1,3}){3}/x.x.x.x/g'
}
wireless_module_absent() {
	if module_loaded ath11k || module_loaded ath11k_ahb || module_loaded ath11k_pci; then
		return 1
	fi
	return 0
}
full_wired_gate() {
	local out pbuf manual
	if [ "$CLASS" = NAND ]; then
		# A normal NAND boot starts wired NSS itself; only an active manual gate is wrong.
		manual=$(cfg_get nss.general.manual_activation) || manual=''
		[ "$manual" != 1 ] && pass "manual gate not active on this NAND boot" || fail "manual_activation=1: wired NSS did not start on this boot"
	else
		manual=$(cfg_get nss.general.manual_activation) || { unknown "cannot read Stage 4a manual-activation state"; manual=''; }
		[ "$manual" = 0 ] && pass "manual gate explicitly cleared in volatile UCI for this test boot" || fail "manual gate must be explicitly 0 for wired NSS start (got ${manual:-unset})"
	fi
	if ! out=$(run_nss_status); then
		fail "nss-status unavailable; full NSS/ECM plane cannot be verified"
		return
	fi
	safe_nss_summary "$out"
	printf '%s\n' "$out" | grep -q '^NSS offload status: active$' || fail "NSS firmware plane is not active"
	printf '%s\n' "$out" | grep -Eq '^  firmware:.*12\.2' || fail "firmware identity is not verified as NSS 12.2"
	printf '%s\n' "$out" | grep -Eq '^  firmware:.*heartbeat [1-9][0-9]* pkts/s' || fail "NSS heartbeat is absent or zero"
	printf '%s\n' "$out" | grep -Eq '^  ECM: +loaded=1,' || fail "ECM is not loaded"
	printf '%s\n' "$out" | grep -Eq '^  verdict: +OFFLOAD ACTIVE$' || fail "nss-status does not report OFFLOAD ACTIVE"
	printf '%s\n' "$out" | grep -q '^  DSA nodes:' || fail "VLAN/DSA NSS nodes are not visible; verify NSS start followed by network restart"
	pbuf_gate
}
# Which pools are right depends on the init the running image ships. The
# single-owner init (006a42f) sizes them on the wired plane too; without an init,
# or with the older one, they stay at the firmware default until Wi-Fi NSS.
pbuf_gate() {
	local d=/proc/sys/dev/nss/n2hcfg init extra high wifi
	init=$(p /etc/init.d/qca-nss-pbuf)
	extra=$(readval $d/extra_pbuf_core0)
	case "$extra" in ''|*[!0-9]*) unknown "extra_pbuf_core0 unavailable; packet-buffer pool state is unknown"; return;; esac
	if grep -q 'AX23-pbuf: writes-complete wifi=unchanged' "$init" 2>/dev/null; then
		high=$(readval $d/n2h_high_water_core0); wifi=$(readval $d/n2h_wifi_pool_buf)
		if [ "$extra:$high:$wifi" = 802816:16336:0 ]; then
			pass "single-owner pbuf init: extra=802816 high_water=16336 wifi_pool=0"
		else
			fail "single-owner pbuf init present but the pools read extra=$extra high_water=${high:-unreadable} wifi_pool=${wifi:-unreadable} (want 802816/16336/0)"
		fi
	elif [ "$extra" = 0 ]; then
		pass "extra_pbuf_core0=0: this image has no single-owner pbuf init, pools at the firmware default"
	else
		fail "extra_pbuf_core0=$extra without a single-owner pbuf init: the Wi-Fi pbuf extension was applied"
	fi
}
flow_ownership_gate() {
	local sw hw out nftbin
	sw=$(cfg_get firewall.@defaults[0].flow_offloading) || { unknown "cannot read software flow-offload UCI setting"; sw=''; }
	hw=$(cfg_get firewall.@defaults[0].flow_offloading_hw) || { unknown "cannot read hardware flow-offload UCI setting"; hw=''; }
	[ "$sw" = 0 ] && pass "software flow offload explicitly disabled" || fail "software flow offload must be explicitly 0 (got ${sw:-unset})"
	[ "$hw" = 0 ] && pass "hardware flow offload explicitly disabled" || fail "hardware flow offload must be explicitly 0 (got ${hw:-unset})"
	if [ -x "$(p /usr/sbin/nft)" ]; then nftbin=$(p /usr/sbin/nft)
	elif command -v nft >/dev/null 2>&1; then nftbin=$(command -v nft)
	else unknown "nft utility unavailable; active flowtable state is unknown"; return
	fi
	out=$($nftbin list flowtables 2>&1) || { unknown "nft flowtable query failed"; return; }
	if printf '%s\n' "$out" | grep -Eq '^[[:space:]]*flowtable[[:space:]]'; then
		fail "an nft flowtable exists; ECM/flowtable ownership is not exclusive"
	else
		pass "no nft flowtable currently exists (direct administrative nft changes remain outside this snapshot)"
	fi
}
read_mem_kib() {
	awk '/^MemAvailable:/ {print $2; exit}' "$(p /proc/meminfo)" 2>/dev/null
}
metadata_match_m1() {
	local m1sha m1hw total
	case "${AX23_M1_KIB:-}" in ''|*[!0-9]*) unknown "provide directly measured AX23_M1_KIB from Stage D"; return 1;; esac
	[ "$AX23_M1_KIB" -ge 37888 ] || { fail "recorded M1 is below the unchanged 37 MiB gate"; return 1; }
	total=$(awk '/^MemTotal:/ {print $2; exit}' "$(p /proc/meminfo)" 2>/dev/null)
	[ "$AX23_M1_KIB" -lt "${total:-0}" ] || { fail "recorded M1 is not below MemTotal (${total:-unreadable}); it cannot have been measured here"; return 1; }
	[ "$CLASS" != UNKNOWN ] && [ "${AX23_M1_EVIDENCE_CLASS:-}" = "$CLASS" ] || { fail "M1 evidence class '${AX23_M1_EVIDENCE_CLASS:-unset}' does not match this $CLASS boot"; return 1; }
	m1sha=$(printf '%s' "${AX23_M1_IMAGE_SHA256:-}" | tr '[:upper:]' '[:lower:]')
	[ "$m1sha" = "$IMAGE_SHA" ] || { fail "M1 image SHA does not match this running image"; return 1; }
	m1hw=${AX23_M1_HARDWARE_REVISION:-}
	[ -n "$m1hw" ] && [ "$m1hw" = "${AX23_HARDWARE_REVISION:-}" ] || { fail "M1 hardware revision does not match this device"; return 1; }
	[ -n "${AX23_M1_CAPTURED_UTC:-}" ] || { unknown "record M1 capture UTC timestamp"; return 1; }
	pass "operator-supplied M1 record matches image, hardware and evidence class (not re-measured here); M1=${AX23_M1_KIB} kB at ${AX23_M1_CAPTURED_UTC}"
}
ath11k_param() {
	readval "/sys/module/ath11k/parameters/$1" | tr -d '\r\n'
}
phy_count() {
	local n=0 f
	for f in "$(p /sys/class/ieee80211)"/phy*; do [ -d "$f" ] && n=$((n + 1)); done
	echo "$n"
}

# --- Stage A flash/UBI evidence -------------------------------------------
# Value written by tools/ramtest/make_ramtest_fit.sh into the RAM-test DT root.
AX23_RAMTEST_MARKER='all flash partitions read-only (RAM test image, not for installation)'
# The 16 fixed partitions of ipq5018-archer-ax23-v2.dts, each expected once.
AX23_MTD_EXPECTED='0:SBL1 0:MIBIB 0:BOOTCONFIG 0:BOOTCONFIG1 0:QSEE 0:DEVCFG 0:CDT 0:APPSBLENV 0:APPSBL 0:ART 0:TRAINING rootfs rootfs_1 tp_data radio data'
# The only UBI attachments this RAM-only image makes by itself (pinned 6.18.55):
#   data    - kernel ubi_auto_attach() (OpenWrt patch 490), only when the
#             command line carries no ubi.mtd=; seen as ubi0/mtd15 in the
#             AX21 v5 RAM-test UART log.
#   tp_data - /lib/preinit/09_mount_tp_data (factory MAC), ubiattach + ubifs -o ro
#             at /tmp/tp_data; seen as ubi1/mtd13.
# Each is accepted only with ro_mode=1 on a verified read-only MTD. io_init()
# forces ro_mode when the MTD lacks MTD_WRITEABLE; ubi_io_write/sync_erase/
# mark_bad then return -EROFS, ubi_thread idles, autoresize is skipped and
# fastmap is not built (CONFIG_MTD_UBI_FASTMAP unset). The MTD layer refuses
# erase/write/markbad independently. A read-only mount alone proves nothing.
AX23_UBI_EXPECTED='data tp_data'
MTD_MAP=''
MTD_RW=''
UBI_MAP=''

is_dec() { case "$1" in ''|*[!0-9]*) return 1;; esac; return 0; }
is_mtd_flags() {
	# Kernel format is exactly 0x%lx; anything else is malformed evidence.
	case "$1" in 0x|0x*[!0-9a-fA-F]*) return 1;; 0x*) [ "${#1}" -le 10 ];; *) return 1;; esac
}
in_words() { local w; for w in $2; do [ "$w" = "$1" ] && return 0; done; return 1; }
mtd_name_of() { local w; for w in $MTD_MAP; do [ "${w%%=*}" = "$1" ] && { echo "${w#*=}"; return 0; }; done; return 1; }
mtd_name_count() { local w n=0; for w in $MTD_MAP; do [ "${w#*=}" = "$1" ] && n=$((n + 1)); done; echo "$n"; }
ubi_name_of() { local w; for w in $UBI_MAP; do [ "${w%%=*}" = "$1" ] && { echo "${w#*=}"; return 0; }; done; return 1; }
sys_entry() { [ -e "$1" ] || [ -L "$1" ]; }

marker_gate() {
	local f v
	f=$(p /proc/device-tree/ax23,ram-test-read-only)
	if ! [ -r "$f" ]; then fail "RAM-test read-only DT marker missing"; return 1; fi
	v=$(tr -d '\000' < "$f" 2>/dev/null)
	[ "$v" = "$AX23_RAMTEST_MARKER" ] || { fail "RAM-test DT marker has an unexpected value"; return 1; }
	pass "RAM-test DT marker present with the make_ramtest_fit.sh value"
}

root_gate() {
	local t
	[ -r "$(p /proc/mounts)" ] || { fail "/proc/mounts unreadable; RAM root not established"; return 1; }
	t=$(awk '$2=="/" {t=$3} END {print t}' "$(p /proc/mounts)" 2>/dev/null)
	case "$t" in rootfs|tmpfs|ramfs) pass "root filesystem is RAM ($t)";; *) fail "root filesystem is not a recognized RAM root (${t:-none})"; return 1;; esac
}

mtd_gate() {
	local d b n name flags count=0 writable=0 bad=0 want k missing='' extra='' w
	MTD_MAP=''; MTD_RW=''
	[ -d "$(p /sys/class/mtd)" ] || { fail "MTD sysfs class missing; flash protection not established"; return 1; }
	for d in "$(p /sys/class/mtd)"/*; do
		sys_entry "$d" || continue
		b=${d##*/}; n=${b#mtd}
		case "$b" in mtd*ro) is_dec "${n%ro}" && continue;; esac
		case "$b" in mtd*) is_dec "$n" || { fail "unexpected MTD sysfs entry $b"; bad=1; continue; };; *) fail "unexpected MTD sysfs entry $b"; bad=1; continue;; esac
		name=$(cat "$d/name" 2>/dev/null); flags=$(cat "$d/flags" 2>/dev/null)
		case "$name" in ''|*[!A-Za-z0-9:_.-]*) fail "MTD name missing or malformed for $b"; bad=1; continue;; esac
		is_mtd_flags "$flags" || { fail "MTD flags missing or malformed for $b ($name): '${flags}'"; bad=1; continue; }
		count=$((count + 1))
		MTD_MAP="$MTD_MAP $n=$name"
		if [ $((flags & 0x400)) -ne 0 ]; then writable=$((writable + 1)); MTD_RW="$MTD_RW $n"; echo "  writable: $b $name flags=$flags"; fi
	done
	[ "$count" -eq 16 ] && pass "exactly 16 MTD partitions enumerated" || { fail "expected 16 MTD partitions, found $count"; bad=1; }
	[ "$writable" -eq 0 ] && pass "all enumerated MTD partitions are kernel-marked read-only" || { fail "$writable MTD partitions remain kernel-marked writable"; bad=1; }
	for want in $AX23_MTD_EXPECTED; do k=$(mtd_name_count "$want"); [ "$k" -eq 1 ] || missing="$missing $want(x$k)"; done
	for w in $MTD_MAP; do in_words "${w#*=}" "$AX23_MTD_EXPECTED" || extra="$extra ${w#*=}"; done
	if [ -z "$missing$extra" ]; then pass "MTD names are exactly the 16 AX23 v2 partitions, once each"
	else fail "MTD partition set mismatch (missing/duplicated:${missing:- none}; unexpected:${extra:- none})"; bad=1; fi
	[ "$bad" -eq 0 ]
}

cmdline_gate() {
	local c
	[ -r "$(p /proc/cmdline)" ] || { fail "/proc/cmdline unreadable; UBI attach path not established"; return 1; }
	c=$(cat "$(p /proc/cmdline)" 2>/dev/null)
	case " $c " in
		*" ubi.mtd="*|*" ubi.block="*) fail "kernel command line requests ubi.mtd=/ubi.block=; that is not the audited auto-attach path"; return 1;;
	esac
	pass "kernel command line has no ubi.mtd=/ubi.block= (only the audited data auto-attach can occur)"
}

# $1 = 1 when marker, RAM root, MTD set and command line were all verified.
ubi_gate() {
	local pre=$1 d b dev vol m ro name devs='' vols='' used='' cnt=0 v bad=0
	UBI_MAP=''
	[ -d "$(p /sys/class/ubi)" ] || { fail "UBI sysfs class missing (CONFIG_MTD_UBI=y); attachment state not established"; return 1; }
	for d in "$(p /sys/class/ubi)"/*; do
		sys_entry "$d" || continue
		b=${d##*/}
		case "$b" in
			version) continue;;
			ubi*_*) dev=${b#ubi}; vol=${dev#*_}; dev=${dev%%_*}
				if is_dec "$dev" && is_dec "$vol"; then vols="$vols $dev"; else fail "unexpected UBI sysfs entry $b"; bad=1; fi
				continue;;
			ubi*) dev=${b#ubi}; is_dec "$dev" || { fail "unexpected UBI sysfs entry $b"; bad=1; continue; };;
			*) fail "unexpected UBI sysfs entry $b"; bad=1; continue;;
		esac
		cnt=$((cnt + 1)); devs="$devs $dev"
		m=$(cat "$d/mtd_num" 2>/dev/null); ro=$(cat "$d/ro_mode" 2>/dev/null)
		is_dec "$m" || { fail "ubi$dev: mtd_num missing or malformed ('$m'); UBI-to-MTD mapping not established"; bad=1; continue; }
		name=$(mtd_name_of "$m") || { fail "ubi$dev: mtd_num=$m is not a verified MTD partition"; bad=1; continue; }
		in_words "$name" "$AX23_UBI_EXPECTED" || { fail "ubi$dev is attached to unexpected MTD $m ($name); only data (kernel auto-attach) and tp_data (preinit) may be attached"; bad=1; continue; }
		in_words "$name" "$used" && { fail "more than one UBI device attached to $name"; bad=1; continue; }
		used="$used $name"
		in_words "$m" "$MTD_RW" && { fail "ubi$dev: underlying mtd$m ($name) is writable"; bad=1; continue; }
		[ "$ro" = 1 ] || { fail "ubi$dev ($name): ro_mode is '${ro:-missing}', not 1; UBI write paths are not proven disabled"; bad=1; continue; }
		[ "$pre" = 1 ] || { fail "ubi$dev ($name) cannot be accepted: marker, RAM root, MTD set or command line not verified"; bad=1; continue; }
		UBI_MAP="$UBI_MAP $dev=$name"
		pass "ubi$dev -> mtd$m ($name): ro_mode=1 on a read-only MTD; expected read-only attachment"
	done
	for v in $vols; do in_words "$v" "$devs" || { fail "UBI volume entry ubi${v}_* has no matching UBI device"; bad=1; }; done
	[ "$cnt" -eq 0 ] && pass "no UBI device attached"
	[ "$bad" -eq 0 ]
}

ubi_mount_gate() {
	local src mp fs opts rest n name d bad=0
	[ -r "$(p /proc/mounts)" ] || { fail "/proc/mounts unreadable; UBI-backed mounts not established"; return 1; }
	while read -r src mp fs opts rest; do
		case "$fs" in ubifs) ;; *) case "$src" in ubi*|/dev/ubi*) ;; *) continue;; esac;; esac
		case ",$opts," in *,rw,*) fail "writable UBI-backed mount $src on $mp ($fs)"; bad=1; continue;; *,ro,*) ;; *) fail "UBI-backed mount $src on $mp has no explicit ro option"; bad=1; continue;; esac
		[ "$fs" = ubifs ] || { fail "unexpected UBI-backed $fs mount $src on $mp"; bad=1; continue; }
		n=''
		case "$src" in
			ubi[0-9]*:*) n=${src#ubi}; n=${n%%:*};;
			ubi[0-9]*_[0-9]*|/dev/ubi[0-9]*_[0-9]*) n=${src#/dev/}; n=${n#ubi}; n=${n%%_*};;
		esac
		is_dec "$n" || { fail "UBI mount source $src does not identify one UBI device"; bad=1; continue; }
		name=$(ubi_name_of "$n") || name=''
		if [ "$name" = tp_data ] && [ "$mp" = /tmp/tp_data ]; then
			pass "read-only ubifs $src on /tmp/tp_data is the preinit factory-data mount (not the safety proof)"
		else
			fail "unexpected UBI mount $src on $mp (device maps to '${name:-no accepted device}')"; bad=1
		fi
	done < "$(p /proc/mounts)"
	[ -d "$(p /sys/class/block)" ] || { fail "block sysfs class missing; ubiblock exposure not established"; return 1; }
	for d in "$(p /sys/class/block)"/ubiblock*; do
		sys_entry "$d" || continue
		fail "UBI block device ${d##*/} exists; not part of the expected attachments"; bad=1
	done
	[ "$bad" -eq 0 ]
}

# NAND baseline: what is running, from which slot, and that nothing started Wi-Fi.
# It reads flash state and says nothing about flash protection: this boot can write.
nand_baseline() {
	local d m name slot='' n=0 idx
	for d in "$(p /sys/class/ubi)"/ubi*; do
		m=$(cat "$d/mtd_num" 2>/dev/null); is_dec "$m" || continue
		name=$(cat "$(p "/sys/class/mtd/mtd$m/name")" 2>/dev/null)
		case "$name" in rootfs|rootfs_1) slot=$name; n=$((n + 1));; esac
	done
	[ "$n" -eq 1 ] && pass "running slot: $slot (the only A/B slot attached to UBI)" || fail "expected one attached A/B slot, found $n; the running slot is ambiguous"
	idx=$("$(p /usr/sbin/fw_printenv)" -n tp_boot_idx 2>/dev/null) || idx=''
	case "$idx:$slot" in
		0:rootfs|1:rootfs_1) pass "tp_boot_idx=$idx selects the running slot";;
		:*) unknown "tp_boot_idx could not be read";;
		*) fail "tp_boot_idx=$idx does not select the running slot ${slot:-unknown} (U-Boot fell back, or the slot was changed)";;
	esac
	[ "$(cfg_get nss.general.topology)" = dsa ] && pass "topology=dsa saved: the switch had bound on first boot" || fail "nss.general.topology is not dsa"
	[ "$(cfg_get nss.general.wifi_autoload)" = 0 ] && pass "wifi_autoload=0" || fail "wifi_autoload is not 0; ath11k loads on the next boot"
	for d in zz-stage4a-manual 99-nss-topology; do
		[ ! -e "$(p "/etc/uci-defaults/$d")" ] && pass "$d is not pending" || fail "$d is still pending (it failed, or never ran)"
	done
	[ ! -e "$(p /etc/nss/wifi-stage4a-gates)" ] && pass "no Stage 4a gate record on this NAND boot" || fail "a Stage 4a gate record exists; it must come from RAM-boot evidence, not from this image"
	n=$(readval /etc/nss/takeover-attempts); is_dec "$n" || n=0
	[ "$n" -lt 3 ] && pass "NSS start record is below the loop limit ($n)" || fail "the NSS reset-loop guard has tripped ($n)"
	if [ -e "$(p /etc/ax23-boot-confirmed)" ]; then echo "watchdog: this slot is confirmed, so the watchdog is NOT armed for the next boot"
	else echo "watchdog: this slot is not confirmed yet"; fi
	note "MTD/UBI read-only checks: this is an installed image, flash is writable"
}

case "$STAGE" in
A)
	pre=1
	if [ "$CLASS" = NAND ]; then nand_baseline; else
	root_gate || pre=0
	marker_gate || pre=0
	[ ! -e "$(p /etc/uci-defaults/zz-stage4a-manual)" ] && pass "Stage 4a UCI-default script completed and was removed" || fail "Stage 4a UCI-default script is still pending; fail-closed manual gate must remain"
	mtd_gate || pre=0
	cmdline_gate || pre=0
	ubi_gate "$pre" || :
	ubi_mount_gate || :
	[ "$(cfg_get nss.general.manual_activation 2>/dev/null || true)" = 1 ] && pass "manual NSS activation gate configured" || fail "manual NSS activation gate is not 1"
	echo "NOTE: Linux MTD read-only flags do not verify stock bootloader TFTP/RAM behavior or persistent environment writes."
	echo "NOTE: only data (kernel auto-attach) and tp_data (preinit) may be attached, each with ro_mode=1 on a read-only MTD. This tool never attaches or detaches UBI."
	fi
	wireless_module_absent && pass "ath11k modules not loaded at initial read-only stage" || fail "ath11k already loaded; initial baseline is no longer valid"
	[ "$(cfg_get nss.general.wifi_offload 2>/dev/null || true)" = 0 ] && pass "Wi-Fi NSS configured disabled" || fail "wifi_offload is not explicitly 0"
	;;
B)
	if [ "$CLASS" != NAND ]; then
	echo "operator prerequisite (separate volatile action; console access required):"
	echo "  uci -q set nss.general.manual_activation='0'   # do not commit"
	echo "  /etc/init.d/nss start                        # NSS DSA takeover may interrupt Ethernet"
	echo "  /etc/init.d/network restart                 # rebuild VLAN/DSA interfaces after takeover"
	echo "Run those commands only after Stage A PASS and with a recovery console. This tool runs none of them."
	fi
	full_wired_gate
	echo "NOTE: network-restart history is not inferable; active VLAN/DSA nodes and ECM are the current-state evidence."
	;;
C)
	full_wired_gate
	flow_ownership_gate
	echo "NOTE: direct administrative nft changes can race after this snapshot; do not change firewall/flowtable state during the experiment."
	;;
D)
	full_wired_gate
	flow_ownership_gate
	wireless_module_absent && pass "ath11k, ath11k_ahb and ath11k_pci are not loaded; valid pre-ath11k M1 stage" || fail "ath11k module is already loaded; this is not M1"
	[ "$(cfg_get nss.general.wifi_offload 2>/dev/null || true)" = 0 ] && pass "wifi_offload remains disabled for M1" || fail "wifi_offload must remain 0 for M1"
	if [ "$FAILS" -eq 0 ] && [ "$UNKNOWNS" -eq 0 ]; then
		M1=$(read_mem_kib)
		case "$M1" in ''|*[!0-9]*) M1=''; M2=''; unknown "MemAvailable could not be read";;
			*) echo "DIRECT M1: MemAvailable=${M1} kB evidence_class=$CLASS image_sha256=$IMAGE_SHA hardware=${AX23_HARDWARE_REVISION} utc=$TS"
			   [ "$M1" -ge 37888 ] && pass "M1 meets the unchanged 37 MiB gate" || fail "M1 below 37 MiB; stop before ath11k";; esac
	else
		fail "M1 withheld because full wired/ECM/pbuf/flow-ownership prerequisites failed"
	fi
	echo "NEXT STAGE REQUIRES operator to copy this M1 value, image SHA, hardware revision and UTC into the Stage E environment."
	;;
E)
	metadata_match_m1 || :
	module_loaded ath11k && pass "ath11k core module loaded" || fail "ath11k core is not loaded; operator action required: modprobe ath11k"
	module_loaded ath11k_ahb && fail "ath11k_ahb has probed too early; do not continue this stage" || pass "ath11k_ahb is not loaded yet"
	echo "No module command was executed by this tool."
	;;
F)
	metadata_match_m1 || :
	module_loaded ath11k && pass "ath11k core module loaded" || fail "ath11k core not loaded"
	module_loaded ath11k_ahb && fail "ath11k_ahb already loaded; debug_mask ordering cannot be verified" || pass "ath11k_ahb has not probed"
	mask=$(ath11k_param debug_mask); offload=$(ath11k_param nss_offload)
	# 0x60 = QMI|BOOT. Bit 0x01 (AHB) must stay clear on ramtest-2: its
	# ath11k_ahb root PD notifier calls ath11k_dbg(NULL, ATH11K_DBG_AHB, ...),
	# which oopses in __ath11k_dbg() during ath11k_ahb probe (AX21 v5, 0x61).
	case "$mask" in
		96) pass "debug_mask is 0x60 (readback 96) before AHB probe" ;;
		''|*[!0-9]*) fail "debug_mask must read back decimal 96 (0x60) before AHB probe (got ${mask:-unavailable})" ;;
		*) if [ $((mask & 1)) -ne 0 ]; then
			fail "debug_mask $mask sets 0x01 (ATH11K_DBG_AHB): ramtest-2 dereferences NULL in the ath11k_ahb root PD notifier; set 0x60 (readback 96)"
		   else
			fail "debug_mask must read back 96 (0x60) before AHB probe (got $mask)"
		   fi ;;
	esac
	[ "$offload" = 0 ] && pass "nss_offload=0 before AHB probe" || fail "nss_offload must read 0 before AHB probe (got ${offload:-unavailable})"
	echo "No sysfs or module parameter was changed by this tool."
	;;
G)
	metadata_match_m1 || :
	module_loaded ath11k_ahb && pass "ath11k_ahb module loaded" || fail "ath11k_ahb has not loaded"
	phys=$(phy_count)
	[ "$phys" -eq 2 ] && pass "two PHYs registered after AHB/Q6/QMI initialization" || fail "expected two PHYs after AHB initialization; found $phys (inspect QSEE/Q6/QMI logs)"
	if [ -x "$(p /sbin/dmesg)" ]; then
		logs=$("$(p /sbin/dmesg)" 2>/dev/null | grep -Ei 'qsee|q6|remoteproc|qmi|ath11k|firmware|caldata|regulatory' | tail -35 | sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g; s/[0-9]{1,3}(\.[0-9]{1,3}){3}/x.x.x.x/g')
	elif command -v dmesg >/dev/null 2>&1; then
		logs=$(dmesg 2>/dev/null | grep -Ei 'qsee|q6|remoteproc|qmi|ath11k|firmware|caldata|regulatory' | tail -35 | sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g; s/[0-9]{1,3}(\.[0-9]{1,3}){3}/x.x.x.x/g')
	else
		unknown "dmesg unavailable; QSEE/Q6/QMI logs not inspected"
		logs=''
	fi
	if [ -n "$logs" ]; then
		printf '%s\n' "$logs"
		if printf '%s\n' "$logs" | grep -Ei 'fatal|failed|timeout|crash|oops|out of memory|allocation failed'; then
			fail "failure signature found in selected Q6/QMI/ath11k log lines"
		else
			pass "no selected Q6/QMI/ath11k failure signature found"
		fi
	else
		unknown "selected QSEE/Q6/QMI/ath11k kernel log lines are unavailable"
	fi
	echo "NOTE: two PHYs plus clean logs are diagnostic evidence, not proof of long-term Q6 recovery."
	;;
H)
	metadata_match_m1 || :
	module_loaded ath11k_ahb && pass "AHB radio driver loaded" || fail "ath11k_ahb not loaded"
	[ "$(phy_count)" -eq 2 ] && pass "two PHYs remain registered" || fail "two PHYs are not registered"
	[ "$(cfg_get nss.general.wifi_offload 2>/dev/null || true)" = 0 ] && pass "configured Wi-Fi NSS remains disabled" || fail "wifi_offload must remain 0 for M2"
	offload=$(ath11k_param nss_offload)
	[ "$offload" = 0 ] && pass "runtime ath11k nss_offload=0" || fail "runtime nss_offload must be 0 (got ${offload:-unavailable})"
	if [ "$FAILS" -eq 0 ] && [ "$UNKNOWNS" -eq 0 ]; then
		M2=$(read_mem_kib)
		case "$M2" in ''|*[!0-9]*) M1=''; M2=''; unknown "MemAvailable could not be read";;
			*) echo "DIRECT M2: MemAvailable=${M2} kB evidence_class=$CLASS image_sha256=$IMAGE_SHA hardware=${AX23_HARDWARE_REVISION} utc=$TS"
			   [ "$M2" -ge 16384 ] && pass "M2 meets the unchanged 16 MiB diagnostic gate" || fail "M2 below 16 MiB; stop before any Wi-Fi NSS activation";; esac
	fi
	echo "NOTE: M2 diagnostic threshold is not a production Wi-Fi NSS RAM guarantee."
	;;
I)
	metadata_match_m1 || :
	case "${AX23_M2_KIB:-}" in ''|*[!0-9]*) unknown "provide directly measured AX23_M2_KIB from Stage H";;
		*) [ "$AX23_M2_KIB" -ge 16384 ] && pass "recorded M2 meets diagnostic gate" || fail "recorded M2 below 16 MiB";; esac
	[ "$(printf '%s' "${AX23_M2_IMAGE_SHA256:-}" | tr '[:upper:]' '[:lower:]')" = "$IMAGE_SHA" ] && pass "M2 image SHA matches" || fail "M2 image SHA does not match this boot"
	[ "${AX23_M2_HARDWARE_REVISION:-}" = "${AX23_HARDWARE_REVISION:-}" ] && pass "M2 hardware revision matches" || fail "M2 hardware revision does not match"
	[ -n "${AX23_M2_CAPTURED_UTC:-}" ] && pass "M2 capture timestamp recorded" || unknown "record M2 capture UTC timestamp"
	note "this passive tool never activates Wi-Fi NSS; a separate reviewed next-boot experiment is required"
	echo "Do not arm Wi-Fi NSS unless every prior gate passes and the activation procedure is approved for this exact image and device."
	;;
J)
	[ "$PHASE" = before ] || [ "$PHASE" = after ] || unknown "use phase before or after and capture both around one named workload"
	if out=$(run_nss_status); then
		safe_nss_summary "$out"
		printf '%s\n' "$out" | grep -A8 -E '^  Wi-Fi:.*NSS mode selected|firmware Wi-Fi data path' | sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g' || true
		printf '%s\n' "$out" | grep -q 'NSS mode selected' && pass "Wi-Fi NSS is configured/selected; this alone is not datapath proof" || fail "Wi-Fi NSS is not selected in current status"
		printf '%s\n' "$out" | grep -q 'packets since boot' && unknown "counters are cumulative; compare the before/after captures for positive deltas" || unknown "no per-radio packet evidence; registration/datapath remains unverified"
	else fail "nss-status unavailable"; fi
	echo "J evidence requires before/after deltas for both radios during the same controlled traffic flow; zero/unchanged counters do not prove offload."
	;;
esac

status_result
