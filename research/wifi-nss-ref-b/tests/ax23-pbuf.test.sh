#!/bin/sh
# PBUF_INIT_REF is the pristine mac80211 init from 13b4ecf.
set -eu
base=$(cd "$(dirname "$0")/.." && pwd)
up="$base/../../package/nss/nss-tools/files/nss-dwmac-up"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
mkdir files
cp "${PBUF_INIT_REF:?}" files/qca-nss-pbuf.init
echo "5e3721c7061876a4f994a5feda07038728078311d2b78a3f1b31ba823d6e2d4e  files/qca-nss-pbuf.init" | sha256sum -c -
for patchfile in "$base"/files-patches/0001-* "$base"/files-patches/0002-ax23-pbuf.patch; do
  /usr/bin/patch -F0 -p1 < "$patchfile"
done
sed -n '/^ax23_pools() {/,/^}/p' files/qca-nss-pbuf.init | sed 's@dir=/proc/sys/dev/nss/n2hcfg@dir=.@' > pools
sed -n '/^pbuf_tune() {/,/^}/p' "$up" | sed 's@/etc/init.d/qca-nss-pbuf@mock_init@' > tune
. ./pools
. ./tune
WIFI_BOARD=tplink,archer-ax23-v2
poll_until() { return 0; }
# pbuf_tune tests the init with -x; the call itself goes to the function below.
: > mock_init; chmod +x mock_init
mock_init() {
  case "$scenario" in
    skipped) return 0 ;;
    missing) return 127 ;;
    late_failure) echo 'AX23-pbuf: writes-complete wifi=unchanged'; return 1 ;;
    *) ax23_pools ;;
  esac
}
# Emulate kernel alignment and injected write failures, even with matching reads.
cat() {
  if [ "$#" -gt 0 ]; then command cat "$@"; return; fi
  read -r value
  echo "$value" >> requests
  case "$scenario:$value" in
    rejected:800000|nack:16336|timeout:16336) return 1 ;;
    partial:800000) echo 4096 ;;
    *:800000) echo 802816 ;;
    *:16336) echo 16336 ;;
    *) exit 1 ;;
  esac
}
for scenario in normal reused rejected partial nack timeout invalid stale skipped late_failure; do
  : > requests
  echo 0 > n2h_wifi_pool_buf
  echo 16336 > n2h_high_water_core0
  echo 802816 > extra_pbuf_core0
  case "$scenario" in
    normal|rejected|partial) echo 0 > extra_pbuf_core0 ;;
    invalid) echo 32 > n2h_wifi_pool_buf ;;
    stale) echo 800000 > extra_pbuf_core0 ;;
  esac
  PBUF_TUNED=0
  pbuf_tune
  case "$scenario" in
    normal|reused) test "$PBUF_TUNED" = 1
      test "$(grep -cx 16336 requests)" = 2 ;;
    *) test "$PBUF_TUNED" = 0 ;;
  esac
  test "$(command cat n2h_wifi_pool_buf)" = "$([ "$scenario" = invalid ] && echo 32 || echo 0)"
  echo "PASS $scenario"
done

# Wired-only AX23 (wifi_offload=0): nss-dwmac-up's pbuf_tune still runs this
# init, and the pools must be sized whatever the ath11k offload state; other
# boards keep the reference behaviour (no ath11k offload, no pools).
sed -n '/^apply_nss_config() {/,/^}/p' files/qca-nss-pbuf.init |
  sed -e "s@/sys/module/ath11k/parameters/nss_offload@$tmp/nss_offload@g" \
      -e "s@/proc/sys/dev/nss/rps@$tmp/rps@g" > apply
. ./apply
NAME=qca-nss-pbuf
logger() { :; }
sysctl() { :; }
uci() { return 1; }
config_load() { :; }
config_get() { eval "$1=\${4:-}"; }
config_get_bool() { eval "$1=\${4:-0}"; }
uci_get() { echo auto; }
soc_is_ipq5018() { return 0; }
set_n2h_queue_limit() { :; }
set_pcp_high_fraction() { :; }
ax23_pools() { echo pools >> calls; echo 'AX23-pbuf: writes-complete wifi=unchanged'; }
apply_sysctl() { echo apply_sysctl >> calls; }
board_name() { echo "$test_board"; }
awk() { echo 182176; }  # MemTotal in kB of the AX23 (256 MiB profile)
for case in ax23:missing:nss ax23:0:nss ax23:1:nss ax23:missing:nonss other:missing:nss other:0:nss; do
  test_board=${case%%:*}; rest=${case#*:}; param=${rest%%:*}; nss=${rest#*:}
  [ "$test_board" = ax23 ] && test_board=tplink,archer-ax23-v2 || test_board=xiaomi,ax3000t
  rm -f nss_offload calls; rm -rf rps
  [ "$param" = missing ] || echo "$param" > nss_offload
  [ "$nss" = nss ] && mkdir rps
  rc=0; ( apply_nss_config ) > out || rc=$?
  case "$case" in
    ax23:missing:nss|ax23:0:nss|ax23:1:nss) test "$rc" = 0; test "$(command cat calls)" = pools; grep -qx 'AX23-pbuf: writes-complete wifi=unchanged' out ;;
    *) test "$rc" = 1; test ! -e calls ;;
  esac
  echo "PASS wired $case"
done

# Single owner: on the AX23 the boot-time call never touches the pools, even
# with the core already up. start() (what nss-dwmac-up calls) still does.
sed -n '/^boot() {/,/^}/p' files/qca-nss-pbuf.init |
  sed "s@/usr/sbin/nss-dwmac-up@$tmp/dwmac-up@g" > boot
. ./boot
set_scaling_governor() { echo governor >> calls; }
set_scaling_max_freq() { :; }
set_stats_disable() { :; }
start() { echo start >> calls; }
for case in ax23:dwmac:governor other:dwmac:start ax23:none:start; do
  test_board=${case%%:*}; rest=${case#*:}
  [ "$test_board" = ax23 ] && test_board=tplink,archer-ax23-v2 || test_board=xiaomi,ax3000t
  rm -f calls dwmac-up
  if [ "${rest%:*}" = dwmac ]; then : > dwmac-up; chmod +x dwmac-up; fi
  boot > out
  test "$(command cat calls)" = "${rest#*:}"
  ! grep -q 'AX23-pbuf: writes-complete' out
  echo "PASS boot $case"
done

# nss-dwmac-up's readiness checks: nss_core_ready (pbuf) and fw_started
# (takeover), both through the one anchored glue_started match.
{ sed -n '/^nss_core_ready() {/,/^}/p' "$up"; grep '^glue_started() {' "$up"; grep '^fw_started() {' "$up"; } |
  sed "s@/sys/kernel/debug/qca-nss-drv/stats/n2h@$tmp/n2h@g" > ready
test "$(grep -c '^glue_started() {\|^fw_started() {' ready)" = 2
. ./ready
GLUE_STATUS=$tmp/glue
# The driver prints "phys_if <n>: <state> dev=..." (dwmac_nss_status_show), so
# a started port is always followed by a space. Absent status = glue not
# loaded = no evidence of a started port: fail closed.
write_glue() { # <state>: a status file for that case
  echo "phys_if 1: $1 dev=eth0 fw_link=up" > glue
  case "$1" in
    missing-debugfs) rm -f n2h glue ;;
    no-status) rm -f glue ;;
    no-index) echo 'phys_if : started dev=eth0 fw_link=up' > glue ;;
    bad-index) echo 'phys_if x: started dev=eth0 fw_link=up' > glue ;;
    dev-named-started) echo 'phys_if 1: idle dev=started (not in fw_mask)' > glue ;;
    first-idle-second-started) printf 'fw_mask: 0x2\nphys_if 0: idle dev=wan (not in fw_mask)\nphys_if 1: started dev=eth0 fw_link=up\n' > glue ;;
    started-eol) echo 'phys_if 1: started' > glue ;;
  esac
}
for case in ax23:missing-debugfs:1 ax23:no-status:1 ax23:idle:1 ax23:armed:1 ax23:overridden:1 ax23:startedness:1 ax23:dev-named-started:1 ax23:no-index:1 ax23:bad-index:1 ax23:first-idle-second-started:0 ax23:started:0 ax23:started-eol:0 other:idle:0; do
  WIFI_BOARD=${case%%:*}; rest=${case#*:}; state=${rest%:*}
  [ "$WIFI_BOARD" = ax23 ] && WIFI_BOARD=tplink,archer-ax23-v2
  : > n2h
  write_glue "$state"
  # Only zero / non-zero matters (grep returns 2 for an unreadable file).
  rc=0; nss_core_ready || rc=1
  test "$rc" = "${rest#*:}"
  echo "PASS ready $case"
done

# fw_started gates the takeover on every board that runs the script, and polls
# the status alone (no n2h file): same token, same cases, no board test.
for case in no-status:1 idle:1 armed:1 overridden:1 startedness:1 dev-named-started:1 no-index:1 bad-index:1 first-idle-second-started:0 started:0 started-eol:0; do
  state=${case%:*}
  write_glue "$state"
  rm -f n2h
  rc=0; fw_started || rc=1
  test "$rc" = "${case#*:}"
  echo "PASS fw_started $case"
done

# The real pool writer again (the wired cases above replaced it with a stub).
. ./pools
WIFI_BOARD=tplink,archer-ax23-v2
rm -f n2h glue
poll_until() { shift; "$@"; }
sed -n '/^if \[ "\$WIFI_BOARD" = tplink,archer-ax23-v2 \] && \[ "\$PBUF_TUNED" != 1 \]; then$/,/^fi$/p' "$up" > degraded
test -s degraded
reset_pools() {
  : > requests; : > log; PBUF_TUNED=0
  echo 0 > n2h_wifi_pool_buf; echo 0 > extra_pbuf_core0; echo 0 > n2h_high_water_core0
}
logger() { echo "$*" >> log; }

# Never ready (or no debugfs): no write, visible degraded state.
reset_pools; scenario=normal
{ pbuf_tune; . ./degraded; } > out
test "$PBUF_TUNED" = 0
test ! -s requests
grep -q 'NSS core not ready' out
grep -q 'AX23-pbuf: degraded' out
grep -q 'daemon.err' log
echo "PASS never ready is degraded"

: > n2h; echo 'phys_if 1: started dev=eth0' > glue

# No init in the image: informational when wired-only, degraded with Wi-Fi offload.
rm mock_init
for offload in 0 1; do
  reset_pools; scenario=missing; PBUF_NO_INIT=0; WIFI_OFFLOAD=$offload
  { pbuf_tune; . ./degraded; } > out 2>/dev/null
  test "$PBUF_TUNED" = 0
  test ! -s requests
  if [ "$offload" = 0 ]; then
    grep -q 'no pbuf init in this image' out
    grep -q 'daemon.info' log
    ! grep -q 'degraded\|WARN' out
  else
    grep -q 'AX23-pbuf: degraded' out
    grep -q 'daemon.err' log
  fi
  echo "PASS missing init offload=$offload"
done
: > mock_init; chmod +x mock_init; PBUF_NO_INIT=0; WIFI_OFFLOAD=0

# Failed write, then the later call succeeds: one allocation in total.
reset_pools; scenario=nack; pbuf_tune > out; test "$PBUF_TUNED" = 0
scenario=normal; pbuf_tune > out; test "$PBUF_TUNED" = 1
test "$(grep -cx 800000 requests)" = 1
. ./degraded > out; test ! -s out
echo "PASS retry after failed write allocates once"

# A confirmed call is not repeated.
: > requests; pbuf_tune > out; test ! -s requests
echo "PASS repeated call"

# A sizing that returns 0 without the marker is reported, not accepted.
reset_pools; scenario=skipped; pbuf_tune > out; test "$PBUF_TUNED" = 0
grep -q 'without confirmation' out
echo "PASS no marker is reported"

# Failed read.
reset_pools; rm -f extra_pbuf_core0; scenario=normal
rc=0; ax23_pools > out 2>/dev/null || rc=$?
test "$rc" != 0; test ! -s requests
! grep -q 'writes-complete' out
echo "PASS failed read"

# Early manual start: the driver refuses, the readback stays 0, no success line.
reset_pools; scenario=partial
cat() {
  if [ "$#" -gt 0 ]; then command cat "$@"; return; fi
  read -r value; return 1
}
rc=0; ( apply_nss_config ) > out 2>/dev/null || rc=$?
test "$rc" = 1
! grep -q 'writes-complete' out
grep -q 'AX23-pbuf: error' log
echo "PASS early start fails visibly"

# Both AX23 branches depend on WIFI_BOARD: it must be assigned, at top level,
# before anything can call pbuf_tune.
board_line=$(grep -n '^WIFI_BOARD=' "$up" | cut -d: -f1)
tune_line=$(grep -nE '^[[:space:]]*pbuf_tune$' "$up" | head -1 | cut -d: -f1)
load_line=$(grep -nE '^[[:space:]]*wifi_load_now ' "$up" | head -1 | cut -d: -f1)
test "$board_line" -lt "$tune_line"
test "$board_line" -lt "$load_line"
echo "PASS board is set before pbuf_tune"
