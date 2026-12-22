#!/bin/bash
# Apply the public AX23 port to a disposable OpenWrt checkout.
set -euo pipefail
port=$(realpath "$1")
core=$(realpath "$2")
cd "$core"
test "$(git rev-parse HEAD)" = 98b1185d039344553aaf8270d0661cfad4f0a54d
test -z "$(git status --porcelain --untracked-files=normal)"
cp "$port"/target/linux/qualcommax/dts/*.dts* target/linux/qualcommax/dts/
cp "$port"/target/linux/generic/pending-6.18/*.patch target/linux/generic/pending-6.18/
if [[ -d "$port/target/linux/qualcommax/patches-6.18" ]]; then
	cp "$port"/target/linux/qualcommax/patches-6.18/*.patch target/linux/qualcommax/patches-6.18/
fi
if [[ -d "$port/target/linux/qualcommax/files" ]]; then
	cp -R "$port"/target/linux/qualcommax/files/. target/linux/qualcommax/files/
fi
python3 - "$port" <<'PY'
from pathlib import Path
import sys

target = Path("target/linux/qualcommax/image/ipq50xx.mk")
snippet = Path(sys.argv[1], "target/linux/qualcommax/image/ipq50xx-ax23v2-snippet.mk")
definition = snippet.read_text().split("define Device/tplink_archer-ax23-v2", 1)[1]
source = target.read_text()
marker = "define Device/tplink_archer-ax55-v1"
assert source.count(marker) == 1
target.write_text(source.replace(marker, "define Device/tplink_archer-ax23-v2" + definition + "\n" + marker))
PY

for patch in "$port"/patches/00*.patch; do
	git apply --check --ignore-space-change "$patch"
	git apply --ignore-space-change "$patch"
done

# Userspace boot watchdog: reverts tp_boot_idx if the boot never gets healthy.
if [[ -d "$port/target/linux/qualcommax/ipq50xx/base-files" ]]; then
	mkdir -p target/linux/qualcommax/ipq50xx/base-files
	cp -R "$port"/target/linux/qualcommax/ipq50xx/base-files/. target/linux/qualcommax/ipq50xx/base-files/
fi

if [[ -d "$port/package/ax23-radio" ]]; then
	cp -R "$port/package/ax23-radio" package/
fi
for pkg in package/kernel/qca-dsa-nss package/kernel/qca-dwmac-nss package/kernel/qca8337-nss package/kernel/rtl8367s-nss package/nss; do
	if [[ -d "$port/$pkg" ]]; then
		mkdir -p "$(dirname "$pkg")"
		cp -R "$port/$pkg" "$(dirname "$pkg")/"
	fi
done

# The experimental Wi-Fi NSS path requires fw4 to serialize flowtable changes
# against ECM activation. Pin the exact OpenWrt firewall4 source revision and
# stage the project-local patch only on this research build path.
fw4_mk=package/network/config/firewall4/Makefile
fw4_patch="$port/package/patches/firewall4/100-nss-ecm-flowtable-guard.patch"
grep -Fqx 'PKG_SOURCE_VERSION:=b6e5157527d361f99ad52eaa6da273cb0f2dfd59' "$fw4_mk"
test -s "$fw4_patch"
mkdir -p package/network/config/firewall4/patches
cp "$fw4_patch" package/network/config/firewall4/patches/
