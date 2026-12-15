#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# EXPERIMENTAL - TARGET COMPILED ONLY - NOT BOOT TESTED - NOT FLASHABLE
# Strategy B (experimental, compile/research only): stage the pinned kuncy7
# Wi-Fi NSS ath11k stack on an AX23 OpenWrt tree, plus the AX23 ports.
#
#   stage-wifi-nss-ref-b.sh <core> <ref>
#     core: OpenWrt 98b1185 with this repository's patches/ applied
#     ref:  kuncy7/openwrt-nss-edma 13b4ecf (pinned reference)
#
# Never used by the non-NSS or wired-NSS AX23 images. This staging script
# does not itself stage the AX23 DTS or a complete bootable profile. The
# candidate DTS advertises the Wi-Fi NSS capabilities, but QSEE/Q6 user-PD,
# firmware ABI, data-path ownership and radio recovery remain unverified on
# AX23 hardware. This is compile/research work, not a working Wi-Fi NSS image.
# See research/wifi-nss-ref-b/README.md.
set -eu

core=$(realpath "$1")
ref=$(realpath "$2")
here=$(dirname "$(realpath "$0")")/../research/wifi-nss-ref-b

test "$(git -C "$core" rev-parse HEAD)" = 98b1185d039344553aaf8270d0661cfad4f0a54d
test "$(git -C "$ref" rev-parse HEAD)" = 13b4ecfdaf944be08f4bc467b88ef5744e155f4d

# Wi-Fi NSS/ECM requires fw4 to serialize flowtable changes against owner
# activation. Stage the project-local patch here as well as in prepare-openwrt,
# and fail if this OpenWrt base does not contain the exact audited fw4 source.
repo_root=$(realpath "$here/../..")
fw4_mk="$core/package/network/config/firewall4/Makefile"
fw4_patch="$repo_root/package/patches/firewall4/100-nss-ecm-flowtable-guard.patch"
grep -Fqx 'PKG_SOURCE_VERSION:=b6e5157527d361f99ad52eaa6da273cb0f2dfd59' "$fw4_mk"
test -s "$fw4_patch"
mkdir -p "$core/package/network/config/firewall4/patches"
cp "$fw4_patch" "$core/package/network/config/firewall4/patches/"

dst="$core/package/kernel/mac80211"
src="$ref/package/kernel/mac80211"
test -d "$dst/patches/ath11k" && test -f "$src/Makefile"
# Idempotent: every staged directory and kernel patch is replaced whole.
rm -f "$core"/target/linux/qualcommax/patches-6.18/0999-wifinss-ref-*.patch

# 1. mac80211: the reference package as one coherent unit (Makefile, ath.mk
#    and every patch directory), not a patch-by-patch merge into AX23 ath11k.
cp "$src/Makefile" "$dst/Makefile"
cp "$src/ath.mk" "$dst/ath.mk"
# files/: qca-nss-pbuf init + uci, nss_diag, pbuf governor defaults, which
# the reference kmod-ath11k packages under NSS. Runtime behaviour (it may
# start qca-nss-ecm and set NSS sysctls) must be reviewed before any image.
rm -rf "$dst/files"
cp -R "$src/files" "$dst/files"
# ...with one AX23 correction: nss-dwmac-up, not this init, starts ECM
# (tests: research/wifi-nss-ref-b/tests/pbuf-ecm-owner.test.py).
echo "5e3721c7061876a4f994a5feda07038728078311d2b78a3f1b31ba823d6e2d4e  $dst/files/qca-nss-pbuf.init" | sha256sum -c -
patch -p1 -d "$dst" --no-backup-if-mismatch < "$here/files-patches/0001-qca-nss-pbuf-leave-ecm-to-nss-dwmac-up.patch"
patch -p1 -d "$dst" --no-backup-if-mismatch < "$here/files-patches/0002-ax23-pbuf.patch"
for d in build subsys ath ath11k nss nss-extra; do
	rm -rf "$dst/patches/$d"
	cp -R "$src/patches/$d" "$dst/patches/$d"
done

# 2. subsys/007 (DEV_PATH_IEEE80211) pairs with kernel backports 706-01..03,
#    which the AX23 6.18.55 kernel does not carry. That kernel still has the
#    flowtable fallback that 706-03 removes, so mac80211's existing
#    .ndo_fill_forward_path keeps working without 007. Drop it instead of
#    backporting three netfilter/core changes that touch other drivers.
echo "9700615fff91fa75d2b1b4dc2b61677a793361cd1d173f716020d1d4070f9a7d  $dst/patches/subsys/007-netfilter-flowtable-restore-ieee80211-forward-path.patch" | sha256sum -c -
rm "$dst/patches/subsys/007-netfilter-flowtable-restore-ieee80211-forward-path.patch"

# 3. AX23 ports, regenerated against the fully patched reference ath11k;
#    they sort after nss-extra/ath11k/999-998 and apply last.
cp "$here"/ath11k-ports/999-999-*.patch "$dst/patches/nss-extra/ath11k/"

# 3b. AX23 qca-nss-drv ports; 0999-* sorts after the pinned feed's patches.
#     The feed must be the pinned checkout inside this tree, never a linked
#     source directory shared with other trees.
nd="$core/feeds/nss/qca-nss-drv"
test ! -L "$core/feeds/nss"
test "$(git -C "$core/feeds/nss" rev-parse HEAD)" = dfbcb50228166ce3d4a4b30ca9716ee48c5f97ab
cp "$here"/nss-drv-ports/0999-*.patch "$nd/patches/"

# 4. Kernel: reference remoteproc/SCM/DT patches the ath11k user-PD model
#    needs. Named to apply after every AX23 qualcommax patch, which is the
#    order they were verified in (dry run against the fully patched tree).
kp="$core/target/linux/qualcommax/patches-6.18"
rk="$ref/target/linux/qualcommax/patches-6.18"
while read -r sum name; do
	echo "$sum  $rk/$name" | sha256sum -c -
	cp "$rk/$name" "$kp/0999-wifinss-ref-$name"
done <<'EOF'
79dd6cda758cf361f031a5c137058322f4857c266e01e94247a384f4ede01cb2 0192-firmware-qcom-scm-add-support-for-setting-internal-wifi-power-mode.patch
bfc7f6eae03960d961c6f38b761dd7d09160ee5cd525ae11f6dac7d9f675be59 0813-remoteproc-qcom_q6v5_wcss_sec-support-passing-v1-boo.patch
c9e40764d7b014e623b59a6924990586a534ef90ca88abdd3d1ba76e5ec02872 0819-remoteproc-qcom-wcss-sec-don-t-hold-recovery-for-a-coredump.patch
e0d23b54915875b39257d3ff226b0278de45953ea18f1cf0f029ba847fc4d94d 0908-arm64-dts-qcom-ipq5018-ack-SMP2P-restarts-of-the-WCSS.patch
EOF

# 5. Firmware package: the .mbn names the wcss-sec root PD (q6_fw.mbn) and
#    the ath11k_ahb M3 loader (m3_fw.mbn) request, as relative links to the
#    .mdt headers (files-patches/0002). Applied to the pristine Makefile only;
#    an already-patched Makefile is left as it is, anything else stops here.
fwmk="$core/package/firmware/ath11k-firmware/Makefile"
case "$(sha256sum "$fwmk" | cut -d' ' -f1)" in
699464f4448b4f68a34f78713f236d08d5d58f440b24dd6f4178d7aeac27acac)
	patch -p1 -d "$core" --no-backup-if-mismatch < "$here/files-patches/0002-ath11k-firmware-ipq5018-qcn6122-mbn-links.patch" ;;
83cb4c2cdc15c21cb3e423ed613600edc823eaab028e6112e3f4bac60f0b214d) ;;
*) echo "unexpected $fwmk: not patched" >&2; exit 1 ;;
esac
echo "83cb4c2cdc15c21cb3e423ed613600edc823eaab028e6112e3f4bac60f0b214d  $fwmk" | sha256sum -c -

# 6. The switch re-arm modules nss-tools-dwmac depends on for ipq50xx
#    (+kmod-qca8337-nss, +kmod-rtl8367s-nss). Neither the port, core 98b1185
#    nor any feed has them; without them OpenWrt only warns that the
#    dependency "does not exist" and builds nss-tools-dwmac without them.
#    Exactly these two directories, from the pinned ref commit (git tree
#    hashes checked, exported from HEAD, not from the worktree).
for p in qca8337-nss:02a7d49d825d75603caafa50bf80ddd2fc10bb2e rtl8367s-nss:73eb176c58df2595341c6a68bcfb4f045200addc; do
	name=${p%%:*}
	test "$(git -C "$ref" rev-parse "HEAD:package/kernel/$name")" = "${p#*:}"
	rm -rf "$core/package/kernel/$name"
	git -C "$ref" archive HEAD "package/kernel/$name" | tar -x -C "$core"
done

printf '%s\n' 'Staged strategy-B Wi-Fi NSS research source (compile only).'
printf '%s\n' 'No complete AX23 Wi-Fi NSS boot profile or hardware validation is implied.'
