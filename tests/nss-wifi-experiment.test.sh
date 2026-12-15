#!/bin/sh
# Runs the actual AX23 Wi-Fi NSS control/guard script against a fake root.
# No router, kernel modules, UCI database, or build tree is touched.
set -eu

here="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT HUP INT TERM
script="${NSS_TEST_SCRIPT:-$here/../package/nss/nss-tools/files/nss-wifi-experiment}"
fail=0
checks=0

check() {
	name="$1" want="$2" got="$3"
	checks=$((checks + 1))
	if [ "$want" = "$got" ]; then
		printf 'PASS  %s\n' "$name"
	else
		printf 'FAIL  %s\n  want: %s\n  got:  %s\n' "$name" "$want" "$got"
		fail=1
	fi
}
run() {
	if [ "${NSS_TEST_SH_KIND:-}" = busybox-ash ]; then
		# BusyBox ash resolves built-in applets ahead of PATH entries. Source the
		# product script with an mv function so the injected state-write failure
		# reaches the same fixture stub used by dash.
		NSS_WIFI_ROOT="$root" NSS_TEST_FW_VERSION="${NSS_TEST_FW_VERSION:-NSS.FW.12.2-156-MP.R}" \
		NSS_TEST_STATE_WRITE_FAIL="${NSS_TEST_STATE_WRITE_FAIL:-0}" busybox ash -c '
			script=$1; shift
			mv() { "$NSS_WIFI_ROOT/bin/mv" "$@"; }
			. "$script" "$@"
		' nss-test "$script" "$@" 2>&1
	else
		NSS_WIFI_ROOT="$root" NSS_TEST_FW_VERSION="${NSS_TEST_FW_VERSION:-NSS.FW.12.2-156-MP.R}" \
		NSS_TEST_STATE_WRITE_FAIL="${NSS_TEST_STATE_WRITE_FAIL:-0}" sh "$script" "$@" 2>&1
	fi
}
exit_code() { if run "$@" >/dev/null 2>&1; then printf '0'; else printf '%s' "$?"; fi; }
uci_file="$root/tmp/uci.db"
mkdir -p "$root/bin" "$root/tmp/sysinfo" "$root/etc/nss" \
	"$root/proc" "$root/proc/sys/dev/nss/n2hcfg" "$root/sys/module/ath11k/parameters" \
	"$root/sys/kernel/debug/qca-dwmac-nss" "$root/sys/class/ieee80211/phy0" \
	"$root/sys/class/ieee80211/phy1" "$root/lib/nss" "$root/usr/sbin" \
	"$root/sbin" "$root/run" "$root/var/run" "$root/sys/kernel/debug/ath11k/ahb0/"
mkdir -p "$root/sys/firmware/devicetree/base/soc@0/nss@40000000"
: > "$root/sys/firmware/devicetree/base/soc@0/nss@40000000/qcom,wlanredirect-enabled"
: > "$root/sys/firmware/devicetree/base/soc@0/nss@40000000/qcom,wlan-dataplane-offload-enabled"
mkdir -p "$root/sys/firmware/devicetree/base/soc/wifi@c000000" "$root/sys/firmware/devicetree/base/soc/wifi@d000000"
printf '\000\000\000\002' > "$root/sys/firmware/devicetree/base/soc/wifi@c000000/qcom,ath11k-fw-memory-mode"
printf '\000\000\000\002' > "$root/sys/firmware/devicetree/base/soc/wifi@d000000/qcom,ath11k-fw-memory-mode"

cat > "$root/lib/nss/functions.sh" <<'EOF'
nss_fw_version() { printf '%s\n' "${NSS_TEST_FW_VERSION:-NSS.FW.12.2-156-MP.R}"; }
EOF
cat > "$root/bin/uci" <<'EOF'
#!/bin/sh
set -eu
root="${NSS_WIFI_ROOT:?}"
db="$root/tmp/uci.db"
mkdir -p "$(dirname "$db")"
[ -f "$db" ] || : > "$db"
case "$1" in
-q) shift ;;
esac
cmd="$1"; shift
case "$cmd" in
get)
	awk -F= -v key="$1" '$1 == key {sub(/^[^=]*=/, ""); print; found=1; exit} END {if (!found) exit 1}' "$db"
	;;
show)
	awk -F= '/^firewall\..*=include$/ {print}' "$db"
	;;
set)
	key="${1%%=*}"; value="${1#*=}"
	if [ "${NSS_TEST_SET_FAIL_KEY:-}" = "$key" ] && [ ! -e "$root/tmp/uci-set-failure-consumed" ]; then
		: > "$root/tmp/uci-set-failure-consumed"
		exit 1
	fi
	tmp="$db.tmp"
	awk -F= -v key="$key" '$1 != key {print}' "$db" > "$tmp"
	printf '%s=%s\n' "$key" "$value" >> "$tmp"
	mv "$tmp" "$db"
	;;
delete)
	key="$1"; tmp="$db.tmp"
	awk -F= -v key="$key" '$1 != key {print}' "$db" > "$tmp"
	mv "$tmp" "$db"
	;;
commit)
	[ "${NSS_TEST_COMMIT_FAIL:-0}" = 0 ]
	;;
*) exit 2 ;;
esac
EOF
cat > "$root/bin/nft" <<'EOF'
#!/bin/sh
if [ "${NSS_TEST_NFT_FLOWTABLES:-0}" = 1 ]; then
	printf 'table inet fw4 {\n flowtable ft { hook ingress priority 0; }\n}\n'
else
	printf 'table inet fw4 {\n}\n'
fi
EOF
chmod +x "$root/bin/uci"
chmod +x "$root/bin/nft"
cat > "$root/bin/mv" <<'EOF'
#!/bin/sh
last=''
for arg do last="$arg"; done
case "$last" in
*/nss-wifi-experiment.state)
	[ "${NSS_TEST_STATE_WRITE_FAIL:-0}" = 1 ] && exit 1
	;;
esac
exec /bin/mv "$@"
EOF
chmod +x "$root/bin/mv"
cat > "$root/usr/sbin/nss-status" <<'EOF'
#!/bin/sh
if [ -r "${NSS_WIFI_ROOT:?}/tmp/status.json" ]; then
	cat "$NSS_WIFI_ROOT/tmp/status.json"
else
	printf '{"wifi_offload":1,"wifi_runtime_evidence":"packets_seen_since_boot","wifili":[{"radio":"IPQ5018/0","tx_sent":9,"rx_delivered":8,"rx_reaped":8}]}\n'
fi
EOF
chmod +x "$root/usr/sbin/nss-status"
printf 'NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner\nguarded_start_locked() {\nserialized_restart() {\n' > "$root/sbin/fw4"
PATH="$root/bin:$PATH"
export PATH NSS_WIFI_ROOT="$root"

reset_config() {
	cat > "$uci_file" <<EOF
nss.general.enabled=1
nss.general.wifi_offload=0
pbuf.opt.memory_profile=auto
EOF
}
set_gate() {
	cat > "$root/etc/nss/wifi-stage4a-gates" <<EOF
result=PASS
board=tplink,archer-ax23-v2
artifact_sha256=$(printf 'a%.0s' $(seq 1 64))
m1_kib=39000
m2_kib=17000
EOF
}
set_runtime() {
	printf 'tplink,archer-ax23-v2\n' > "$root/tmp/sysinfo/board_name"
	printf 'MemTotal: 180000 kB\nMemAvailable: %s kB\n' "${1:-50000}" > "$root/proc/meminfo"
	printf 'phys_if 1: started\n' > "$root/sys/kernel/debug/qca-dwmac-nss/status"
	printf '%s\n' "${2:-0}" > "$root/sys/module/ath11k/parameters/nss_offload"
	: > "$root/proc/modules"
}
reset_config
set_runtime
set_gate

# Negative controls: activation is blocked when same-device gates, exact ABI,
# wired firmware readiness, host-mode ownership, or both PHYs are absent.
mv "$root/etc/nss/wifi-stage4a-gates" "$root/etc/nss/wifi-stage4a-gates.off"
out="$(run prepare || true)"
check 'prepare refuses missing Stage 4a evidence' 1 "$(grep -c 'Stage 4a hardware gates' <<EOF
$out
EOF
)"
grep -q 'Stage 4a gate record is absent' <<EOF
$out
EOF
check 'missing-gate negative control leaves UCI disabled' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"
mv "$root/etc/nss/wifi-stage4a-gates.off" "$root/etc/nss/wifi-stage4a-gates"

sed -i 's/^board=.*/board=tplink,archer-ax21-v5/' "$root/etc/nss/wifi-stage4a-gates"
out="$(run prepare || true)"
grep -q 'record board does not match' <<EOF
$out
EOF
check 'wrong-device Stage 4a record is rejected' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"
set_gate

out="$(NSS_TEST_FW_VERSION=NSS.FW.12.5-210-HK.R run prepare || true)"
grep -q 'requires the pinned NSS.FW.12.2 firmware' <<EOF
$out
EOF
check 'firmware mismatch negative control refuses activation' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"

printf 'phys_if 1: stopped\n' > "$root/sys/kernel/debug/qca-dwmac-nss/status"
out="$(run prepare || true)"
grep -q 'wired NSS firmware has not reached started state' <<EOF
$out
EOF
check 'incomplete NSS initialization negative control refuses activation' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"
printf 'phys_if 1: started\n' > "$root/sys/kernel/debug/qca-dwmac-nss/status"

mv "$root/sys/firmware/devicetree/base/soc@0/nss@40000000/qcom,wlanredirect-enabled" "$root/sys/firmware/devicetree/base/soc@0/nss@40000000/wlanredirect.off"
out="$(run prepare || true)"
grep -q 'does not advertise both Wi-Fi NSS firmware capabilities' <<EOF
$out
EOF
check 'DTS capability negative control refuses activation' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"
mv "$root/sys/firmware/devicetree/base/soc@0/nss@40000000/wlanredirect.off" "$root/sys/firmware/devicetree/base/soc@0/nss@40000000/qcom,wlanredirect-enabled"

printf '\000\000\000\001' > "$root/sys/firmware/devicetree/base/soc/wifi@d000000/qcom,ath11k-fw-memory-mode"
out="$(run prepare || true)"
grep -q 'expected 00000002' <<EOF
$out
EOF
check 'wrong radio memory-mode negative control refuses activation' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"
printf '\000\000\000\002' > "$root/sys/firmware/devicetree/base/soc/wifi@d000000/qcom,ath11k-fw-memory-mode"

printf '1\n' > "$root/sys/module/ath11k/parameters/nss_offload"
out="$(run prepare || true)"
grep -q 'host path' <<EOF
$out
EOF
check 'duplicate or non-host mode preparation is refused' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"
printf '0\n' > "$root/sys/module/ath11k/parameters/nss_offload"

rmdir "$root/sys/class/ieee80211/phy1"
out="$(run prepare || true)"
grep -q 'both baseline radios are not initialized' <<EOF
$out
EOF
check 'missing-radio negative control refuses activation' 0 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file" || true)"
mkdir "$root/sys/class/ieee80211/phy1"

# UCI staging/commit failures must not leave a partial boot-mode transition.
reset_config
set_runtime
set_gate
out="$(NSS_TEST_SET_FAIL_KEY=nss.general.wifi_offload run prepare || true)"
check 'wifi_offload staging failure is reported' 1 "$(printf '%s\n' "$out" | grep -c 'could not stage Wi-Fi NSS setting')"
check 'first UCI set failure leaves Wi-Fi offload disabled' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
check 'first UCI set failure does not add activation marker' 0 "$(grep -c '^nss.general.wifi_activation=' "$uci_file" || true)"
rm -f "$root/tmp/uci-set-failure-consumed"

reset_config
printf 'nss.general.wifi_activation=previous-mode\n' >> "$uci_file"
out="$(NSS_TEST_SET_FAIL_KEY=nss.general.wifi_activation run prepare || true)"
check 'activation marker staging failure is reported' 1 "$(printf '%s\n' "$out" | grep -c 'could not stage experimental activation marker')"
check 'second UCI set failure restores Wi-Fi offload' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
check 'second UCI set failure restores the prior activation value' 1 "$(grep -c '^nss.general.wifi_activation=previous-mode$' "$uci_file")"
rm -f "$root/tmp/uci-set-failure-consumed"

reset_config
printf 'nss.general.wifi_activation=previous-mode\n' >> "$uci_file"
out="$(NSS_TEST_COMMIT_FAIL=1 run prepare || true)"
check 'UCI commit failure is reported' 1 "$(printf '%s\n' "$out" | grep -c 'UCI commit failed')"
check 'commit failure restores Wi-Fi offload' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
check 'commit failure restores the prior activation value' 1 "$(grep -c '^nss.general.wifi_activation=previous-mode$' "$uci_file")"
check 'failed rollback retains the saved configuration for recovery' 1 "$(test -f "$root/etc/nss/wifi-experiment-config.backup" && echo 1 || echo 0)"
rm -f "$root/tmp/uci-set-failure-consumed"

reset_config
rm -f "$root/etc/nss/wifi-experiment-config.backup" "$root/run/nss-wifi-experiment.state"
NSS_TEST_STATE_WRITE_FAIL=1
export NSS_TEST_STATE_WRITE_FAIL
out="$(run prepare || true)"
unset NSS_TEST_STATE_WRITE_FAIL
check 'state-file failure is reported after UCI commit' 1 "$(printf '%s\n' "$out" | grep -c 'could not record reboot-required state')"
check 'state-file failure rolls back committed Wi-Fi offload' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
check 'state-file failure leaves no experimental marker' 0 "$(grep -c '^nss.general.wifi_activation=' "$uci_file" || true)"

reset_config
set_runtime

# The 256 MiB IPQ5018 profile is a separate guard from the diagnostic M1/M2
# gates. It must match the pinned pbuf implementation before ath11k probes.
echo 802816 > "$root/proc/sys/dev/nss/n2hcfg/extra_pbuf_core0"
echo 16336 > "$root/proc/sys/dev/nss/n2hcfg/n2h_high_water_core0"
echo 0 > "$root/proc/sys/dev/nss/n2hcfg/n2h_wifi_pool_buf"
check 'stale zero with no init result fails' 1 "$(exit_code pbuf-check)"
check 'AX23 pbuf check accepts current init and exact aligned values' 0 "$(exit_code pbuf-check 1)"
echo 800000 > "$root/proc/sys/dev/nss/n2hcfg/extra_pbuf_core0"
out="$(run pbuf-check || true)"
check 'unrounded requested pbuf value 800000 is rejected' 1 "$(echo "$out" | grep -c 'expected=802816')"
echo 802817 > "$root/proc/sys/dev/nss/n2hcfg/extra_pbuf_core0"
out="$(run pbuf-check || true)"
check 'arbitrary pbuf readback 802817 is rejected' 1 "$(echo "$out" | grep -c 'expected=802816')"
echo 802816 > "$root/proc/sys/dev/nss/n2hcfg/extra_pbuf_core0"
echo 4096 > "$root/proc/sys/dev/nss/n2hcfg/n2h_wifi_pool_buf"
out="$(run pbuf-check || true)"
check 'pbuf-size negative control blocks an oversized Wi-Fi pool' 1 "$(echo "$out" | grep -c 'refusing ath11k NSS probe')"
echo 0 > "$root/proc/sys/dev/nss/n2hcfg/n2h_wifi_pool_buf"
sed -i 's/^pbuf.opt.memory_profile=.*/pbuf.opt.memory_profile=512mb/' "$uci_file"
out="$(run prepare || true)"
check 'pbuf 512 MiB profile is rejected before config mutation' 1 "$(echo "$out" | grep -c 'requires qca-nss-pbuf memory_profile')"
check 'incompatible pbuf profile leaves Wi-Fi offload disabled' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
reset_config
echo 'nss.general.mem_profile=512m' >> "$uci_file"
out="$(run prepare || true)"
check 'NSS 512 MiB profile is rejected before config mutation' 1 "$(echo "$out" | grep -c 'requires the 256 MiB/auto NSS profile')"
check 'incompatible NSS profile leaves Wi-Fi offload disabled' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
reset_config
set_runtime

# ECM and nft flowtables compete for the same established-flow path: flowtable
# hits bypass the netfilter hooks ECM classifies from. The activation tool must
# refuse these preserved user settings rather than silently rewriting them.
echo 'firewall.@defaults[0].flow_offloading=1' >> "$uci_file"
out="$(run prepare || true)"
check 'software flow offload blocks activation' 1 "$(echo "$out" | grep -c 'software flow offloading must be disabled')"
check 'software flow offload setting is preserved' 1 "$(grep -c '^firewall.@defaults\[0\].flow_offloading=1$' "$uci_file")"
check 'software flow offload refusal leaves Wi-Fi disabled' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
reset_config
set_runtime
echo 'firewall.@defaults[0].flow_offloading_hw=1' >> "$uci_file"
out="$(run prepare || true)"
check 'hardware flow offload blocks activation' 1 "$(echo "$out" | grep -c 'hardware flow offloading must be disabled')"
check 'hardware flow offload setting is preserved' 1 "$(grep -c '^firewall.@defaults\[0\].flow_offloading_hw=1$' "$uci_file")"
check 'hardware flow offload refusal leaves Wi-Fi disabled' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
reset_config
set_runtime
out="$(NSS_TEST_NFT_FLOWTABLES=1 run prepare || true)"
check 'active nft flowtable blocks activation' 1 "$(echo "$out" | grep -c 'active nft flowtables detected')"
check 'active nft flowtable refusal leaves Wi-Fi disabled' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"

out="$(NSS_TEST_NFT_FLOWTABLES=1 run flow-arm || true)"
check 'flow-arm refuses a live fw4 flowtable under the shared lock' 1 "$(echo "$out" | grep -c 'incompatible or could not be verified under the firewall lock')"
check 'flow-arm conflict creates no persistent reservation' 0 "$(test -e "$root/run/nss-ecm-flow-owner" && echo 1 || echo 0)"
check 'flow-arm conflict preserves user flow-offload config' 0 "$(grep -c '^firewall.@defaults\[0\].flow_offloading=1$' "$uci_file" || true)"

reset_config
set_runtime
check 'flow-arm accepts a clear fw4 state' 0 "$(exit_code flow-arm)"
check 'flow-arm creates a volatile owner reservation' 1 "$(test -e "$root/run/nss-ecm-flow-owner" && echo 1 || echo 0)"
check 'flow-arm is idempotent for a clear owner state' 0 "$(exit_code flow-arm)"
printf 'firewall.@defaults[0].flow_offloading=1\n' >> "$uci_file"
out="$(run flow-arm || true)"
check 'flow-arm refuses later UCI flow-offload enablement' 1 "$(echo "$out" | grep -c 'software flow offloading must be disabled')"
check 'late flow-offload setting is preserved' 1 "$(grep -c '^firewall.@defaults\[0\].flow_offloading=1$' "$uci_file")"

reset_config
set_runtime
rm -f "$root/run/nss-ecm-flow-owner"
printf 'firewall.custom=include\nfirewall.custom.type=script\n' >> "$uci_file"
out="$(run flow-arm || true)"
check 'flow-arm refuses a configured script include' 1 "$(echo "$out" | grep -c 'type=script and may bypass ECM ownership')"
check 'script include refusal creates no reservation' 0 "$(test -e "$root/run/nss-ecm-flow-owner" && echo 1 || echo 0)"

reset_config
set_runtime
rm -f "$root/run/nss-ecm-flow-owner"
mv "$root/sbin/fw4" "$root/sbin/fw4.unpatched"
out="$(run flow-arm || true)"
check 'flow-arm refuses missing fw4 guard support' 1 "$(echo "$out" | grep -c 'pinned firewall4 ECM flowtable guard is not installed')"
check 'missing fw4 guard creates no owner reservation' 0 "$(test -e "$root/run/nss-ecm-flow-owner" && echo 1 || echo 0)"
mv "$root/sbin/fw4.unpatched" "$root/sbin/fw4"

reset_config
set_runtime
rm -f "$root/run/nss-ecm-flow-owner"
printf 'NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner\nguarded_start_locked() {\n' > "$root/sbin/fw4"
out="$(run flow-arm || true)"
check 'flow-arm rejects fw4 with incomplete guard markers' 1 "$(echo "$out" | grep -c 'pinned firewall4 ECM flowtable guard is not installed')"
check 'invalid fw4 guard creates no owner reservation' 0 "$(test -e "$root/run/nss-ecm-flow-owner" && echo 1 || echo 0)"
printf 'NSS_ECM_FLOW_OWNER=/run/nss-ecm-flow-owner\nguarded_start_locked() {\nserialized_restart() {\n' > "$root/sbin/fw4"

reset_config
set_runtime
sed -i 's/^nss.general.wifi_offload=0$/nss.general.wifi_offload=1/' "$uci_file"
echo 'nss.general.wifi_activation=experimental' >> "$uci_file"
echo 'firewall.@defaults[0].flow_offloading=1' >> "$uci_file"
out="$(run boot-preflight || true)"
check 'boot preflight rechecks ECM/software-flow ownership' 1 "$(echo "$out" | grep -c 'software flow offloading must be disabled')"

reset_config
set_runtime

# Positive prepare path changes only the requested boot mode, never the live
# ath11k parameter, and always states that a reboot is required.
out="$(run prepare)"
check 'prepare selects experimental mode for next boot' 1 "$(grep -c '^nss.general.wifi_offload=1$' "$uci_file")"
check 'prepare tags the explicit experimental activation mode' 1 "$(grep -c '^nss.general.wifi_activation=experimental$' "$uci_file")"
check 'prepare does not change current kernel mode' 0 "$(cat "$root/sys/module/ath11k/parameters/nss_offload")"
check 'prepare requires reboot rather than live reload' 1 "$(printf '%s\n' "$out" | grep -c 'reboot required')"
check 'prepare records pending transition' reboot-required "$(cat "$root/run/nss-wifi-experiment.state")"
check 'duplicate prepare is idempotent' 1 "$(run prepare | grep -c 'already prepared')"

# Boot preflight must run before ath11k_ahb; it checks firmware, gate record,
# M1 and duplicate ownership. Negative controls prove each check is active.
printf 'MemTotal: 180000 kB\nMemAvailable: 39000 kB\n' > "$root/proc/meminfo"
check 'boot preflight passes with exact firmware, gates and M1' 0 "$(exit_code boot-preflight)"
printf 'MemTotal: 180000 kB\nMemAvailable: 37887 kB\n' > "$root/proc/meminfo"
check 'M1 negative control blocks before ath11k probe' 1 "$(exit_code boot-preflight)"
printf 'MemTotal: 180000 kB\nMemAvailable: 39000 kB\n' > "$root/proc/meminfo"
printf 'ath11k_ahb 123 0 - Live 0x0\n' > "$root/proc/modules"
check 'already-bound negative control rejects duplicate ownership' 2 "$(exit_code boot-preflight)"
printf '\n' > "$root/proc/modules"

# Post-probe verification distinguishes radios/memory from packet evidence.
printf '1\n' > "$root/sys/module/ath11k/parameters/nss_offload"
printf 'ath11k_ahb 123 0 - Live 0x0\n' > "$root/proc/modules"
printf 'MemTotal: 180000 kB\nMemAvailable: 17000 kB\n' > "$root/proc/meminfo"
check 'verify accepts both initialized radios above M2' 0 "$(exit_code verify)"
check 'verify waits for datapath traffic before claiming active' initialized_waiting_for_traffic "$(cat "$root/run/nss-wifi-experiment.state")"
rmdir "$root/sys/class/ieee80211/phy1"
check 'missing-radio negative control fails post-probe verification' 1 "$(exit_code verify)"
mkdir "$root/sys/class/ieee80211/phy1"
printf 'MemTotal: 180000 kB\nMemAvailable: 16383 kB\n' > "$root/proc/meminfo"
check 'M2 negative control fails post-probe verification' 1 "$(exit_code verify)"
printf 'MemTotal: 180000 kB\nMemAvailable: 17000 kB\n' > "$root/proc/meminfo"

out="$(run status)"
check 'one radio counter cannot confirm both-radio active state' 0 "$(printf '%s\n' "$out" | grep -c 'activation_state=verified_active_since_boot')"
check 'one radio counter is still reported as partial evidence' 1 "$(printf '%s\n' "$out" | grep -c 'datapath_evidence=some_radio_packets_seen_since_boot')"
printf '{"wifi_offload":1,"wifi_runtime_evidence":"packets_seen_since_boot","wifili":[{"radio":"IPQ5018/0","tx_sent":0,"rx_delivered":0,"rx_reaped":0},{"radio":"QCN6122/0","tx_sent":0,"rx_delivered":0,"rx_reaped":0}]}\n' > "$root/tmp/status.json"
out="$(run status)"
check 'zero counters from both radio entries are not datapath evidence' 0 "$(printf '%s\n' "$out" | grep -c 'activation_state=verified_active_since_boot')"
check 'zero counters from both radio entries remain unverified' 1 "$(printf '%s\n' "$out" | grep -c 'datapath_evidence=none')"
printf '{"wifi_offload":1,"wifi_runtime_evidence":"packets_seen_since_boot","wifili":[{"radio":"IPQ5018/0","tx_sent":9},{"radio":"QCN6122/0","tx_sent":10}]}\n' > "$root/tmp/status.json"
out="$(run status)"
check 'both radio packet counters confirm observed active path since boot' 1 "$(printf '%s\n' "$out" | grep -c 'activation_state=verified_active_since_boot')"
check 'status distinguishes cumulative datapath evidence' 1 "$(printf '%s\n' "$out" | grep -c 'datapath_evidence=both_radios_packets_seen_since_boot')"

# The on-demand report pairs firmware PDEV counters with host/exception netdev
# totals so the tester can identify which path moved packets.
mkdir -p "$root/sys/class/net/phy0-ap0/statistics"
ln -s ../../ieee80211/phy0 "$root/sys/class/net/phy0-ap0/phy80211"
printf '31\n' > "$root/sys/class/net/phy0-ap0/statistics/tx_packets"
printf '25\n' > "$root/sys/class/net/phy0-ap0/statistics/rx_packets"
out="$(run diagnostics)"
check 'diagnostics report software flow offload UCI state' 1 "$(printf '%s\n' "$out" | grep -c '^uci_flow_offloading=unset$')"
check 'diagnostics report hardware flow offload UCI state' 1 "$(printf '%s\n' "$out" | grep -c '^uci_flow_offloading_hw=unset$')"
check 'diagnostics report no active nft flowtables' 1 "$(printf '%s\n' "$out" | grep -c '^active_nft_flowtables=0$')"
check 'diagnostics report Linux wireless TX netdev packets' 1 "$(printf '%s\n' "$out" | grep -c 'phy0-ap0 linux_tx_packets=31')"
check 'diagnostics report Linux wireless RX netdev packets' 1 "$(printf '%s\n' "$out" | grep -c 'phy0-ap0 linux_tx_packets=31 linux_rx_packets=25')"
out="$(NSS_TEST_NFT_FLOWTABLES=1 run diagnostics)"
check 'diagnostics expose active nft flowtable ownership' 1 "$(printf '%s\n' "$out" | grep -c '^active_nft_flowtables=1$')"

# A flowtable can be installed after the early Wi-Fi probe preflight. Recheck
# ownership immediately before ECM registration, and refuse the ECM module if
# the active datapath has changed in the meantime.
out="$(NSS_TEST_NFT_FLOWTABLES=1 run flow-check || true)"
check 'late active nft flowtable fails the ECM ownership gate' 1 "$(printf '%s\n' "$out" | grep -c 'active nft flowtables detected')"
out="$(run flow-check)"
check 'ECM ownership gate passes with no conflicting flowtable' 0 "$(printf '%s\n' "$out" | grep -c 'active nft flowtables detected' || true)"

# Recovery is configuration-only and reboot-based; the running mode is left
# untouched. This negative control catches an accidental live module unload.
out="$(run disable)"
check 'disable restores host mode for next boot' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
check 'disable clears only the experimental marker' 0 "$(grep -c '^nss.general.wifi_activation=' "$uci_file" || true)"
check 'disable leaves running kernel mode unchanged' 1 "$(cat "$root/sys/module/ath11k/parameters/nss_offload")"
check 'disable explicitly requires reboot' 1 "$(printf '%s\n' "$out" | grep -c 'reboot required')"
printf 'tplink,archer-ax21-v5\n' > "$root/tmp/sysinfo/board_name"
check 'disable rejects a different board' 1 "$(exit_code disable)"
check 'wrong-board disable leaves UCI unchanged' 1 "$(grep -c '^nss.general.wifi_offload=0$' "$uci_file")"
printf 'tplink,archer-ax23-v2\n' > "$root/tmp/sysinfo/board_name"

# Package integration ordering: service preflight runs before entering the
# load path, then M1 is rechecked after pbuf tuning and immediately before AHB
# binds. No live ath11k/Q6 teardown is present in the activation helper.
up="$here/../package/nss/nss-tools/files/nss-dwmac-up"
preflight_line="$(grep -n 'boot-preflight' "$up" | head -1 | cut -d: -f1)"
probe_line="$(grep -n 'wifi_load_now 1' "$up" | head -1 | cut -d: -f1)"
check 'service calls boot preflight before ath11k NSS probe' 1 "$([ "$preflight_line" -lt "$probe_line" ] && echo 1 || echo 0)"
probe_order="$(awk '
  /^wifi_load_now\(\)/ { in_load = 1 }
  in_load && /^[[:space:]]*pbuf_tune[[:space:]]*$/ { pbuf = NR }
  in_load && /boot-preflight/ { gate = NR }
  in_load && /modprobe ath11k_ahb/ { probe = NR; exit }
  END { if (pbuf && gate > pbuf && probe > gate) print 1; else print 0 }
' "$up")"
check 'M1 is rechecked after pool tuning before ath11k AHB probe' 1 "$probe_order"
pool_check_line="$(grep -n 'nss-wifi-experiment pbuf-check' "$up" | head -1 | cut -d: -f1)"
check 'source-defined pbuf values are checked before the M1 gate and AHB probe' 1 "$(awk -v check="$pool_check_line" -v probe="$probe_line" 'BEGIN { if (check > 0 && check < probe) print 1; else print 0 }')"
check 'unarmed AX23 offload request selects host mode without UCI mutation' 1 "$(grep -c '^  WIFI_OFFLOAD=0$' "$up")"
check 'deferred unarmed AX23 path loads ath11k on host mode' 1 "$(grep -F -c 'WIFI_DEFERRED=1' "$up")"
check 'AHB loader accepts the deferred host fallback' 1 "$(grep -F -c '[ "$WIFI_DEFERRED" = 1 ]' "$up")"
check 'service uses the effective selected Wi-Fi mode' 1 "$(grep -F -c 'wifi_load_now "$WIFI_OFFLOAD"' "$up")"
check 'unarmed AX23 request no longer takes the old no-radio exit' 0 "$(grep -F -c 'requires the explicit experimental prepare path; Wi-Fi was left unloaded' "$up" || true)"
check 'activation tool contains no live ath11k or Q6 unload' 0 "$(grep -Eic 'rmmod.*(ath11k|q6|wcss)|modprobe -r.*(ath11k|q6|wcss)' "$here/../package/nss/nss-tools/files/nss-wifi-experiment" || true)"
flow_check_line="$(grep -n 'nss-wifi-experiment flow-arm' "$up" | head -1 | cut -d: -f1)"
ecm_line="$(grep -n 'modprobe ecm front_end_selection=1' "$up" | head -1 | cut -d: -f1)"
check 'locked ECM flow-owner reservation runs before ECM registration' 1 "$([ -n "$flow_check_line" ] && [ "$flow_check_line" -lt "$ecm_line" ] && echo 1 || echo 0)"
check 'conntrack events, module load, readiness, NSS front end and configuration failures record failed_ecm' 5 "$(grep -F -c 'state failed_ecm' "$up")"
check 'ECM module failure is not reported as active' 1 "$(grep -F -c 'do not treat Wi-Fi NSS as active' "$up")"
check 'ECM readiness is checked before experimental success checks' 1 "$(grep -F -c 'poll_until 15 ecm_ready' "$up")"

printf '\n%d checks; failures=%d\n' "$checks" "$fail"
[ "$fail" -eq 0 ]
