# Known issues, open questions, and licensing notes

Evidence tags used throughout this file, consistent with
[`archer-ax23-v2-port-status.md`](archer-ax23-v2-port-status.md):

| Tag | Meaning |
|---|---|
| `[VERIFIED]` | Checked by a command whose output is shown or linked. |
| `[SOURCE]` | Read directly from a file in this tree or a vendor-supplied archive. |
| `[REPORTED]` | Confirmed by a third party with physical UART access to the device (see Credits). |
| `[OPEN]` | Unknown, or a hypothesis not yet tested. |

## 1. Switch chip identification (family C and family D batches)

`[VERIFIED]` by static analysis and runtime MDIO probe on physical retail units. Like the Archer AX55 v1, TP-Link ships AX23 v2 / AX21 v5 hardware with two Realtek switch silicon variants depending on batch:

- **RTL8367S (`0x6367`, rev `0x00A0`, family C):** observed on retail AX23 v2 hardware (`rtl8365mb-mdio 90000.mdio-1:1d: found an RTL8367S switch`).
- **RTL8367S-VB (`0x6642`, rev `0x0010`, family D):** observed on retail AX21 v5 / family-D batches (`found an RTL8367S-VB switch`) and identified earlier via static analysis of vendor `qca-ssdk.ko`:
  - Cross-referencing OpenWrt's legacy `rtl8367b.c` maps `chip_num=0x6642` / `chip_ver=0x0010` directly to `RTL8367B_CHIP_RTL8367S_VB`.
  - Disassembly of `qca-ssdk.ko` (`_5593`) shows the `#if defined(CONFIG_DAL_RTL8367C)` (`0x0276`, `0x0597`, `0x6367`) and `#if defined(CONFIG_DAL_RTL8367D)` (`0x6642`) detection blocks. See `docs/RESEARCH.md` for the full derivation.

The register sequence read by `qca-ssdk.ko` (unlock write to `0x13C2`, chip ID from `0x1300`, chip version from `0x1301`) matches upstream `rtl8365mb` (`RTL8365MB_MAGIC_REG` / `RTL8365MB_CHIP_ID_REG` / `RTL8365MB_CHIP_VER_REG`).

**Hardware confirmation:** Keeping `777-01` through `777-10` (plus `778-01` `rtl8365mb-8021q` and `783` family-D bridge numbering on the `nss` branch) supports both batches cleanly on physical hardware, including 936/964 Mbps wired NSS on family D (Veraxis, v0.8-beta).

## 2. ath11k / Q6 calibration, board data (`-12`), and regdomain handling

**Status:** `[RESOLVED]` on physical hardware (v0.6 through v0.8-1-beta). Both radios (IPQ5018 2.4 GHz and QCN6122 5 GHz) initialize cleanly in `fw_mem_mode = 2` with the `0:ART`-derived `board-2.bin` files, matching stock TX power (`26.00 dBm` on 5 GHz HE80) and factory MAC offsets (`label_mac - 1` / `- 2`). The root-cause analysis below is kept for reference.

### 2.1. Root cause of the QMI board-file fetch `-12` (`-ENOMEM`) error (`[VERIFIED]`)

In builds v0.1 through v0.5, both radios reached the QMI board-data request stage during boot and failed with `failed to fetch board-2.bin` / `qmi failed to fetch board file: -12`. Tracing the compiled `root-qualcommax` filesystem and kernel 6.18 firmware-loader path confirms this was **not** a RAM allocation shortage:

1. **No `board-2.bin` was installed in the rootfs:** `target/linux/qualcommax/image/ipq50xx.mk` only listed `ath11k-firmware-ipq5018-qcn6122` (which installs `q6_fw.*` and `m3_fw.*`), with no `ipq-wifi-*` package for `tplink_archer-ax23-v2`. Consequently, `/lib/firmware/ath11k/IPQ5018/hw1.0/board-2.bin` and `/lib/firmware/ath11k/QCN6122/hw1.0/board-2.bin` were physically absent from the image.
2. **Why a missing file returns `-12` (`-ENOMEM`) instead of `-2` (`-ENOENT`):** When `ath11k_core_fetch_board_data_api_n()` calls `firmware_request_nowarn()`, the missing file triggers the kernel's sysfs user-helper fallback (`CONFIG_FW_LOADER_USER_HELPER_FALLBACK=y`, `CONFIG_FW_LOADER_PAGED_BUF=y`). OpenWrt's `procd` (`plug/hotplug.c: handle_firmware()`) sees `stat()` fail and immediately writes `loading=1` followed by `loading=0` with zero data bytes. In Linux 6.18 (`drivers/base/firmware_loader/fallback.c:127-131`), closing a paged firmware buffer with zero bytes returns `-ENOMEM` (`-12`):
   ```c
   else if (fw_priv->is_paged_buf && !fw_priv->data)
       retval = -ENOMEM;
   ```
3. **Selector format and TLV structure required by `ath11k` (`core.c`):**
   - From the OEM FIT DTB (`ax23-oem-fit.dts`), the vendor QSDK `cnss2` driver defines `qcom,board_id = <0x24>` (decimal `36`) for IPQ5018 and `qcom,board_id = <0x60>` (decimal `96`) for QCN6122. In contrast, OpenWrt's `ath11k` queries the silicon OTP `board_id` over QMI (`255` / `0xff` when unprogrammed) and formats the lookup string in decimal (`qmi-board-id=%d`).
   - `ath11k_core_parse_bd_ie_board()` requires a 20-byte padded header (`"QCA-ATH11K-BOARD\0\0\0\0"`), unpadded `strlen(boardname)` in `ATH11K_BD_IE_BOARD_NAME`, and **one separate outer `ATH11K_BD_IE_BOARD` TLV per selector name** (because the parser executes `goto out;` on the first `ATH11K_BD_IE_BOARD_NAME` mismatch inside an outer IE).
   - **Resolution (v0.6 through v0.8-1-beta, `[RESOLVED]` on physical hardware):** Patch `0015` adds `package/firmware/ipq-wifi-tplink-archer-ax23-v2` to `DEVICE_PACKAGES`, and `board2-builder-fixed.py` packages the 128 KiB BDFs into validated `board-2.bin` containers covering both `qmi-board-id=255` and `qmi-board-id=36` (IPQ5018) / `96` (QCN6122). Both files (`f4fa2571...` and `eaed9cac...`) were verified in the compiled rootfs and validated on physical hardware with both radios bringing up live Wi-Fi 6 APs at full factory TX power (26 dBm on 5 GHz).

### 2.2. Factory `0:ART` calibration vs. OEM rootfs `bdwlan.b24`/`b60`, and why `ath11k_remove_regdomain` must not run (`[VERIFIED]`)

Calibration data offsets in `0:ART` (`0x1000` for the IPQ5018 2.4 GHz radio, and `0x26800` for the QCN6122 5 GHz radio, 131,072 bytes each) were confirmed bit-for-bit against raw hardware partition dumps (`bdf-ipq5018-unit.bin`, `bdf-qcn6122-unit.bin`) and the OEM script `/lib/read_caldata_to_fs.sh` (`ap-mp02.1*` case).

Byte-by-byte comparison between the physical `0:ART` slices and the OEM rootfs regional board files (`EU/00000001/lib/firmware/IPQ5018/WIFI_FW/bdwlan.b24` and `qcn6122/bdwlan.b60`) established two critical facts:

1. **Per-unit factory RF calibration resides in `0:ART`:** Exactly 25 bytes on 2.4 GHz (`0x000a..0x000b` checksum + 23 bytes in `0x01a00..0x01a1a`, `0x0e25b..0x0e26d`, `0x106f0`) and 93 bytes on 5 GHz (84 bytes against the `TW` variant) are populated with unit-specific calibration values in `0:ART` where the generic `bdwlan.b24`/`b60` templates in the stock squashfs are zeroed (`0x00`) or uncalibrated.
2. **Offset `0x34` is already `0x0000` from the factory, while `0x458` and `0x5a8` hold non-regdomain BDF data:** Inspecting the five candidate offsets touched by OpenWrt's `ath11k_remove_regdomain()` (`package/base-files/files/lib/functions/caldata.sh`) across all regional `bdwlan` files and the physical `0:ART` dumps yields:
   ```text
   EU bdwlan.b24 / unit 2.4G 0:ART : 0x034=0000  0x450=0000  0x458=aff9  0x500=0000  0x5a8=0000
   EU bdwlan.b60 / unit 5G   0:ART : 0x034=0000  0x450=0000  0x458=0000  0x500=0000  0x5a8=00e1
   ```
   - In unpatched OpenWrt, calling `ath11k_remove_regdomain` without a `$target` argument caused `hexdump` to read empty `stdin`, matching `"" == ""` on all four loop offsets and overwriting `0x458` (`0xaff9` -> `0x0000` on 2.4 GHz) and `0x5a8` (`0x00e1` -> `0x0000` on 5 GHz) while corrupting the BDF checksum at `0x0a`.
   - Furthermore, the OEM `/lib/read_caldata_to_fs.sh` script extracts `0:ART` at `+4096` (`0x1000`) and `+157696` (`0x26800`) directly with `dd` and never zeroes any regdomain offset.
   - **Resolution (since v0.6):** Patch `0001` (`11-ath11k-caldata`) does not call `ath11k_remove_regdomain` on `tplink,archer-ax23-v2`, and patch `0014` fixes the missing default `$target` in `caldata.sh`.

### 2.3. Live OEM firmware Wi-Fi baseline from physical hardware (`[VERIFIED]`)

Direct shell inspection (`dmesg` and `iwconfig ath0 ath1`) on a physical Archer AX23 v2 running stock firmware established the reference behavior verified from v0.6 onward:

1. **MAC derivation (`label_mac - 1` / `label_mac - 2`) and radio initialization order:**
   - Base label MAC (`tp_data/default-mac`): `EC:B9:31:xx:xx:54` (default SSID suffix `_B854`).
   - `ath0` (IPQ5018 2.4 GHz, `802.11axg`, `hw_mode: 29`): initializes first (`~45.4 s`), assigned MAC `EC:B9:31:xx:xx:53` (`label_mac - 1`), `Setting Max Stations: 128` (matching `fw_mem_mode = 2`).
   - `ath1` (QCN6122 5 GHz, `802.11axa`, `hw_mode: 30`): initializes second (`~50.3 s`), assigned MAC `EC:B9:31:xx:xx:52` (`label_mac - 2`), `Setting Max Stations: 128`.
2. **Stock driver confirmation that `0x34` regdomain is `0x0000` in BDF/ART:**
   - On both radios, the stock QCA driver logs:
     ```text
     ol_ath_ucfg_setparam: Unable to set regdomain, restore orig_rd = 22
     wlan_cfg80211_set_country: Country: US ret: 0
     ```
     confirming that the raw BDF/ART carries `0x0000` at offset `0x34` and the regulatory domain is applied via `cfg80211` country code at runtime.
3. **Reference TX power and BDF noise floor (`iwconfig ath0` / `iwconfig ath1`):**
   - `ath0` (2.4 GHz, channel 9 / `2.452 GHz`, HE40 `573.5 Mb/s`): **`Tx-Power: 24 dBm`**, **`Noise level: -101 dBm (BDF averaged NF value in dBm)`**.
   - `ath1` (5 GHz, channel 149 / `5.745 GHz`, HE80 `1.201 Gb/s`): **`Tx-Power: 26 dBm`**, **`Noise level: -97 dBm (BDF averaged NF value in dBm)`**.
   - These figures gave the hardware baseline confirming that OpenWrt builds from v0.6 onward (using the `0:ART`-derived `board-2.bin` files) match stock 26 dBm on 5 GHz instead of hitting the 13 dBm fallback cap seen with uncalibrated zero-filled `bdwlan` templates under `WLAN.HK.2.7.0.1-01744`.

### 2.4. High-rate 5 GHz TX `-ENOSPC` (`-28`) bursts and PR #7 instrumentation (`0026` / `0027`)

- **Observed behavior (`[REPORTED]` / `[VERIFIED]`):** Raising `DP_TX_COMP_RING_SIZE_LOWMEM` from `2048` to `4096` (`patches/0008`) eliminated `-28` drops on local `iperf3` tests and 500 Mbps ISP lines, but forwarded 1 Gbps WAN -> 5 GHz bursts on Veraxis's AX21 v5 (`v0.7-4`, no TCP Small Queues pacing on forwarded traffic) still triggered `failed to transmit frame -28` spikes.
- **Root-cause analysis and PR #7 additions (`[VERIFIED]` on host and AX23 v2 hardware):** See [`reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`](../reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md). PR #7 merged two permanent patches into `main`: `patches/0026-ath11k-tx-publication.patch` (fixes TX pending-count ordering before TCL descriptor publication and debug `skb` access before DMA map) and `patches/0027-ath11k-tx-diagnostics.patch` (exposes per-radio `tx_resource_stats` in debugfs). On AX23 v2 (`Mixed-Control`, Slot 0), 5 GHz `iperf3 -R -P 4` hit `444 Mbps avg / 469 Mbps peak` with `0` retransmits, `tx_idr[0] peak=1496/4094`, and `full=0`.
- **Remaining work (`[OPEN]`):** `0026`/`0027` are already integrated and hardware-validated on the `nss` branch (v0.8-1-beta: `tx_idr[0] peak=1575/4094`, `full=0` under local 5 GHz TCP/UDP bursts). Capturing `tx_resource_stats` under 1 Gbps forwarded 5 GHz load remains open to distinguish true IDR saturation from allocator or completion pressure; see [`ROADMAP.md`](../ROADMAP.md).

## 3. MAC address origin and U-Boot ART error

**Status:** `[RESOLVED]` by binary disassembly of vendor U-Boot (`appsbl.bin`),
live NAND extraction of `/dev/mtd13` (`tp_data`), OpenWrt implementation (patches `0003` and `0004`),
and physical hardware validation (v0.4-3).

### Why U-Boot logs "eth0 MAC Address from ART is not valid"
Disassembly of `appsbl.bin` (ARM32 / Thumb2, entry `0x4a920000`, caller at `0x4a924604`)
shows that Qualcomm U-Boot unconditionally reads page 0 (`0x0000`) of partition `"0:ART"`
via `ops->read_page` (`0x4a9285ac`) expecting 12 bytes (`eth0` at `+0x0`, `eth1` at `+0x6`).
On TP-Link devices, partition `0:ART` has `0xFF` in `0x0000..0x0630` (unwritten flash).
Validation at `0x4a924636` tests bit 0 of byte 0 (`ldrb r3, [mac]; lsls r2, r3, #31; bmi ...`),
which tests the I/G (Individual/Group multicast) bit. For `0xFF`, bit 0 is 1, causing the branch
to trigger the error string `"eth%d MAC Address from ART is not valid\n"` and generating a
random MAC for Qualcomm driver initialization.
**Conclusion:** ART does not contain the Ethernet MAC on this device. Do not create DTS nvmem cells pointing to ART for GMAC.

### True Factory MAC Location
TP-Link stores factory calibration and device data in an authenticated UBIFS volume on NAND
partition `tp_data` (`/dev/mtd13`).
Inside `tp_data` (file `default-mac`), the factory MAC is stored as 6 raw binary bytes
(e.g., `EC:B9:31:xx:xx:54`, OUI `EC:B9:31` registered to TP-Link Technologies Co.,Ltd.).

### OpenWrt Resolution
1. **Preinit mount (`0004`):** `target/linux/qualcommax/ipq50xx/base-files/lib/preinit/09_mount_tp_data`
   attaches and mounts the `tp_data` volume read-only at `/tmp/tp_data`.
2. **MAC assignment (`0003`):** `target/linux/qualcommax/ipq50xx/base-files/etc/board.d/02_network`
   reads `/tmp/tp_data/default-mac` via `get_mac_binary "/tmp/tp_data/default-mac" 0`, assigning
   the factory MAC to `lan` (`br-lan`) and `macaddr_add "$label_mac" 1` to `wan`.

### Hardware Validation (v0.4-3)
In v0.4-2 testing, preinit mount failed because a leftover `09_mount_tp_data.orig` backup
file was sourced alphabetically after `09_mount_tp_data`, silently redefining the preinit
function without the AX23 v2 board case. This was resolved in v0.4-3. In v0.4-3 hardware
testing, `tp_data` mounted automatically during preinit and both `br-lan` and `wan` came
up with the correct factory MAC matching the router's physical label.

### LED Behavior (LAN & Dual-Color WAN)
- **LAN LED (`white:lan`, physically green):** Driven directly in kernel space by `kmod-ledtrig-network` (`patches/0025` + DTS `linux,default-trigger = "network"` and `mode = "link"`), tracking physical `lan1`-`lan4` carrier without turning on for Wi-Fi-only clients.
- **Wi-Fi LEDs (`white:wlan2g`, `white:wlan5g`, physically green):** Bound dynamically via DT OF-aliases by `ax23-radio` (`patches/0022`, default solid `link`, optional `activity`).
- **Dual-Color WAN Globe (`white:wan` green / `amber:wan` amber, GPIO13 / GPIO12):** Managed by `/usr/libexec/ax23-wan-led` (`patches/0023`) via `netifd` iface hotplug (`ifup`/`ifdown`/`ifupdate`/`iflink` on `wan`/`wan6`) and `START=97` boot init with 3 states matching stock TP-Link behavior: OFF when no physical carrier is present (`carrier=0`, cable unplugged), solid amber when physical link is present without an active WAN interface (`carrier=1`, WAN down), and solid green when WAN is up. Zero background polling, with full respect for manual `/etc/config/system` LED overrides.

## 4. Trunk link speed / SGMII vs HSGMII

The project's DTS configures the GMAC1 to switch CPU-port trunk as HSGMII
2.5G (`2500base-x`, fixed-link speed 2500) with `pause` on both fixed-link
nodes. The OpenWrt kernel log reports the switch and GMAC links up at
2.5 Gbit/s, full duplex, with RX/TX flow control reported.

Evidence from the OEM configuration:

- The U-Boot source configures `MODE_EXT_HSGMII` and `PORT_SPEED_2500M` and
  prints `Set RTL8367S SGMII 2.5Gbps`.
- On running stock hardware, UNIPHY/GMAC TX and RX clocks were measured at
  312.5 MHz, consistent with 2500Base-X rather than a 1 Gbit/s link.
- The OEM DTB contains `phy-mode = "sgmii"` on the GMAC side. The
  switch's `port@1` has `forced-speed = <0x9c4>` (2500) and
  `forced-duplex = <1>`. The `phy-mode` string alone does not establish
  a 1 Gbit/s operating speed.

**Hardware validation:** On physical hardware running OpenWrt:
- The CPU link consistently establishes at 2.5 Gbit/s full duplex.
- `br-lan` port membership and LAN-to-LAN packet forwarding were confirmed in v0.3.
- WAN port physical link negotiation (1 Gbps) and external ICMP ping connectivity from the router were confirmed in v0.4-2 / v0.4-3.
- v0.5 (2026-11-20, Veraxis, physical hardware): `[REPORTED]` the trunk locks at 2.56 s
  and stays stable, with 3/3 cold boots and 2/2 soft reboots clean. LAN-to-WAN client
  routing with automatic DHCP works (OpenSpeedTest: 444.95 Mbps down / 100.35 Mbps up;
  the upload figure is ISP-dependent according to the tester).

### Resolved in v0.5: trunk lock timing and UNIPHY preconfiguration

Before v0.5, whether the EXT0/SDS0 trunk would lock reliably on cold boot was
`[OPEN]`. On IPQ5018 the UNIPHY is only programmed to the target mode (`2500base-x`) on
the first `ndo_open` of the Ethernet interface, while the RTL8367S-VB brings up its SerDes
about 2 seconds earlier, during probe, and trains against whatever the bootloader left
behind. Patch `0006` (`qca_uniphy_pcs_preconfig()`, a manual rebase of
openwrt/openwrt#26597 by Johan Alvarado, `c127dev`) programs the UNIPHY at GMAC probe
time. The earlier family C testing of that PR did not cover family D with HSGMII 2.5G;
this result does. The `777-08` re-latch worker remains active as a fallback and was not
tested as an alternative to the preconfig.

The brief `lan1` link bounce seen between 65 s and 73 s is standard Gigabit
auto-negotiation on the RJ45 port combined with the bridge STP delay. It is expected
and does not affect the user.

Optional future work, not a blocker: formal multi-client throughput under load (iperf3).

## 5. LED polarity and physical port mapping

**Status:** `[RESOLVED]` by live OEM device tree inspection and physical hardware validation (v0.4 through v0.8-1-beta).

- **Polarity:** All 7 LED nodes (`power`, `lan`, `wps`, `wlan_2g`, `wlan_5g`, `g_wan`, `o_wan`) were confirmed as `GPIO_ACTIVE_HIGH` from the live OEM device tree (`flags 00 00 00 00`). Testing on physical hardware confirmed that LEDs remain off at boot and only illuminate when active.
- **Triggers:** `white:lan` uses the kernel `kmod-ledtrig-network` trigger (`mode = "link"` on `lan1`-`lan4`, patch 0025; legacy `01_leds` patch 0005 was removed in v0.7-4), Wi-Fi LEDs are managed dynamically by `ax23-radio` (0022), and `white:wan`/`amber:wan` are driven by `ax23-wan-led` hotplug (0023). Note that physically the normal front panel LEDs are green even though DTS/sysfs labels still use `white:*`.
- **Port mapping:** Physical LAN ports 1-4 were verified functional under `br-lan` from v0.3 onward.

## 6. Upstream mainline acceptance

`[OPEN]` Upstream OpenWrt submission is targeted from the clean non-NSS `main` branch (never with NSS patches or proprietary blobs), and currently depends on four real upstream items discussed with `qualcommax` developers (OpenWrt forum `t/254876`, Dec 2026):

1. **Unmerged dependencies:** `rtl8365mb` family D (PR #19644), low-memory `ath11k` rings + Q6 multi-PD recovery, and the IPQ5018 UNIPHY PCS preconfig path (openwrt/openwrt#26597 was flagged by `georgem83` as unlikely to merge in its current form because DWMAC should not program PCS registers directly; awaiting direction from @Ansuel).
2. **256 MB RAM policy:** Maintainers require careful memory sizing on 256 MB Wi-Fi 6 targets (`ath11k-fw-memory-mode = 2`, omitting NSS reservations). Current non-NSS `main` keeps ~65-70 MiB available RAM (~40-48 MiB on the separate wired NSS branch; stock TP-Link v1.1.2 on QSDK 11.4 reports ~70 MiB free under different accounting). See the [comparison table in `README.md`](../README.md#tested-versions-ram-and-throughput-comparison).
3. **`ipq-wifi` board data:** Clean packaging/submission path for AX23 v2 board data.
4. **DTS and base-files cleanup:** Stripping dev/migration helpers and custom boot watchdog scripts before opening a mainline PR.

## 7. GPL source completeness: `qca-ssdk` kernel module

`[VERIFIED]` Two versions of the vendor `qca-ssdk.ko` kernel module (both declaring `license=Dual BSD/GPL` in `.modinfo`) were extracted from official TP-Link firmware images:

| Firmware | `qca-ssdk.ko` SHA-256 | Size |
|---|---|---|
| 1.0.1 (Build 20241108 rel.47561) | `6751d953ca620fff740ce5bd4110c8582bf71ccc867d810f27145ceeeb30e143` | 1,326,116 bytes |
| 1.1.2 (Build 20250814 rel.14122) | `ae465c568e64099df1304183883c5c6e0b4da13eb357a6370819704a6bb70f96` | 1,330,052 bytes |

TP-Link's `GPL_AX23v2.tar.gz` archive includes the package Makefile (`Iplatform/openwrt/package/qca-ssdk/Makefile`) pointing to `qca/src/qca-ssdk/`, but omits that source directory (`qca/src/` contains only `linux-4.4`, `lk-af`, and `u-boot-2016`). Comparing the 1.0.1 and 1.1.2 `.ko` binaries shows that all RTL8367-related code and symbols are byte-identical between the two releases (the ~3.9 KiB difference is unrelated RTL8221/RTL8226 PHY code and timestamps). Because `Dual BSD/GPL` permits BSD redistribution without source disclosure, this is recorded as a factual build-tree observation rather than a GPL violation claim. The analysis in `docs/RESEARCH.md` comes from disassembling the binary module and cross-referencing open drivers.

## 8. Switch driver patch set used in this project (PR #19644)

The ten `rtl8365mb` patches (`777-01` through `777-10`) carried in this repository
are based on OpenWrt PR #19644 (net-next v7). They provide RTL8367S-VB family D
infrastructure, SerDes configuration, and L2 LUT access.

## 8.1. A separate, already-merged series covers the same SerDes path (Johan Alvarado, net-next)

Alvarado's patch series refactored SerDes handling in mainline Linux. The v7 series
carried here implements the appropriate PCS interfaces compatible with that refactoring.

## 8.2. PR #19644's own checklist confirms the gap, and work to close it is already underway upstream

The switch driver author continues to update the series upstream. Migration to newer
patch revisions (e.g. v9/v10 or mainline submissions) is not part of v0.5. v0.5 added
the UNIPHY PCS preconfiguration instead (see section 4); the `777-0x` series is unchanged.

## 8.3. Direct comparison: this tree's `777-07`/`777-08` already implement Alvarado's `phylink_pcs` model for family D

Inspection of the patches confirms that SerDes interface control for family D is
cleanly handled through phylink PCS.

## 9. Boot slot selection mechanism

`[RESOLVED]` on physical hardware (`v0.7` / `v0.7-1`). The dual-boot A/B layout uses `fw_setenv tp_boot_idx <0|1>` against `0:APPSBLENV` (`0x0`, size `0x40000`, erase `0x20000`, configured via patch `0017`). Patch `0021` adds `tplink,archer-ax23-v2` to `platform.sh` following the `mercusys,mr80x-v2` pattern (flashes the inactive slot and flips `tp_boot_idx` only after flashing succeeds). Live A/B `sysupgrade` via LuCI (`v0.7` Slot 1 -> `v0.7-1` Slot 0, Keep settings) and stock TP-Link HTTP recovery are both verified on hardware.

## 10. `pause` on the GMAC1/CPU-port fixed-link

`[VERIFIED]` on physical hardware through v0.8-1-beta. The `pause;` property in DTS is honored by the
generic forced-mode path in `rtl8365mb_ext_config_forcemode()`. Heavy-load testing confirmed zero
interface CRC/FIFO/drop errors on the 2.5G trunk, and patch 0024 (`0958a-net-stmmac-dwmac1000-keep-PAUSE-frames-out-of-the-receive-path.patch`)
eliminated the cosmetic `non-realtek ethertype 0x8808` PAUSE-frame log warnings under high wired/Wi-Fi throughput.

## 11. Wired-only NSS limitations and v0.8.1 Wi-Fi NSS research (`nss` branch)

- **5 GHz WAN ceiling while `wifi_offload=0` (`[VERIFIED]`):** On the current wired-only `nss` builds (v0.8-beta and v0.8-1-beta), `nss-tools` disables Software Flow Offloading and Packet Steering so ECM owns the wired data path. Because Wi-Fi stays on the host CPU (`wifi_offload=0`), 96% of `NET_RX` softirqs land on CPU0 and 5 GHz WAN throughput caps around 120-160 Mbps (while wired NAT reaches 936/964 Mbps on 1 Gbps fiber). Lifting this ceiling is the goal of v0.8.1 Wi-Fi NSS offload (Issue #10).
- **`coherent_pool=2M` is mandatory (`[VERIFIED]`):** Hardware testing in v0.8-rc0 proved that shrinking `coherent_pool` to `512K` causes Q6 boot failure (`dma_alloc_coherent` `-12` in `mdt_loader`). Keep `coherent_pool=2M` in `bootargs-append`.
- **v0.8.1 RAM-test progress and AX23 v2 reset loop (`[OPEN]`):**
  - Veraxis's UART + TFTP run of `v0.8.1-refb-ramtest-1` on AX21 v5 (family D) booted `qcom_q6v5_wcss_sec` + Candidate A 48 MiB DT + wired NSS + both `ath11k` radios with 54.6 MiB `MemAvailable` (`wifi_offload=0`, APs disabled), but `/etc/init.d/nss` auto-loaded `ath11k` during boot, so true pre-`ath11k` M1 and verbose `debug_mask=0x61` QMI traces were missed. Do not reuse `v0.8.1-refb-ramtest-1` for M1.
  - A local squashfs trial (`v0.8.1-alpha1`) with `Keep settings` (APs enabled) on the owner's UART-less AX23 v2 (family C) hit a reproducible ~17-20 s reset loop and was recovered via stock TP-Link HTTP recovery. Offline source/config inspection ruled out switch driver diffs, `CONFIG_NET_DSA_REALTEK_SMI=y`, and `42-dsa-rtl8365mb` boot timing; `wcss-sec-pil` / QSEE / AP startup remains open pending an AX23 v2 UART trace. Do not place `ramoops` at `0x4a600000` on this platform (it lies inside the historical 4 MiB `tz_apps@4a400000` range).
  - The Stage 4a manual-activation RAM-only image `v0.8.1-refb-ramtest-2` (`d1f22f4d`, 22/22 offline gates PASS, read-only NAND DTB, no installable image) is now published awaiting UART + TFTP validation before any Wi-Fi offload changes land on `nss`.
