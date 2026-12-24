#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# ax23-boot-watchdog against real kernel ARP: one pair of network namespaces per case, kernel neighbour
# timers at their defaults, watchdog timers shortened. Needs root, iproute2, tc, python3. About 75 s.
#   sudo tests/ax23-watchdog-arp.test.sh [WATCHDOG_SCRIPT]
WD=${1:-$(cd "$(dirname "$0")/.." && pwd)/target/linux/qualcommax/ipq50xx/base-files/usr/libexec/ax23-boot-watchdog}; export LC_ALL=C; P=/usr/sbin:/usr/bin:/sbin:/bin; TOP=$(mktemp -d)
mk() { # NAME [client script run in its namespace, in the background]
	n=$1 D=$TOP/$1; mkdir -p $D/bin; echo true > $D/lan; echo x > $D/env
	ip netns add r$n; ip netns add c$n
	ip link add lan1 netns r$n type veth peer name eth0 netns c$n
	ip -n r$n link add br-lan type bridge; ip -n r$n link set lan1 master br-lan; ip -n r$n addr add 192.168.1.1/24 dev br-lan
	for l in lo lan1 br-lan; do ip -n r$n link set $l up; done
	ip -n c$n addr add 192.168.1.100/24 dev eth0; ip -n c$n link set lo up; ip -n c$n link set eth0 up
	s() { printf '#!/bin/sh\n%s\n' "$2" > $D/bin/$1; chmod +x $D/bin/$1; }
	s ubus "cat $D/lan"; s jsonfilter 'read v; case "$*" in *l3_device*) echo br-lan ;; *) echo "$v" ;; esac'
	s pidof 'exit 0'; s uclient-fetch 'exit 0'; s logger "shift 2; echo \"\$*\" >> $D/log"; s fw_printenv 'echo 1'
	s fw_setenv "echo \"SETENV \$*\" >> $D/log"; s reboot "echo REBOOT >> $D/log; kill -9 \$PPID"; s sync :
	ip netns exec r$n python3 -c 'import socket,time;s=socket.socket();s.bind(("",22));s.listen();time.sleep(200)' & echo $! > $D/pid
}
cl() { ip netns exec c$1 "${@:2}"; }
wd() { # NAME TIMEOUT GRACE STABLE POLL
	D=$TOP/$1; ( ip netns exec r$1 env PATH=$D/bin:$P AX23_WD_REQUIRE_LAN_CLIENT=${REQ-1} AX23_WD_CONFIRM_FILE=$D/c AX23_WD_STATE_FILE=$D/s AX23_WD_FW_ENV_CONFIG=$D/env \
		AX23_WD_TIMEOUT=$2 AX23_WD_GRACE=$3 AX23_WD_STABLE=$4 AX23_WD_POLL=$5 AX23_WD_MIN_MEM_KB=1 sh $WD ) >/dev/null 2>&1
	if [ -e $D/c ]; then r=CONFIRMED; elif grep -q REBOOT $D/log; then r=ROLLED-BACK; else r=NOTHING; fi
	echo "$r" > $D/result; }
noicmp() { cl $1 sh -c 'echo 1 > /proc/sys/net/ipv4/icmp_echo_ignore_all'; }
hello() { cl $1 ping -c1 -W1 192.168.1.1 >/dev/null; }
# What a dead NSS data path looks like: the link stays up, no frame passes in either direction.
kill_lan() { ip netns exec r$1 tc qdisc add dev lan1 root netem loss 100%; cl $1 tc qdisc add dev eth0 root netem loss 100%; }
back() { ip netns exec r$1 tc qdisc del dev lan1 root; cl $1 tc qdisc del dev eth0 root; }

# --- a healthy router must be confirmed
icmp()    { mk $FUNCNAME; noicmp $FUNCNAME; hello $FUNCNAME; wd $FUNCNAME 30 5 5 5; }
static()  { mk $FUNCNAME; noicmp $FUNCNAME; ( sleep 8; hello $FUNCNAME ) & wd $FUNCNAME 40 5 5 5; }
expired() { mk $FUNCNAME; noicmp $FUNCNAME; hello $FUNCNAME; sleep 52; ip -n r$FUNCNAME neigh show dev br-lan > $TOP/$FUNCNAME/before; wd $FUNCNAME 30 5 5 5; }
unplug()  { mk $FUNCNAME; hello $FUNCNAME; ( sleep 3; ip -n c$FUNCNAME link set eth0 down; sleep 25; ip -n c$FUNCNAME link set eth0 up ) & wd $FUNCNAME 60 5 10 5; }
slow()    { mk $FUNCNAME; echo false > $TOP/$FUNCNAME/lan; ( sleep 30; echo true > $TOP/$FUNCNAME/lan; hello $FUNCNAME ) & wd $FUNCNAME 60 5 10 5; }
busy()    { mk $FUNCNAME; ( cl $FUNCNAME ping -i 0.2 -w 40 192.168.1.1 >/dev/null ) & wd $FUNCNAME 30 5 5 5; }
# --- a dead LAN must never be confirmed
dead()    { mk $FUNCNAME; hello $FUNCNAME; sleep 52; kill_lan $FUNCNAME; wd $FUNCNAME 40 5 5 5; }
fresh()   { mk $FUNCNAME; hello $FUNCNAME; sleep 6; hello $FUNCNAME; kill_lan $FUNCNAME; ip -n r$FUNCNAME neigh show dev br-lan > $TOP/$FUNCNAME/before; wd $FUNCNAME 60 5 5 5; }
dies()    { mk $FUNCNAME; hello $FUNCNAME; ( sleep 12; kill_lan $FUNCNAME ) & wd $FUNCNAME 60 5 15 5; }
v6()      { mk $FUNCNAME; cl $FUNCNAME ping -6 -c3 -i 2 ff02::1%eth0 >/dev/null 2>&1; a=$(ip -n c$FUNCNAME -6 -o addr show dev eth0 scope link | awk '{print $4}' | cut -d/ -f1); hello $FUNCNAME; ip netns exec r$FUNCNAME ping -6 -c7 $a%br-lan >/dev/null 2>&1; kill_lan $FUNCNAME; ip -n r$FUNCNAME neigh show dev br-lan > $TOP/$FUNCNAME/before; wd $FUNCNAME 60 5 5 5; }
# --- limits
idle()    { mk $FUNCNAME; wd $FUNCNAME 30 5 5 5; }
off()     { mk $FUNCNAME; REQ=0 wd $FUNCNAME 30 5 5 5; }

rc=0
for c in icmp static expired unplug slow busy dead fresh dies v6 idle off; do $c & done 2>/dev/null
wait $(jobs -p) 2>/dev/null
chk() { got=$(cat $TOP/$1/result); [ "$got" = "$2" ] && s=ok || { s=WRONG; rc=1; }; printf '%-6s %-12s want %-12s %s%s\n' "$s" "$got" "$2" "$3" "$([ -s $TOP/$1/before ] && echo " [entry before: $(sed 's/ lladdr [^ ]*//' $TOP/$1/before | awk '{print $NF}' | sort | uniq -c | tr -s ' \n' ' ')]")"; tail -1 $TOP/$1/log | sed 's/^/         /'; }
chk icmp CONFIRMED "client blocks ping"
chk static CONFIRMED "static IP client, first packet to the router 8 s after start"
chk expired CONFIRMED "neighbour entry expired before the first check"
chk unplug CONFIRMED "client unplugged for 25 s, then back"
chk slow CONFIRMED "LAN interface up only after 30 s"
chk busy CONFIRMED "client talks to the router all the time"
chk dead ROLLED-BACK "LAN dead, old entry STALE"
chk fresh ROLLED-BACK "LAN died just before the watchdog looks, entry still REACHABLE"
chk dies ROLLED-BACK "LAN dies between the first check and the confirmation"
chk v6 ROLLED-BACK "LAN dead, IPv6 entry still REACHABLE"
chk idle ROLLED-BACK "LIMIT: client connected but it never sent the router a packet"
chk off CONFIRMED "client check switched off, no client"
for n in icmp static expired unplug slow busy dead fresh dies v6 idle off; do kill $(cat $TOP/$n/pid) 2>/dev/null; ip netns del r$n; ip netns del c$n; done 2>/dev/null; rm -rf $TOP; exit $rc
