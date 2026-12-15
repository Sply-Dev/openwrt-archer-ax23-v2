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
