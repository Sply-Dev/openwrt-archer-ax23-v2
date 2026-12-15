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
poll_until() { return 0; }
mock_init() {
  case "$scenario" in
    skipped) return 0 ;;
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
