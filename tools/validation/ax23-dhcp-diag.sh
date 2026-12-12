#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# AX21/AX23 LAN DHCP timeout capture - on-router part. READ-ONLY.
#
#   sh ax23-dhcp-diag.sh snapshot [LABEL]           one full capture + signals
#   sh ax23-dhcp-diag.sh watch INTERVAL COUNT [DIR] CSV samples; full capture on each new signal
#   sh ax23-dhcp-diag.sh events SECONDS              timestamped ubus events (ifup/ifdown, dnsmasq object add/remove)
#   sh ax23-dhcp-diag.sh pcap SECONDS [PACKETS]      DHCP header metadata on br-lan (needs tcpdump + timeout)
#
# It never restarts or signals services, runs udhcpc, edits uci, changes links,
# addresses, bridges or nft rules, or writes debugfs. Writes go only to stdout
# and, for watch, to DIR (default /tmp/ax23-dhcp, at most 6 captures + CSV).
# Signals name what was observed; they are inputs to the hypothesis table in
# docs/validation/AX23-DEC12-RELIABILITY.md section 1, not a root-cause verdict.
# Cost per watch sample: one bounded logread pass, one dmesg pass, a few /proc
# and /sys reads. watch keeps at most 7200 CSV rows (< 1.5 MB tmpfs) + 6 captures.
# Exit: 0 no failure signal, 1 failure signal(s) present, 2 unknown, 64 usage.
# DHCP client hostnames are masked at source; output still contains MAC and IP
# addresses: run ax23_report.py redact before sharing.
set -u
ROOT=${AX23_STAGE_ROOT:-}
ROOT=${ROOT%/}
BR=${AX23_DHCP_BRIDGE:-br-lan}
IFACE=${AX23_DHCP_IFACE:-lan}
p() { printf '%s%s' "$ROOT" "$1"; }
rd() { cat "$(p "$1")" 2>/dev/null; }
sec() { echo; echo "### $*"; }
kv() { printf '%s=%s\n' "$1" "$2"; }
have() { command -v "$1" >/dev/null 2>&1; }
up_s() { cut -d' ' -f1 "$(p /proc/uptime)" 2>/dev/null; }
usage() { sed -n '4,8p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 64; }
num() { case "$1" in ''|*[!0-9]*) return 1 ;; esac; }

hostmask() { # drop client hostnames from dnsmasq lease lines and ubus dhcp events
	sed -E 's/(DHCP[A-Z]+\([^)]*\) [0-9.]+ [0-9a-fA-F:]{17}) [^ ].*/\1 <host>/; s/"(name|hostname)": *"[^"]*"/"\1":"<host>"/g'
}
logs() { # system log, bounded; fixture: $ROOT/logread.txt
	if [ -n "$ROOT" ]; then tail -n 4000 "$(p /logread.txt)" 2>/dev/null
	elif have logread; then logread 2>/dev/null | tail -n 4000
	fi | hostmask
}
logscan() { # one pass: discover offer request ack nak noaddr_range refused pkt_noaddr
	logs | awk -v br="$BR" '
		/DHCPDISCOVER/ { d++ } /DHCPOFFER/ { o++ } /DHCPREQUEST/ { q++ } /DHCPACK/ { a++ } /DHCPNAK/ { n++ }
		/no address range available for DHCP request/ { r++ }
		index($0, "running DHCP-server on interface \047" br "\047") { f++ }
		/DHCP packet received on .* which has no address/ { x++ }
		END { printf "%d %d %d %d %d %d %d %d\n", d, o, q, a, n, r, f, x }'
}
klog() { if [ -n "$ROOT" ]; then cat "$(p /dmesg.txt)" 2>/dev/null; else dmesg 2>/dev/null; fi; }
iface_status() { have ubus && ubus call "network.interface.$1" status 2>/dev/null; }
json_bool() { grep -q "\"$1\": *true"; }
json_str() { sed -n "s/.*\"$1\": *\"\([^\"]*\)\".*/\1/p" | head -1; }
dnsmasq_pid() {
	if [ -n "$ROOT" ]; then rd /pidof-dnsmasq.txt | head -1; return; fi
	pidof dnsmasq 2>/dev/null | cut -d' ' -f1
}
br_addr4() {
	if have ip; then ip -4 -o addr show dev "$BR" 2>/dev/null | sed -n 's/.* inet \([0-9.\/]*\).*/\1/p' | head -1; fi
}
fwd_ports() { # bridge ports in forwarding state (3)
	local d n=0 s
	for d in "$(p /sys/class/net/$BR/brif)"/*; do
		[ -r "$d/state" ] || continue
		s=$(cat "$d/state" 2>/dev/null)
		[ "$s" = 3 ] && n=$((n + 1))
	done
	echo $n
}
udp67() { # "present rx_queue drops" for a socket bound to local port 67 (any address)
	awk 'NR > 1 { split($2, a, ":"); if (a[2] == "0043") { split($5, q, ":"); n++; rq += ("0x" q[2]) + 0; dr += $NF } }
		END { printf "%d %d %d\n", n, rq, dr }' "$(p /proc/net/udp)" 2>/dev/null || echo "NA NA NA"
}
snmp_udp() { # InDatagrams NoPorts InErrors RcvbufErrors
	awk '$1 == "Udp:" { if (!h) { for (i = 2; i <= NF; i++) c[$i] = i; h = 1; next }
		printf "%s %s %s %s\n", $c["InDatagrams"], $c["NoPorts"], $c["InErrors"], $c["RcvbufErrors"]; exit }' \
		"$(p /proc/net/snmp)" 2>/dev/null
}
stamps() { # dnsmasq dhcp_check cache: /var/run/dnsmasq.<cfg>.<ifname>.dhcp holds 1 = refused
	local f
	for f in "$(p /var/run)"/dnsmasq.*.dhcp; do
		[ -r "$f" ] || continue
		printf '%s=%s\n' "${f##*/}" "$(head -c 8 "$f" 2>/dev/null)"
	done
}
confs() { ls "$(p /var/etc)"/dnsmasq.conf.* 2>/dev/null; }
dhcp_lines() { local f; for f in $(confs); do grep -E '^(dhcp-range|no-dhcp-interface|interface|except-interface|listen-address|bind-|dhcp-authoritative)' "$f" 2>/dev/null; done; }

signals() { # space-separated observed failure signals; LOGSCAN may hold a fresh logscan
	local s='' pid st r u
	set -- ${LOGSCAN:-$(logscan)}
	r=$6 u=$8
	pid=$(dnsmasq_pid)
	[ -n "$pid" ] || s="$s DNSMASQ_NOT_RUNNING"
	stamps | grep -q "\.$BR\.dhcp=1" && s="$s DHCP_CHECK_REFUSED"
	[ "${7:-0}" -gt 0 ] && { case "$s" in *DHCP_CHECK_REFUSED*) ;; *) s="$s DHCP_CHECK_REFUSED_LOG" ;; esac; }
	if [ -n "$(confs)" ]; then
		dhcp_lines | grep -q '^dhcp-range=' || s="$s NO_DHCP_RANGE"
		dhcp_lines | grep -qx "no-dhcp-interface=$BR" && s="$s NO_DHCP_ON_BRIDGE"
	else
		s="$s NO_DNSMASQ_CONFIG"
	fi
	if [ -z "$ROOT" ] || [ -e "$(p /sys/class/net)" ]; then
		[ -e "$(p /sys/class/net/$BR)" ] || s="$s BRIDGE_MISSING"
	fi
	st=$(iface_status "$IFACE")
	if [ -n "$st" ]; then printf '%s' "$st" | json_bool up || s="$s IFACE_DOWN"; fi
	if have ip; then [ -n "$(br_addr4)" ] || s="$s BRIDGE_NO_IPV4"; fi
	[ -d "$(p /sys/class/net/$BR/brif)" ] && [ "$(fwd_ports)" = 0 ] && s="$s NO_FORWARDING_PORT"
	set -- $(udp67)
	case "$1" in 0) s="$s NO_UDP67_SOCKET" ;; NA) ;; *) [ "${3:-0}" -gt 0 ] 2>/dev/null && s="$s UDP67_DROPS" ;; esac
	[ "${r:-0}" -gt 0 ] && s="$s NO_ADDRESS_RANGE_LOG"
	[ "${u:-0}" -gt 0 ] && s="$s PACKET_ON_IFACE_WITHOUT_ADDR_LOG"
	klog | grep -Eqi 'out of memory|oom-kill' && s="$s OOM"
	echo "${s# }"
}

snapshot() {
	local f st
	sec "identity"
	kv utc "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null)"
	kv label "${LABEL:-none}"
	kv uptime_s "$(up_s)"
	kv board "$(rd /tmp/sysinfo/board_name)"
	kv revision "$(sed -n "s/^DISTRIB_REVISION=['\"]\{0,1\}\([^'\"]*\).*/\1/p" "$(p /etc/openwrt_release)" 2>/dev/null)"
	kv rootfs "$(awk '$2=="/"{t=$3} END{print t}' "$(p /proc/mounts)" 2>/dev/null)"
	sec "services"
	kv dnsmasq_pid "$(dnsmasq_pid)"
	[ -z "$ROOT" ] && ps 2>/dev/null | grep -E 'dnsmasq|netifd|odhcpd|udhcpc|ujail|nss-dwmac-up' | grep -v grep | cut -c1-160 | head -20
	have ubus && ubus call service list '{"name":"dnsmasq"}' 2>/dev/null | grep -E '"(running|pid|exit_code|term_timeout|respawn)"' | head -12
	kv nss_glue "$(rd /sys/kernel/debug/qca-dwmac-nss/status | tr '\n' ' ' | cut -c1-200)"
	kv dsa_tagging "$(rd /sys/class/net/eth0/dsa/tagging)"
	sec "dnsmasq dhcp_check cache (1 = refused DHCP on that interface for this boot)"
	stamps
	sec "dnsmasq generated DHCP config"
	for f in $(confs); do kv file "$f"; [ -z "$ROOT" ] && kv mtime "$(date -r "$f" '+%H:%M:%S' 2>/dev/null)"; done
	dhcp_lines | head -40
	sec "netifd interfaces"
	for f in "$IFACE" wan; do
		st=$(iface_status "$f")
		[ -n "$st" ] || { kv "$f" UNAVAILABLE; continue; }
		kv "$f.up" "$(printf '%s' "$st" | json_bool up && echo true || echo false)"
		kv "$f.pending" "$(printf '%s' "$st" | json_bool pending && echo true || echo false)"
		kv "$f.uptime" "$(printf '%s' "$st" | sed -n 's/.*"uptime": *\([0-9]*\).*/\1/p' | head -1)"
		kv "$f.l3_device" "$(printf '%s' "$st" | json_str l3_device)"
		kv "$f.proto" "$(printf '%s' "$st" | json_str proto)"
	done
	sec "links, addresses and routes"
	if have ip; then
		ip -o link show 2>/dev/null | sed 's/ link\/ether.*//' | cut -c1-160 | head -30
		ip -4 -o addr show 2>/dev/null | cut -c1-120
		ip -4 route show 2>/dev/null | head -20
	fi
	sec "bridge $BR membership (state 0 disabled 1 listening 2 learning 3 forwarding 4 blocking)"
	for f in "$(p /sys/class/net/$BR/brif)"/*; do
		[ -r "$f/state" ] || continue
		kv "${f##*/}" "state=$(cat "$f/state") carrier=$(cat "$(p /sys/class/net/${f##*/}/carrier)" 2>/dev/null || echo NA) oper=$(cat "$(p /sys/class/net/${f##*/}/operstate)" 2>/dev/null)"
	done
	kv bridge_forward_delay "$(rd /sys/class/net/$BR/bridge/forward_delay)"
	kv bridge_stp "$(rd /sys/class/net/$BR/bridge/stp_state)"
	sec "DHCP sockets and UDP counters"
	kv udp67 "$(udp67) (sockets rx_queue_bytes drops)"
	kv snmp_udp "$(snmp_udp) (InDatagrams NoPorts InErrors RcvbufErrors)"
	awk 'NR > 1 { split($2, a, ":"); if (a[2] == "0043" || a[2] == "0044") print "udp", $2, $5, "drops=" $NF }' "$(p /proc/net/udp)" 2>/dev/null
	kv br_rx_packets "$(rd /sys/class/net/$BR/statistics/rx_packets)"
	kv br_tx_packets "$(rd /sys/class/net/$BR/statistics/tx_packets)"
	kv leases "$(grep -c . "$(p /tmp/dhcp.leases)" 2>/dev/null || echo 0)"
	sec "firewall input for $BR (read-only listing)"
	if [ -z "$ROOT" ] && have nft; then
		nft list chain inet fw4 input 2>/dev/null | grep -E "iifname|jump input_" | head -12
		nft list chain inet fw4 input_lan 2>/dev/null | grep -vE '^\s*$' | head -12
	else
		echo "nft: not queried"
	fi
	sec "DHCP transaction counts in the system log"
	set -- $(logscan)
	kv log.DHCPDISCOVER "$1"; kv log.DHCPOFFER "$2"; kv log.DHCPREQUEST "$3"; kv log.DHCPACK "$4"; kv log.DHCPNAK "$5"
	kv "log.no address range" "$6"; kv "log.refusing to start" "$7"
	sec "system log: dnsmasq / netifd / nss / link (last 80)"
	logs | grep -E 'dnsmasq|netifd|nss|udhcpc|Interface|link is|Link is|br-lan|procd' | tail -n 80 | cut -c1-220
	sec "kernel: link and bridge events (last 40)"
	klog | grep -E 'Link is|entered (forwarding|disabled|blocking)|qca-dwmac|data plane|tagger' | tail -n 40 | cut -c1-200
	sec "signals"
	SIG=$(signals)
	kv signals "${SIG:-none}"
}

watch() { # watch INTERVAL COUNT [DIR]
	local iv=$1 cnt=$2 dir=${3:-/tmp/ax23-dhcp} i=0 last='' sig n=0 pid st lan u
	num "$iv" && num "$cnt" || usage
	[ "$cnt" -ge 1 ] && [ "$cnt" -le 7200 ] && [ "$iv" -ge 1 ] || usage
	mkdir -p "$dir" 2>/dev/null || { echo "UNKNOWN: cannot create $dir"; exit 2; }
	echo "uptime_s,dnsmasq_pid,iface_up,bridge_ipv4,forwarding_ports,udp67_sockets,udp67_rxq,udp67_drops,udp_in,udp_noports,udp_inerr,udp_rcvbuf,br_rx_packets,log_discover,log_offer,log_ack,signals" | tee "$dir/watch.csv"
	while [ "$i" -lt "$cnt" ]; do
		pid=$(dnsmasq_pid)
		st=$(iface_status "$IFACE"); lan=NA
		[ -n "$st" ] && { printf '%s' "$st" | json_bool up && lan=1 || lan=0; }
		u=$(snmp_udp)
		LOGSCAN=$(logscan)
		sig=$(signals)
		set -- $LOGSCAN
		echo "$(up_s),${pid:-0},$lan,$(br_addr4),$(fwd_ports),$(udp67 | tr ' ' ','),$(echo "${u:-NA NA NA NA}" | tr ' ' ','),$(rd /sys/class/net/$BR/statistics/rx_packets),$1,$2,$4,${sig:-none}" | tee -a "$dir/watch.csv"
		if [ -n "$sig" ] && [ "$sig" != "$last" ] && [ "$n" -lt 6 ]; then
			n=$((n + 1))
			LABEL="watch-$n" snapshot > "$dir/capture-$n.txt" 2>&1
			echo "# signal change -> $dir/capture-$n.txt"
		fi
		last=$sig
		i=$((i + 1)); [ "$i" -lt "$cnt" ] && sleep "$iv"
	done
	echo "WATCH: $cnt samples, $n capture(s) in $dir"
}

# events SECONDS: timestamp every ubus event (netifd interface actions,
# ubus.object.add/remove for dnsmasq = its (re)start time).
events() {
	local t=$1
	num "$t" && [ "$t" -ge 1 ] && [ "$t" -le 3600 ] || usage
	have ubus || { echo "UNKNOWN: ubus not available"; exit 2; }
	echo "# uptime_s event (bounded: $t s, 2000 lines)"
	ubus -t "$t" listen 2>/dev/null | head -n 2000 | while IFS= read -r l; do
		printf '%s %s\n' "$(up_s)" "$l" | hostmask | cut -c1-300
	done
}

pcap() { # pcap SECONDS [PACKETS]: link-layer + BOOTP summary only, no payload dump
	local t=$1 c=${2:-40}
	num "$t" && num "$c" && [ "$t" -ge 1 ] && [ "$t" -le 600 ] && [ "$c" -ge 1 ] && [ "$c" -le 200 ] || usage
	have tcpdump || { echo "UNKNOWN: tcpdump not installed; use watch (log and UDP counters) instead"; exit 2; }
	have timeout || { echo "UNKNOWN: timeout not available to bound the capture"; exit 2; }
	echo "# uptime_s=$(up_s) bridge=$BR seconds=$t packets<=$c"
	timeout "$t" tcpdump -l -n -e -i "$BR" -c "$c" -s 342 'udp and (port 67 or port 68)' 2>&1 | cut -c1-200
	echo "# end uptime_s=$(up_s)"
}

[ "$#" -ge 1 ] || usage
case "$1" in
	snapshot) [ "$#" -le 2 ] || usage; LABEL=${2:-}
		case "$LABEL" in *[!A-Za-z0-9._-]*) usage ;; esac
		echo "AX23 DHCP diagnostic snapshot (read-only)"; snapshot
		[ -n "$SIG" ] && exit 1; exit 0 ;;
	watch) [ "$#" -ge 3 ] && [ "$#" -le 4 ] || usage; watch "$2" "$3" "${4:-}" ;;
	events) [ "$#" -eq 2 ] || usage; events "$2" ;;
	pcap) [ "$#" -ge 2 ] && [ "$#" -le 3 ] || usage; pcap "$2" "${3:-40}" ;;
	*) usage ;;
esac
