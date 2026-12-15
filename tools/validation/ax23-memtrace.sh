#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# AX21/AX23 memory time series for the load/recovery procedure. READ-ONLY.
#
#   sh ax23-memtrace.sh sample INTERVAL COUNT [MARKFILE]   CSV time series on stdout
#   sh ax23-memtrace.sh detail [LABEL]                     memory, complete NSS/ath11k stats, sockets
#
# Each row carries the phase named in MARKFILE (default /tmp/ax23-mem.phase,
# written by the operator: idle0, burst1, idle1, ...); the tool only reads it.
# untracked_kB = MemTotal - MemFree - Cached - Buffers - AnonPages - Slab -
# KernelStack - PageTables - VmallocUsed - Percpu: pages the kernel owns but
# meminfo does not classify (page-backed skbs, page_pool, driver alloc_page).
# nss_pool_kB = nss_skb_count * page size: the NSS empty-buffer pool when the
# driver backs each empty buffer with its own page (nss_core_alloc_empty_buffer).
# Analyse with: python3 ax23_report.py memtrace FILE.csv
# Cost per sample: one pass each over meminfo, buddyinfo, zoneinfo, slabinfo,
# softirqs, stat and dmesg. COUNT <= 7200 rows (about 2.5 MB if redirected to
# tmpfs: keep the file small on a 256 MB unit, e.g. 5 s x 400 rows).
# The OOM stop counts only kernel-log lines that appear after sampling starts.
# Exit: 0 done, 1 stop condition (MemAvailable floor, OOM), 2 unknown, 64 usage.
set -u
ROOT=${AX23_STAGE_ROOT:-}
ROOT=${ROOT%/}
p() { printf '%s%s' "$ROOT" "$1"; }
rd() { cat "$(p "$1")" 2>/dev/null; }
num() { case "$1" in ''|*[!0-9]*) return 1 ;; esac; }
usage() { sed -n '4,6p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 64; }
klog() { if [ -n "$ROOT" ]; then cat "$(p /dmesg.txt)" 2>/dev/null; else dmesg 2>/dev/null; fi; }
DRV=/sys/kernel/debug/qca-nss-drv/stats
PAGE_KB=${AX23_PAGE_KB:-4}
CAPTURE_SCHEMA_VERSION=2
FIELDS="MemTotal MemFree MemAvailable Buffers Cached Shmem AnonPages Slab SReclaimable SUnreclaim KernelStack PageTables VmallocUsed Percpu"
HDR="uptime_s,phase,$(echo $FIELDS | tr ' ' ','),untracked_kB,nss_skb_count,nss_pool_kB,nss_nbuf_alloc_errors,conntrack,ecm_conns,pcp_pages,free_o0_3,free_o4_7,free_o8_up,skbuff_head_objs,tcp_mem_pages,ath11k_in_flight,net_rx_cpu0,net_rx_cpu1,cpu0_busy,cpu0_total,cpu1_busy,cpu1_total"

meminfo_row() {
	awk -v want="$FIELDS" '
		BEGIN { n = split(want, f, " ") }
		$3 == "kB" { k = $1; sub(/:$/, "", k); v[k] = $2 }
		END {
			for (i = 1; i <= n; i++) printf "%s%s", (i > 1 ? "," : ""), v[f[i]]
			u = v["MemTotal"] - v["MemFree"] - v["Cached"] - v["Buffers"] - v["AnonPages"] - v["Slab"] \
			    - v["KernelStack"] - v["PageTables"] - v["VmallocUsed"] - v["Percpu"]
			printf ",%d", u
		}' "$(p /proc/meminfo)" 2>/dev/null
}
stat_val() { awk -v k="$2" '$2 == "=" && ($1 == k || $1 ~ ("_" k "$")) { print $3; exit }' "$(p "$DRV/$1")" 2>/dev/null; }
buddy() { # free kB by order class, all zones
	awk -v pk="$PAGE_KB" '$1 == "Node" { for (i = 5; i <= NF; i++) { o = i - 5; kb = $i * pk
		for (j = 0; j < o; j++) kb *= 2
		if (o <= 3) a += kb; else if (o <= 7) b += kb; else c += kb } }
		END { printf "%d,%d,%d", a, b, c }' "$(p /proc/buddyinfo)" 2>/dev/null || printf ',,'
}
pcp() { awk '$1 == "count:" { s += $2 } END { print s + 0 }' "$(p /proc/zoneinfo)" 2>/dev/null; }
slab_objs() { awk -v n="$1" '$1 == n { print $2; exit }' "$(p /proc/slabinfo)" 2>/dev/null; }
tcp_mem() { awk '$1 == "TCP:" { for (i = 2; i < NF; i++) if ($i == "mem") { print $(i + 1); exit } }' "$(p /proc/net/sockstat)" 2>/dev/null; }
in_flight() { cat "$(p /sys/kernel/debug/ath11k)"/*/tx_resource_stats 2>/dev/null | sed -n 's/.*in_flight=\([0-9]*\).*/\1/p' | awk '{ s += $1 } END { if (NR) print s }'; }
net_rx() { awk '$1 == "NET_RX:" { printf "%s,%s", $2, $3 }' "$(p /proc/softirqs)" 2>/dev/null; }
cpu_jiffies() { # busy,total per CPU (busy = total - idle - iowait)
	awk '$1 == "cpu0" || $1 == "cpu1" { t = 0; for (i = 2; i <= NF; i++) t += $i; b[$1] = (t - $5 - $6) "," t }
		END { printf "%s,%s", (b["cpu0"] == "" ? "," : b["cpu0"]), (b["cpu1"] == "" ? "," : b["cpu1"]) }' "$(p /proc/stat)" 2>/dev/null || printf ',,,'
}
oomcount() { klog | grep -Eci 'out of memory|oom-kill|page allocation failure'; }
phase() { local f=$1 v; v=$(head -c 32 "$f" 2>/dev/null | tr -cd 'A-Za-z0-9._-'); echo "${v:-none}"; }

sample() {
	local iv=$1 cnt=$2 mark=${3:-/tmp/ax23-mem.phase} floor=${AX23_MEM_FLOOR_KB:-16384} i=0 low=0 m skb a oom0
	num "$iv" && num "$cnt" && [ "$iv" -ge 1 ] && [ "$cnt" -ge 1 ] && [ "$cnt" -le 7200 ] || usage
	oom0=$(oomcount)
	echo "$HDR"
	while [ "$i" -lt "$cnt" ]; do
		m=$(meminfo_row)
		[ -n "$m" ] || { echo "UNKNOWN: /proc/meminfo unreadable"; exit 2; }
		skb=$(stat_val drv nss_skb_count)
		echo "$(cut -d' ' -f1 "$(p /proc/uptime)" 2>/dev/null),$(phase "$mark"),$m,$skb,${skb:+$((skb * PAGE_KB))},$(stat_val drv nbuf_alloc_errors),$(rd /proc/sys/net/netfilter/nf_conntrack_count),$(rd /sys/kernel/debug/ecm/ecm_db/connection_count | head -1 | tr -cd '0-9'),$(pcp),$(buddy),$(slab_objs skbuff_head_cache),$(tcp_mem),$(in_flight),$(net_rx),$(cpu_jiffies)"
		a=$(echo "$m" | cut -d, -f3)
		if num "$a" && [ "$a" -lt "$floor" ]; then low=$((low + 1)); else low=0; fi
		[ "$low" -ge 3 ] && { echo "STOP: MemAvailable below $floor kB for 3 consecutive samples"; exit 1; }
		[ "$(oomcount)" -gt "$oom0" ] && { echo "STOP: new OOM or allocation failure in kernel log"; exit 1; }
		i=$((i + 1)); [ "$i" -lt "$cnt" ] && sleep "$iv"
	done
	echo "MEMTRACE: $cnt samples"
}

detail() {
	echo "### memtrace detail capture_schema_version=$CAPTURE_SCHEMA_VERSION label=${1:-none} capture_started_utc=$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo UNAVAILABLE) uptime_s=$(cut -d' ' -f1 "$(p /proc/uptime)" 2>/dev/null)"
	echo "### meminfo"; rd /proc/meminfo || echo "UNAVAILABLE: /proc/meminfo"
	echo "### buddyinfo"; rd /proc/buddyinfo
	echo "### pagetypeinfo (complete free blocks by migrate type)"; rd /proc/pagetypeinfo || echo "UNAVAILABLE: /proc/pagetypeinfo"
	echo "### zoneinfo pcp and watermarks (all matching fields)"; grep -E '^Node|^ +cpu:|^ +count:|^ +high:|^ +batch:|nr_free_pages|^ +(min|low|high) ' "$(p /proc/zoneinfo)" 2>/dev/null || echo "UNAVAILABLE: /proc/zoneinfo"
	echo "### slab top 15 by size (name active_objs num_objs objsize -> kB)"
	awk 'NR > 2 { printf "%s %s %s %s %d\n", $1, $2, $3, $4, $3 * $4 / 1024 }' "$(p /proc/slabinfo)" 2>/dev/null | sort -k5 -n -r | head -15
	echo "### NSS driver statistics (complete raw files)"
	for f in drv n2h; do
		if [ -r "$(p "$DRV/$f")" ]; then echo "[$DRV/$f]"; cat "$(p "$DRV/$f")" 2>/dev/null || echo "UNAVAILABLE: read failed: $DRV/$f"
		else echo "UNAVAILABLE: $DRV/$f"; fi
	done
	for f in n2h_empty_pool_buf_core0 n2h_low_water_core0 n2h_high_water_core0 n2h_wifi_pool_buf extra_pbuf_core0; do
		v=$(rd "/proc/sys/dev/nss/n2hcfg/$f"); [ -n "$v" ] || v=UNAVAILABLE
		printf '%s=%s\n' "$f" "$v"
	done
	echo "### conntrack / ECM"
	printf 'nf_conntrack_count=%s nf_conntrack_max=%s ecm_connections=%s\n' "$(rd /proc/sys/net/netfilter/nf_conntrack_count)" \
		"$(rd /proc/sys/net/netfilter/nf_conntrack_max)" "$(rd /sys/kernel/debug/ecm/ecm_db/connection_count | head -1)"
	echo "### sockets"; rd /proc/net/sockstat
	echo "### ath11k SoC datapath and TX resources (complete raw files)"
	seen=0
	for d in "$(p /sys/kernel/debug/ath11k)"/*; do
		[ -d "$d" ] || continue
		seen=1
		for f in soc_dp_stats tx_resource_stats; do
			if [ -r "$d/$f" ]; then echo "[$d/$f]"; cat "$d/$f" 2>/dev/null || echo "UNAVAILABLE: read failed: $d/$f"
			else echo "UNAVAILABLE: $d/$f"; fi
		done
	done
	[ "$seen" = 1 ] || echo "UNAVAILABLE: ath11k debugfs device directories"
	echo "### softnet_stat (processed dropped time_squeeze, hex, per CPU)"; awk '{ print $1, $2, $3 }' "$(p /proc/net/softnet_stat)" 2>/dev/null
	echo "### capture_finished_utc=$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo UNAVAILABLE)"
	return 0
}

[ "$#" -ge 1 ] || usage
case "$1" in
	sample) [ "$#" -ge 3 ] && [ "$#" -le 4 ] || usage; sample "$2" "$3" "${4:-}" ;;
	detail) [ "$#" -le 2 ] || usage; case "${2:-}" in *[!A-Za-z0-9._-]*) usage ;; esac; detail "${2:-}" ;;
	*) usage ;;
esac
