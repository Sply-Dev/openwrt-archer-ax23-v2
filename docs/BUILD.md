# Build instructions

These instructions describe how to reproduce the OpenWrt build for the TP-Link Archer AX23 v2. See `TESTING.md` for the current hardware-validation status. The port has been validated on physical hardware through v0.7-4 + PR #7 on `main` and v0.8-beta / v0.8-1-beta wired NSS on this `nss` branch, including persistent NAND installation (`squashfs-factory.ubi`), dual-radio Wi-Fi 6, and native A/B `sysupgrade` via LuCI.

## Prerequisites

Tested on Debian 13 (trixie) with GCC 14.2.0 and GNU Make 4.4.1. OpenWrt's own build requirements apply; see the [official OpenWrt build documentation](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem) for the full dependency list for your distribution.

Packages confirmed present in the environment used for the build:

```sh
build-essential gawk libncurses-dev python3 python3-dev unzip zlib1g-dev
```

**Disk space:** budget at least 25-30 GB free for a single target build (source tree, toolchain, and build artifacts).

**Time:** on a 2-core machine, a from-scratch build of this target takes on the order of hours. An incremental rebuild after a small change (e.g. editing the DTS) took around 18 minutes in the environment used for testing. Your mileage will vary heavily with core count.

## 1. Get an OpenWrt source tree

```sh
git clone https://github.com/openwrt/openwrt.git
cd openwrt
git checkout 98b1185d039344553aaf8270d0661cfad4f0a54d
```

### Base revision and reproducibility

- **Development base revision:** This port was developed against upstream OpenWrt commit [`98b1185d039344553aaf8270d0661cfad4f0a54d`](https://github.com/openwrt/openwrt/commit/98b1185d039344553aaf8270d0661cfad4f0a54d) ("mt76: update to Git HEAD (2026-10-08)", author Felix Fietkau), identified as the upstream parent of the development checkpoint (`b2ab51c08c`).
- Checking out this revision aligns the subtarget (`target/linux/qualcommax/ipq50xx`), kernel patches (`target/linux/generic/pending-6.18`), and build scripts with the development state against which this port was prepared.
- **Reproducibility note:** Pinning the upstream commit eliminates core source-tree divergence, but an end-to-end clean-room build from a fresh clone following only this guide has not yet been independently re-run. Host toolchain versions, feed package snapshots, and `.config` selections can introduce build-time differences.

## 2. Apply this port's files and patches

### Recommended: one-step preparation with `tools/prepare-openwrt.sh`

On the `nss` branch, the simplest and least error-prone way to stage the entire port (DTS + `ipq5018-nss.dtsi`, all `777-*` and wired NSS kernel patches, qualcommax helpers, `ipq50xx.mk` device block, all `patches/00*.patch` files, `package/ax23-radio`, and the in-tree NSS packages) onto a clean OpenWrt checkout at `98b1185d039344553aaf8270d0661cfad4f0a54d` is:

```sh
bash /path/to/ax23v2-public/tools/prepare-openwrt.sh /path/to/ax23v2-public /path/to/openwrt
```

> [!IMPORTANT]
> Run `prepare-openwrt.sh` with `bash`, not `sh` (it uses `set -euo pipefail` and `[[ ... ]]`). After running it, skip straight to **Wired NSS feed and local firmware** and **Supplying local `board-2.bin` files** in Section 6, then continue with Section 3.

### Manual application (if not using `prepare-openwrt.sh`)

Copy the device trees (both `ipq5018-archer-ax23-v2.dts` and `ipq5018-nss.dtsi`, which the DTS includes on this branch):

```sh
cp /path/to/ax23v2-public/target/linux/qualcommax/dts/*.dts* \
   target/linux/qualcommax/dts/
```

Copy all generic kernel patches (`777-01` through `777-10` for the Realtek RTL8365MB DSA driver, plus the 9 wired NSS/DSA/stmmac patches), the 19 qualcommax NSS patches, and the qualcommax helper files:

```sh
cp /path/to/ax23v2-public/target/linux/generic/pending-6.18/*.patch \
   target/linux/generic/pending-6.18/
cp /path/to/ax23v2-public/target/linux/qualcommax/patches-6.18/*.patch \
   target/linux/qualcommax/patches-6.18/
cp -R /path/to/ax23v2-public/target/linux/qualcommax/files/. \
   target/linux/qualcommax/files/
```

The `777-01` through `777-10` series is the **net-next v7** Realtek RTL8365MB patch set (chip-family infrastructure, RTL8367S-VB support, family-D speed/RGMII/VLAN/SDS13 PCS, SerDes re-latching, and L2 LUT access). The patches must be applied to the upstream revision specified in Section 1. In this project, the pre-v7 and v7 labels refer to the same series used for the documented builds; v9 and v10 have not been incorporated or tested here.

Copy the in-tree packages (`ax23-radio` and the wired NSS packages):

```sh
cp -R /path/to/ax23v2-public/package/ax23-radio package/
mkdir -p package/kernel
cp -R /path/to/ax23v2-public/package/kernel/{qca-dsa-nss,qca-dwmac-nss,qca8337-nss,rtl8367s-nss} package/kernel/
cp -R /path/to/ax23v2-public/package/nss package/
```

### Add the device definition

The device definition block is provided in:

`target/linux/qualcommax/image/ipq50xx-ax23v2-snippet.mk`

Paste its contents into the upstream `target/linux/qualcommax/image/ipq50xx.mk`, immediately after the `mercusys_mr80x-v2` device block and before `tplink_archer-ax55-v1`.

These neighboring device definitions are reference points; search for them by name if their positions have changed.

### Apply the local patch stack (`patches/00*.patch`)

After inserting the `ipq50xx.mk` device block above, apply all local patches (`0001`-`0004`, `0006`-`0017`, `0019`-`0028`; slots `0005` and `0018` were superseded and removed) from the OpenWrt source root:

```sh
for p in /path/to/ax23v2-public/patches/00*.patch; do
    git apply --check --ignore-space-change "$p" && git apply --ignore-space-change "$p"
done
```

> [!IMPORTANT]
> Ensure that patch tools or manual edits do not leave `.orig` or backup files in `target/linux/qualcommax/ipq50xx/base-files/lib/preinit/`. OpenWrt's preinit loader sources all files in `/lib/preinit/*` alphabetically, and leftover `.orig` files will silently redefine functions and override the intended board definitions.

Key patches in the stack:
- `0001`: extracts 2.4 GHz (`0x1000`) and 5 GHz (`0x26800`) caldata from `0:ART` and patches factory MACs (`label_mac - 1` / `- 2`) without calling `ath11k_remove_regdomain`.
- `0002`: groups `lan1`-`lan4` as LAN (`br-lan`) and `wan` as WAN.
- `0003` / `0004`: mounts `tp_data` (`/dev/mtd13`) read-only at `/tmp/tp_data` in preinit and reads the 6-byte binary factory MAC from `/tmp/tp_data/default-mac` (`lan` = base, `wan` = base + 1).
- `0006`-`0017`: UNIPHY PCS preconfig (`0006`), low-memory `ath11k` rings and cleanup (`0007`-`0011`, `0013`), Q6 multi-PD crash recovery (`0012`), `caldata.sh` default target fix (`0014`), local `board-2.bin` package (`0015`), `hostapd.uc` `'00'` country guard (`0016`), and `uboot-envtools` `0:APPSBLENV` mapping (`0017`).
- `0019`-`0028`: summarized in Section 6 below.

See `docs/DEVICE-TREE.md` for the reasoning behind the device tree and switch configuration.

## 3. Configure the build

```sh
make defconfig
```

Then select the device profile using `menuconfig`:

```sh
make menuconfig
```

Select:

```text
Target System: Qualcomm Atheros QCA/QCN/IPQ/OCTEON...
Subtarget: IPQ50xx based boards
Target Profile: TP-Link Archer AX23 v2
```

Alternatively, set the profile directly in `.config`:

```text
CONFIG_TARGET_qualcommax_ipq50xx_DEVICE_tplink_archer-ax23-v2=y
```

Then run `make defconfig` again to resolve dependent options.

For an initramfs image intended for non-persistent testing, also enable:

```text
CONFIG_TARGET_ROOTFS_INITRAMFS=y
```

**Hardware validation through v0.5 was conducted using the initramfs image booted from RAM; from v0.6 through v0.8-1-beta, validation also covers persistent NAND installation (`squashfs-factory.ubi`) and native A/B `sysupgrade` (`squashfs-sysupgrade.bin`).** See `TESTING.md` and `RFC.md` for full test results and installation procedures.

## 4. Build

```sh
make -j"$(nproc)"
```

For a first build, consider:

```sh
make -j1 V=s
```

Alternatively, re-run with `V=s` after a failure. A serial build makes it easier to identify which package failed.

## 5. Output

Successful builds produce artifacts under:

`bin/targets/qualcommax/ipq50xx/`

```text
openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi
openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb
openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi
openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin
openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2.manifest
```

### Flashing and upgrade notes

- **First-time testing:** Start with a RAM-only TFTP boot (`initramfs-uImage.itb`) if you have UART access and want to verify behavior without touching NAND.
- **Persistent NAND installation (`squashfs-factory.ubi`):** Validated on physical hardware by flashing the inactive slot (`mtd11` or `mtd12`) with `ubiformat` and switching `tp_boot_idx` via `fw_setenv`. Keep a backup of the stock TP-Link firmware image on hand; TP-Link's stock HTTP recovery works from OpenWrt if you ever need to restore factory firmware.
- **Upgrades from `v0.7` onward (`squashfs-sysupgrade.bin`):** Native A/B `sysupgrade` (via LuCI or CLI) is supported via patch `0021` (`platform.sh`). It flashes the inactive slot and only flips `tp_boot_idx` after flashing succeeds, leaving the previous slot as fallback. Do **not** run `sysupgrade` from builds older than `v0.7` (they lack the `tplink,archer-ax23-v2` case in `platform.sh`).

Read [`TESTING.md`](TESTING.md) and [`RFC.md`](RFC.md) before flashing to NAND.

## Known build-time caveats

- **Leftover patch files in preinit:** As noted above, never leave `.orig` or backup files in `base-files/lib/preinit/` as the OpenWrt preinit sequence will blindly source them.
- **Built-in vs. modular `rtl8365mb`:** In the tested wired NSS configuration (`v0.8-beta` / `v0.8-1-beta`), `CONFIG_NET_DSA_REALTEK_RTL8365MB=y` is built into the kernel. Selecting `kmod-dsa-rtl8365mb` as a package turns it into a loadable module (`42-dsa-rtl8365mb`, synchronous boot autoload); both family C (`RTL8367S`) and family D (`RTL8367S-VB`) are hardware-validated under `777-01` through `777-10`.
- `CONFIG_SERIAL_AMBA_PL011` / `_CONSOLE` were enabled in `target/linux/qualcommax/config-6.18` specifically to allow booting the initramfs image under QEMU's `virt` machine for userspace-level smoke testing. **This does not exercise the IPQ5018 SoC, RTL8367 switch, NAND, or either radio.** A QEMU boot only demonstrates that the initramfs userspace itself is not broken. See `TESTING.md`.
- **Board data is locally supplied:** Proprietary `board-2.bin` payloads and `NSS.FW.12.2-156-MP.R` are not stored in this repository. Without local `board-2.bin` files, `ath11k` fails QMI board-file fetch with `-12`. See Section 6 below and `docs/KNOWN-ISSUES.md`, Section 2.

## 6. Patches `0019`-`0028`, NSS feed, local `board-2.bin`, and host checks

What `0019`-`0028` add on top of `v0.6`:
- `0019`: `/etc/sysctl.d/99-ax23-vm.conf` (`vm.min_free_kbytes = 8192`) and `99-ax23-network-tuning` (`flow_offloading=1`, `packet_steering=2` when unset).
- `0020`: strips unused USB, RTC, and ext4 packages from `DEVICE_PACKAGES` (`ipq50xx.mk`).
- `0021`: adds `tplink,archer-ax23-v2` A/B `sysupgrade` support to `platform.sh` (`mercusys,mr80x-v2` pattern).
- `0022`: adds the `ax23-radio` package (DT-based QCN6122 IRQ affinity + OF-alias Wi-Fi LED binding).
- `0023`: adds event-driven 3-state `white:wan` / `amber:wan` WAN LED hotplug and `sysupgrade` migration.
- `0024`: adds `0958a-net-stmmac-dwmac1000-keep-PAUSE-frames-out-of-the-receive-path.patch` (by Stanislaw Pal / `kuncy7`) so IEEE 802.3x PAUSE frames (`0x8808`) stay in MAC flow control.
- `0025`: adds `kmod-ledtrig-network` to `DEVICE_PACKAGES` for kernel `lan(link)` tracking on `lan1`-`lan4` and migrates legacy `br-lan` LAN LED entries on `sysupgrade`.
- `0026`: moves `atomic_inc(&ar->dp.num_tx_pending)` before TCL descriptor publication and debug `skb` access before DMA mapping in `ath11k/dp_tx.c` (`ath11k/966`).
- `0027`: adds per-radio read-only `tx_resource_stats` debugfs counters (`/sys/kernel/debug/ath11k/*/tx_resource_stats`, `ath11k/966a`, enabled when `CONFIG_PACKAGE_MAC80211_DEBUGFS=y` selects `ATH11K_DEBUGFS`) separating IDR-full from other IDR errors and counting DMA/FIFO/release anomalies.
- `0028` (`nss` branch): adds wired NSS kernel config flags (`CONFIG_NF_CONNTRACK_DSCPREMARK_EXT=y`, `CONFIG_NET_DSA_TAG_RTL8365MB_8021Q=y`, `CONFIG_PANIC_TIMEOUT=1`), `98z-ax23-v08-nss-defaults` (`wifi_offload='0'`, `enabled='1'`, preserving an explicit `nss.general.enabled='0'` across settings-preserving `sysupgrade` per PR #8), and NSS-aware `99-ax23-network-tuning`.

### Wired NSS feed and local firmware (`nss` branch)

`tools/prepare-openwrt.sh` automatically copies the 28 wired NSS kernel patches (`target/linux/generic/pending-6.18/` and `target/linux/qualcommax/patches-6.18/`), `ipq5018-nss.dtsi`, the 4 helper files under `target/linux/qualcommax/files/`, and the open-source in-tree packages (`qca-dsa-nss`, `qca-dwmac-nss`, `qca8337-nss`, `rtl8367s-nss`, `nss-tools`, `luci-app-nss`) onto `98b1185d03`.

To build the wired NSS kmods and firmware package, add the pinned `kuncy7/nss-packages` feed to `feeds.conf`:

```text
src-git nss https://github.com/kuncy7/nss-packages.git^dfbcb50228166ce3d4a4b30ca9716ee48c5f97ab
```

Then run `./scripts/feeds update -a && ./scripts/feeds install -a` and supply `NSS.FW.12.2-156-MP.R` locally (`CONFIG_NSS_FIRMWARE_VERSION_12_2=y`, `CONFIG_NSS_MEM_PROFILE_LOW=y`, `CONFIG_PACKAGE_luci-app-nss=y`, `CONFIG_PACKAGE_MAC80211_DEBUGFS=y`, all `ATH11K_NSS`/`WIFIOFFLOAD` options off). Proprietary NSS firmware binaries are not stored in this repository.

### Supplying local `board-2.bin` files for `ipq-wifi-tplink_archer-ax23-v2` (patch `0015`)

Patch `0015` creates `package/firmware/ipq-wifi-tplink-archer-ax23-v2/` and adds `ipq-wifi-tplink_archer-ax23-v2` to `DEVICE_PACKAGES`. Because board calibration / BDF payloads are proprietary and not stored in this repository, generate the two `board-2.bin` files locally (covering both `qmi-board-id=255` and the decimal stock selectors `36` for IPQ5018 / `96` for QCN6122, with separate outer `ATH11K_BD_IE_BOARD` TLVs per selector) and place them at:

```sh
cp /path/to/board-2-ipq5018-FINAL.bin \
   package/firmware/ipq-wifi-tplink-archer-ax23-v2/files/board-tplink_archer-ax23-v2.ipq5018
cp /path/to/board-2-qcn6122-FINAL.bin \
   package/firmware/ipq-wifi-tplink-archer-ax23-v2/files/board-tplink_archer-ax23-v2.qcn6122
```

### Host-side regression checks (`tests/host/`)

Before or after compiling `target/linux` and `package/kernel/mac80211`, the host-model unit and regression checks can be run against the prepared kernel and backports sources:

```sh
python3 /path/to/ax23v2-public/tests/host/check_ath11k_ring_alloc.py \
    build_dir/target-*/linux-qualcommax_ipq50xx/mac80211-*/backports-*/drivers/net/wireless/ath/ath11k/dp.c
python3 /path/to/ax23v2-public/tests/host/check_ath11k_cleanup.py \
    build_dir/target-*/linux-qualcommax_ipq50xx/mac80211-*/backports-*/drivers/net/wireless/ath/ath11k/dp.c
python3 /path/to/ax23v2-public/tests/host/check_ax23_tx_resources.py \
    build_dir/target-*/linux-qualcommax_ipq50xx/mac80211-*/backports-*/drivers/net/wireless/ath/ath11k/dp_tx.c
python3 /path/to/ax23v2-public/tests/host/check_mpd_recovery.py \
    build_dir/target-*/linux-qualcommax_ipq50xx/linux-*/drivers/remoteproc/qcom_q6v5_mpd.c
python3 -m unittest discover -s /path/to/ax23v2-public/tests/host -p 'test_*.py'
for t in /path/to/ax23v2-public/package/nss/nss-tools/tests/*.test.py; do python3 "$t"; done
python3 /path/to/ax23v2-public/package/kernel/qca8337-nss/tests/init.test.py
```

See [`tests/host/README.md`](../tests/host/README.md) for the `--expect-publication-race` negative control on unpatched `dp_tx.c`.

### Helper scripts (`tools/`)

The repository includes build, diagnostic, and RAM-test helpers under `tools/`:

- `tools/prepare-openwrt.sh`: applies the DTS (`ipq5018-archer-ax23-v2.dts` and `ipq5018-nss.dtsi`), `777-*.patch`, the 28 wired NSS kernel patches and qualcommax helpers, the `ipq50xx.mk` device block, all `patches/00*.patch` files, `package/ax23-radio`, and all in-tree NSS packages (`qca-dsa-nss`, `qca-dwmac-nss`, `qca8337-nss`, `rtl8367s-nss`, `nss-tools`, `luci-app-nss`) to a clean OpenWrt checkout at `98b1185d039344553aaf8270d0661cfad4f0a54d`.
- `tools/ensure-build-git-trust.sh`: marks OpenWrt and feed checkouts as Git `safe.directory` inside isolated build containers.
- `tools/ax23-snapshot.sh`: read-only router snapshot (UCI tuning state, `/proc/meminfo`, CPU/softirq/IRQ counters, and `nss-status` when present, without leaking MACs or SSIDs).
- `tools/ax23-ab-client.py`: read-only Linux client runner for A/B `iperf3` throughput and ping latency measurements.
- `tools/ramtest/make_ramtest_fit.sh`: derives a read-only RAM-test FIT from a built `initramfs-uImage.itb` (`kernel-1` kept byte-identical; `fdt-1` recompiled with `read-only;` on all 16 NAND partitions).
- `tools/ramtest/validate_ramtest_fit.py`: offline verifier checking hashes, byte-identical `kernel-1`, and DTB structural diff on the generated RAM-test FIT.
- `tools/ramtest/ax23-ramboot-check.sh`: read-only post-boot verification script for TFTP RAM boots (supports optional `EXPECTED_IPQ5018_SHA` and `EXPECTED_QCN6122_SHA` env vars for `board-2.bin` checks).
