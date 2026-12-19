#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# EXPERIMENTAL - STRATEGY-B RAM-TEST BUILD PROCEDURE - NOT FLASHABLE - NOT FOR DISTRIBUTION
#
#   AX23_RAMTEST_BUILD_APPROVED=<approval reference> \
#     build-refb-ramtest.sh <core> <ref> <outdir>
#
# Builds ONE artefact: a RAM-test FIT for the Archer AX23 v2 that boots the
# strategy-B Wi-Fi NSS stack from RAM with every NAND partition read-only.
# It refuses to run without AX23_RAMTEST_BUILD_APPROVED: building it needs the
# project owner's explicit approval (RAMBOOT-VALIDATION-DESIGN.md). Run it as
# the build user under the build lock. It never flashes, uploads or publishes.
#
#   core: OpenWrt 98b1185 + this repository's patches, as for the compile
#   ref:  kuncy7/openwrt-nss-edma 13b4ecf
#
# What it does, in order (stops at the first failure):
#   0. refuse if bin/ already holds an installable image (stale output), if the
#      AX23 DTS is not the pinned one, or if a required repo file differs from
#      the core tree (check_build_inputs.py; AX23_RAMTEST_SYNC=1 copies exactly
#      the files in required-sources.txt, keeping the old copy)
#   1. stage strategy B (tools/stage-wifi-nss-ref-b.sh, incl. the .mbn links)
#   2. DTS candidate A into the tree (dts-candidate/make-candidate.sh a);
#      the original AX23 DTS is kept as *.pre-ramtest
#   3. config: compile fragment (Wi-Fi NSS, 12.2/LOW, ECM) + ATH_DEBUG
#      + configs/ramtest-minimal.fragment (no LuCI/uhttpd/PPP/odhcpd),
#      initramfs only: squashfs/ubifs off, so no sysupgrade/factory image;
#      the AX23 v2 recipe's initramfs-factory.ubi ARTIFACT is removed in
#      this tree (ramtest-artifacts.sh prevent; original kept *.pre-ramtest)
#   4. rootfs overlays (files/): /etc/modules.d/ath11k-ahb without a module
#      line, plus /etc/uci-defaults/zz-stage4a-manual to gate NSS startup,
#      suppress its ath11k fallback, and disable all configured radios/APs
#   5. make (initramfs FIT only), then ramtest-artifacts.sh postcheck:
#      refuse if any installable image exists anywhere under bin/
#   6. tools/ramtest/make_ramtest_fit.sh: kernel byte-identical, all NAND
#      partitions read-only, RAM-test marker; validate_ramtest_fit.py
#   7. check-refb-ramtest.py: A (FIT), B (candidate-A DTB), C (rootfs), D (bin);
#      check_build_inputs.py rootfs: the image holds the repo's required files
#      and the staged qca-nss-pbuf init
#   8. copy only the RAM-test FIT + SHA256SUMS + check logs to <outdir>
set -eu

[ -n "${AX23_RAMTEST_BUILD_APPROVED:-}" ] || {
	echo "refused: set AX23_RAMTEST_BUILD_APPROVED to the owner's approval reference" >&2
	exit 64
}
[ $# = 3 ] || { echo "usage: build-refb-ramtest.sh <core> <ref> <outdir>" >&2; exit 64; }
core=$(realpath "$1"); ref=$(realpath "$2"); out=$3
top=$(dirname "$(realpath "$0")")/../..
rb=$top/research/wifi-nss-ref-b
[ "$(id -u)" != 0 ] || { echo "refused: run as the build user, not root" >&2; exit 64; }
test "$(git -C "$core" rev-parse HEAD)" = 98b1185d039344553aaf8270d0661cfad4f0a54d
test "$(git -C "$ref" rev-parse HEAD)" = 13b4ecfdaf944be08f4bc467b88ef5744e155f4d
mkdir -p "$out"; log=$(realpath "$out")/build.log
say() { printf '=== %s %s\n' "$(date -Is)" "$*" | tee -a "$log"; }
say "approval reference: $AX23_RAMTEST_BUILD_APPROVED; research $(git -C "$top" rev-parse HEAD 2>/dev/null || echo unknown)"

say "0. no stale installable image in bin/"
pc=$(sh "$top/tools/ramtest/ramtest-artifacts.sh" precheck "$core/bin" 2>&1) || { printf '%s\n' "$pc" | tee -a "$log"; exit 5; }

say "0b. build inputs: pinned AX23 DTS, repo files == core files"
cbi="python3 -I $top/tools/ramtest/check_build_inputs.py"
gate() { # <what> <command...>: log the output, stop on a non-zero exit
	what=$1; shift
	rc=0; r=$("$@" 2>&1) || rc=$?
	printf '%s\n' "$r" | tee -a "$log"
	[ "$rc" = 0 ] || { say "$what: refusing"; exit 4; }
}
gate "AX23 DTS is not the pinned input" $cbi dts "$core"
# Only an explicit 1 syncs; unset, empty, 0 or anything else compares only.
sync_flag() { case "${AX23_RAMTEST_SYNC-}" in 1) echo --sync ;; esac; }
# shellcheck disable=SC2046  # empty or "--sync": word splitting is the point
gate "core package files differ from the repo (AX23_RAMTEST_SYNC=1 copies them)" $cbi packages "$core" $(sync_flag)

say "1. stage strategy B"
sh "$top/tools/stage-wifi-nss-ref-b.sh" "$core" "$ref" >> "$log" 2>&1

say "2. DTS candidate A"
dts=$core/target/linux/qualcommax/dts
[ -f "$dts/ipq5018-archer-ax23-v2.dts.pre-ramtest" ] || cp "$dts/ipq5018-archer-ax23-v2.dts" "$dts/ipq5018-archer-ax23-v2.dts.pre-ramtest"
# the live DTS is replaced below: keep it if it is not the preserved original (earlier candidate or local edit)
cmp -s "$dts/ipq5018-archer-ax23-v2.dts" "$dts/ipq5018-archer-ax23-v2.dts.pre-ramtest" || \
	cp -n "$dts/ipq5018-archer-ax23-v2.dts" "$dts/ipq5018-archer-ax23-v2.dts.replaced.$(sha256sum "$dts/ipq5018-archer-ax23-v2.dts" | cut -c1-12)"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
sh "$rb/dts-candidate/make-candidate.sh" "$dts/ipq5018-archer-ax23-v2.dts.pre-ramtest" "$ref" "$tmp/cand" a >> "$log" 2>&1
cp "$tmp/cand/ipq5018-qcn6122-wcss-sec.dtsi" "$tmp/cand/ipq5018-archer-ax23-v2.dts" "$dts/"

say "3. config: Wi-Fi NSS + ECM + ATH_DEBUG, initramfs only"
cd "$core"
cat "$top/configs/v081-wifi-nss-compile.fragment" >> .config
for sym in $(sed -n 's/^# \(CONFIG_PACKAGE_[^ ]*\) is not set$/\1/p' "$top/configs/ramtest-minimal.fragment"); do
	sed -i "/^$sym=/d; /^# $sym is not set\$/d" .config
done
grep '^# CONFIG_PACKAGE_.* is not set$' "$top/configs/ramtest-minimal.fragment" >> .config
# ...and every other LuCI/uhttpd package a full seed selects (luci-ssl, luci-app-nss, i18n, ...)
for sym in $(sed -n 's/^\(CONFIG_PACKAGE_\(luci\|uhttpd\)[^=]*\)=[ym]$/\1/p' .config); do
	sed -i "/^$sym=/d" .config
	echo "# $sym is not set" >> .config
done
sed -i -e '/^CONFIG_PACKAGE_ATH_DEBUG[ =]/d' -e '/CONFIG_TARGET_ROOTFS_SQUASHFS[ =]/d' -e '/CONFIG_TARGET_ROOTFS_UBIFS[ =]/d' \
	-e '/CONFIG_TARGET_ROOTFS_INITRAMFS[ =]/d' -e '/CONFIG_TARGET_ROOTFS_EXT4FS[ =]/d' .config
cat >> .config <<'EOF'
CONFIG_PACKAGE_ATH_DEBUG=y
CONFIG_TARGET_ROOTFS_INITRAMFS=y
# CONFIG_TARGET_ROOTFS_SQUASHFS is not set
# CONFIG_TARGET_ROOTFS_UBIFS is not set
# CONFIG_TARGET_ROOTFS_EXT4FS is not set
EOF
make defconfig >> "$log" 2>&1
for want in 'CONFIG_PACKAGE_ATH_DEBUG=y' 'CONFIG_TARGET_ROOTFS_INITRAMFS=y' '# CONFIG_TARGET_ROOTFS_SQUASHFS is not set' \
	'CONFIG_PACKAGE_kmod-qca-nss-ecm=y' 'CONFIG_ATH11K_NSS_SUPPORT=y' 'CONFIG_NSS_FIRMWARE_VERSION_12_2=y' 'CONFIG_NSS_MEM_PROFILE_LOW=y' \
	'CONFIG_PACKAGE_dropbear=y' 'CONFIG_PACKAGE_wpad-basic-mbedtls=y' 'CONFIG_PACKAGE_iw=y' 'CONFIG_PACKAGE_ethtool=y' \
	'CONFIG_PACKAGE_dnsmasq=y' 'CONFIG_PACKAGE_firewall4=y' 'CONFIG_PACKAGE_kmod-ath11k-ahb=y' \
	'CONFIG_PACKAGE_ath11k-firmware-ipq5018-qcn6122=y' 'CONFIG_PACKAGE_nss-tools-dwmac=y' 'CONFIG_KERNEL_DEBUG_FS=y' \
	'# CONFIG_PACKAGE_luci-base is not set' '# CONFIG_PACKAGE_uhttpd is not set'; do
	grep -qxF "$want" .config || { say "config check failed: $want"; exit 3; }
done
if grep -qE '^CONFIG_PACKAGE_(luci|uhttpd)[^=]*=[ym]$' .config; then say "LuCI/uhttpd still selected after defconfig: refusing"; grep -E '^CONFIG_PACKAGE_(luci|uhttpd)[^=]*=[ym]$' .config | tee -a "$log"; exit 3; fi
if grep -qE '^CONFIG_TARGET_ROOTFS_(SQUASHFS|UBIFS|EXT4FS)=y' .config; then say "a rootfs filesystem is enabled: refusing"; exit 3; fi
sh "$top/tools/ramtest/ramtest-artifacts.sh" prevent "$core" >> "$log" 2>&1 || { say "AX23 initramfs-factory.ubi recipe not as expected: refusing"; exit 3; }

say "4. rootfs overlays: manual Stage 4a gate and no ath11k autoload"
mkdir -p files/etc/modules.d files/etc/uci-defaults
printf '%s\n' '# RAM test: load ath11k manually only after M1; use the documented kmodloader module-options directory for debug_mask=0x60 (0x01 oopses in the root-PD notifier unless 999-999-06 is applied)' > files/etc/modules.d/ath11k-ahb
install -m 0644 "$top/tools/ramtest/overlays/stage4a/zz-stage4a-manual" files/etc/uci-defaults/zz-stage4a-manual

say "5. build (initramfs FIT only)"
touch "$tmp/stamp"
make -j"$(nproc)" >> "$log" 2>&1 || make -j1 V=s >> "$log" 2>&1
sh "$top/tools/ramtest/ramtest-artifacts.sh" postcheck bin "$tmp/stamp" >> "$log" 2>&1 || { say "installable image produced or not removable, refusing"; exit 5; }
init=$(find bin/targets/qualcommax/ipq50xx -maxdepth 1 -name '*tplink_archer-ax23-v2-initramfs-uImage.itb' -newer "$tmp/stamp")
[ "$(printf '%s\n' "$init" | grep -c .)" = 1 ] || { say "no single freshly built initramfs FIT: $init"; exit 5; }

say "6. RAM-test FIT"
bash "$top/tools/ramtest/make_ramtest_fit.sh" "$core" "$init" "$tmp/ax23-refb-ramtest.itb" >> "$log" 2>&1

say "7. offline safety gate"
dtc=$(find build_dir -path '*linux-*/scripts/dtc/dtc' -type f | head -1)
ksrc=$(dirname "$(dirname "$(dirname "$dtc")")")
root=$(ls -d build_dir/target-aarch64_cortex-a53_musl/root-qualcommax)
# baseline = today's AX23 (q6v5_mpd) DTB, from the preserved original DTS
mkdir -p "$tmp/base"; cp "$dts/ipq5018-archer-ax23-v2.dts.pre-ramtest" "$tmp/base/ipq5018-archer-ax23-v2.dts"
sh "$rb/dts-candidate/compile-dtb.sh" "$ksrc" "$dts" "$tmp/base/ipq5018-archer-ax23-v2.dts" "$tmp/base/baseline" >> "$log" 2>&1
python3 -I "$top/tools/ramtest/check-refb-ramtest.py" --dtc "$dtc" --orig "$init" --ramtest "$tmp/ax23-refb-ramtest.itb" \
	--rootfs "$root" --bin bin --baseline-dts "$tmp/base/baseline.dts" 2>&1 | tee "$out/check-refb-ramtest.txt" | tail -1
grep -qx 'RESULT: PASS' "$out/check-refb-ramtest.txt" || { say "safety gate failed"; exit 7; }
rc=0; r=$($cbi rootfs "$root" "$core/package/kernel/mac80211/files/qca-nss-pbuf.init" 2>&1) || rc=$?
printf '%s\n' "$r" | tee -a "$log" "$out/check-build-inputs.txt"
[ "$rc" = 0 ] || { say "image lacks the intended repo change: refusing"; exit 7; }

say "8. output"
cp "$tmp/ax23-refb-ramtest.itb" "$out/"
(cd "$out" && sha256sum ax23-refb-ramtest.itb > SHA256SUMS)
say "done: $out/ax23-refb-ramtest.itb (RAM boot only; never flash; do not distribute)"
