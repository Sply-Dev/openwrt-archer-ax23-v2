#!/bin/sh
# Read-only, low-volume sample for an authorized AX23 hardware tester.
# No full network config, nft ruleset, SSIDs, MAC addresses or firmware dumps.
set -eu

printf 'timestamp_utc=%s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
for spec in 'network.@globals[0].packet_steering' \
	'firewall.@defaults[0].flow_offloading' \
	'firewall.@defaults[0].flow_offloading_hw'; do
	printf '%s=' "$spec"
	uci -q get "$spec" 2>/dev/null || printf 'unset\n'
done

awk '/^(MemTotal|MemAvailable|SReclaimable|SUnreclaim|CmaFree):/ { print }' /proc/meminfo
awk '/^cpu[0-9]+ / { print }' /proc/stat
awk '/^(NET_RX|NET_TX|TASKLET|RCU):/ { print }' /proc/softirqs
awk '/DP_EXT_IRQ|ce[0-9]+|eth[0-9]+/ { print }' /proc/interrupts

for dev in /sys/class/net/*; do
	name=${dev##*/}
	case "$name" in eth*|wlan*|phy*|ap*|br-lan) ;; *) continue ;; esac
	for queue in "$dev"/queues/rx-*/rps_cpus; do
		[ -r "$queue" ] || continue
		printf 'rps:%s:%s=%s\n' "$name" "${queue%/rps_cpus}" "$(cat "$queue")"
	done
done

for file in /sys/kernel/debug/ath11k/*/tx_resource_stats \
	/sys/kernel/debug/ieee80211/phy*/ath11k/tx_resource_stats; do
	[ -r "$file" ] || continue
	printf 'tx_resource_stats:%s\n' "$file"
	cat "$file"
done

if command -v ax23-nss-status >/dev/null 2>&1; then
	ax23-nss-status
fi

for file in /sys/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count \
	/sys/kernel/debug/ecm/ecm_nss_ipv6/accelerated_count; do
	[ -r "$file" ] || continue
	printf '%s=%s\n' "$file" "$(cat "$file")"
done
