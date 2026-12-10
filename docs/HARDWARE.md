# Hardware: TP-Link Archer AX23 v2

Evidence tags used throughout, consistent with the rest of this repository:

| Tag | Meaning |
|---|---|
| `[VERIFIED]` | Checked by a command whose output is shown or referenced. |
| `[SOURCE]` | Read directly from a vendor-supplied file (OEM DTB, rootfs, GPL archive). |
| `[REPORTED]` | Confirmed by a third party with physical UART access to the device (see Credits). |
| `[OPEN]` | Unknown, or a hypothesis not yet tested. |

This document covers the **v2.0** hardware revision only. The AX23 **v1** is a
different device (MediaTek MT7621, already supported upstream) and is out of scope.

## Identification

`[SOURCE]` From the OEM firmware's `product-info`:

```
vendor_name:TP-Link
product_name:Archer AX23
device_name:Wireless Router Archer AX23
country:US
product_ver:2.0.0
hw_ver:00000001
product_id:18000002
special_id:55530000
```

`special_id:55530000` corresponds to a US-market unit. Other `special_id` values seen
in the firmware's support list include EU (`4555`), CA (`4341`), and TW (`5457`).
Public FCC filing `2BH7FAX53` (original grant `2025-01-06`, C2PC `2025-05-26` /
`2025-06-03`) lists both `Users Manual_Archer AX1800_ Archer AX23 _Archer AX20` and
`Users Manual_Archer AX53_ Archer AX21` under the same radio authorization, with
Class II permissive changes limited to model/product name, RJ45 transformer, and
higher-gain antennas. Across retail units tested in this project, TP-Link ships
either `RTL8367S` (`0x6367`, family C) or `RTL8367S-VB` (`0x6642`, family D), both
supported by the carried `777-01..10` switch patch series.

## SoC and memory

`[SOURCE]`/`[REPORTED]`

| Component | Detail |
|---|---|
| SoC | Qualcomm IPQ5018, dual-core Cortex-A53 |
| Machine ID | `0x8040000`, board reference `AP-MP02.1` |
| RAM | 256MB DDR3, CDT string `AP-MP02.1_128M16_DDR3_LM256` |
| Flash | SPI NAND, 128MB (ESMT), dual-image (A/B) layout |
| Kernel (OEM) | Linux 4.4.60, Qualcomm fork |

## Ethernet switch

`[SOURCE]`/`[VERIFIED]`/`[REPORTED]`

| Component | Detail |
|---|---|
| Chip | Realtek RTL8367S (family C) or RTL8367S-VB (family D), depending on retail batch |
| Chip ID | `0x6367` rev `0x00A0` (`RTL8367S`, family C) or `0x6642` rev `0x0010` (`RTL8367S-VB`, family D). Both have been `[VERIFIED]` on physical retail units by the `rtl8365mb` driver over MDIO (`found an RTL8367S switch` on AX23 v2; `found an RTL8367S-VB switch` on AX21 v5 / family-D batches) and are covered by the carried `777-01..10` patch series. |
| Reset GPIO | GPIO39, read from the live OEM device tree; GPIO33 is the 2.4 GHz LED |
| Uplink | GMAC1 → UNIPHY0 → switch CPU port 6. Configured as HSGMII 2.5G (`2500base-x`) with flow control. Verified up at 2.5 Gbps in OpenWrt boots. |
| LAN ports | 1, 2, 3, 4 (`[REPORTED]` `br-lan` membership and LAN-to-LAN forwarding verified in v0.3) |
| WAN port | 0 (`[REPORTED]` 1 Gbps physical link negotiation and external ping verified in v0.4-2 / v0.4-3) |
| CPU port | 6 (tagged, `6t` in OEM `/etc/config/switch`) |

`[SOURCE]` From the OEM firmware's own switch config (`/etc/config/switch`) and
`/lib/switch/core_phy.sh`:

```
LAN_PORTS="1 2 3 4"
WAN_PORTS="0"
CPU_PORTS="16"   # internal driver numbering, differs from OpenWrt's port numbering
```

A comment embedded in the OEM firmware describes the hardware as: *"switch, only
6ports: 4 LAN ports, 1 WAN port, 1 CPU port"*, consistent with the above.

**Uplink evidence:** on running OEM hardware, UNIPHY/GMAC TX and RX
clocks were measured at 312.5 MHz. The OEM DTB says
`phy-mode = "sgmii"` on the GMAC side and gives the switch
`port@1` `forced-speed = <0x9c4>` (2500) and
`forced-duplex = <1>`. The U-Boot source also configures
`MODE_EXT_HSGMII` / `PORT_SPEED_2500M`. The current OpenWrt DTS uses
`2500base-x` with speed 2500 and `pause`. OpenWrt boot logs report
the CPU link up at 2.5 Gbit/s full duplex with RX/TX flow control.

**Hardware validation:** Physical testing confirmed:
- Switch detection on both family C (`RTL8367S`, AX23 v2) and family D (`RTL8367S-VB`, AX21 v5) with CPU link up at 2.5 Gbps / Full (`[REPORTED]` in v0.5: trunk locks at 2.56 s after UNIPHY PCS preconfiguration, 3/3 cold boots and 2/2 soft reboots clean).
- LAN ports 1-4 operational under `br-lan` bridge with LAN-to-LAN packet forwarding (v0.3) and WAN negotiating 1Gbps/Full with external connectivity (v0.4-2 / v0.4-3).
- Client LAN-to-WAN NAT forwarding on 1 Gbps symmetrical fiber (Veraxis, AX21 v5): 763/663 Mbps pre-NSS (v0.7-4) and 936/964 Mbps with wired NSS (`rtl8365mb-8021q` + patch 783, 99.8% offload, v0.8-beta).

## Radios

`[SOURCE]`

| Band | Chip | Interface | Driver (OpenWrt) |
|---|---|---|---|
| 2.4 GHz | IPQ5018 internal | AHB (Q6 user PD `pd-1`) | `ath11k` / `ath11k_ahb` |
| 5 GHz | QCN6102 (firmware: `qcn6122`) | Hybrid bus / AHB (Q6 user PD `pd-2`, no `ath11k_pci`) | `ath11k` / `ath11k_ahb` |

Board calibration data for both radios is present in the OEM rootfs independent of the
`ART` NAND partition:

```
CA/default/lib/firmware/IPQ5018/WIFI_FW/bdwlan.b24   (128KB, 2.4GHz)
CA/default/lib/firmware/IPQ5018/WIFI_FW/qcn6122/bdwlan.b60   (128KB, 5GHz)
```

The OEM `wifi_fw_mount` init script symlinks this `WIFI_FW/` directory to
`/lib/firmware/IPQ5018/` at runtime. Offsets in the `ART` NAND partition (`0x1000` for 2.4 GHz and `0x26800` for 5 GHz) were confirmed bit-for-bit against hardware partition dumps (`[VERIFIED]`), which carry per-unit factory RF calibration bytes where the squashfs `bdwlan.b24`/`b60` templates are zero-filled. On stock firmware running on physical hardware (`[VERIFIED]`), `ath0` (2.4 GHz) reports `Tx-Power: 24 dBm` / `Noise level: -101 dBm` and `ath1` (5 GHz) reports `Tx-Power: 26 dBm` / `Noise level: -97 dBm`. In OpenWrt builds v0.1-v0.5, radio bring-up failed with QMI board-file error `-12` because no `board-2.bin` package was installed in the rootfs (`[VERIFIED]`). Starting in v0.6 (and validated through v0.8-1-beta), `ipq-wifi-tplink_archer-ax23-v2` and the low-memory `ath11k` / Q6 recovery patches (`0007`-`0016`) resolved radio bring-up on physical hardware (`[VERIFIED]`, both Wi-Fi 6 APs active at factory TX power). See [`KNOWN-ISSUES.md`](KNOWN-ISSUES.md) Section 2 and [`TESTING.md`](TESTING.md).

## UART

`[SOURCE]`/`[REPORTED]` (pinout from OEM U-Boot DTB extracted by community member
`vram`, see Credits)

| Pin | GPIO |
|---|---|
| RX | GPIO28 |
| TX | GPIO29 |

- Baud: 115200 8N1
- Voltage: 1.8V (**do not connect a 3.3V or 5V adapter directly**)
- Header: JP1 on the PCB. TP-Link removed the SMD resistors populating this header at
  the factory, they must be bridged or bypassed to get a usable connection.

## GPIO map

`[SOURCE]`/`[VERIFIED]` Extracted from OEM device tree and verified on physical hardware.

| GPIO | Function | Polarity |
|---|---|---|
| 10 | Power LED | `GPIO_ACTIVE_HIGH` |
| 11 | 5GHz LED | `GPIO_ACTIVE_HIGH` |
| 12 | WAN LED (orange) | `GPIO_ACTIVE_HIGH` |
| 13 | WAN LED (green/white) | `GPIO_ACTIVE_HIGH` |
| 14 | Reset button | Active-low |
| 22 | WPS LED | `GPIO_ACTIVE_HIGH` |
| 28 | UART RX | N/A |
| 29 | UART TX | N/A |
| 32 | LAN LED | `GPIO_ACTIVE_HIGH` |
| 33 | 2.4 GHz LED | `GPIO_ACTIVE_HIGH` |
| 39 | Switch reset | Active-low |
| 36 | MDC | N/A |
| 37 | MDIO | N/A |

`[VERIFIED]`/`[REPORTED]` All 7 LED nodes were confirmed `GPIO_ACTIVE_HIGH` from the live OEM device tree and physical testing (v0.4 onward). Physically the normal front-panel LEDs are green (even though current DTS/sysfs labels use `white:*`) and the WAN globe also has an amber/orange LED (`amber:wan`, GPIO12). Current LED drivers: `kmod-ledtrig-network` (`lan(link)` on `lan1`-`lan4`) for LAN, `ax23-radio` OF-aliases for 2.4/5 GHz Wi-Fi, and 3-state event-driven `ax23-wan-led` hotplug for `white:wan`/`amber:wan`. Physical LAN1-4 port mapping was confirmed working under `br-lan` from v0.3 onward.

## NAND partition layout

`[SOURCE]`/`[VERIFIED]` Confirmed against the 1.1.2 rootfs and runtime `/proc/mtd` dumps from both AX23 v2 and AX21 v5 hardware.

| Partition | Offset | Size | Notes |
|---|---|---|---|
| `0:SBL1` | `0x0` | 512 KiB (`0x80000`) | |
| `0:MIBIB` | `0x80000` | 512 KiB (`0x80000`) | |
| `0:BOOTCONFIG` | `0x100000` | 256 KiB (`0x40000`) | Read-only. Boot slot selection uses `fw_setenv tp_boot_idx`, not this partition (see below). |
| `0:BOOTCONFIG1` | `0x140000` | 256 KiB (`0x40000`) | Read-only, same as `0:BOOTCONFIG`. |
| `0:QSEE` | `0x180000` | 1 MiB (`0x100000`) | |
| `0:DEVCFG` | `0x280000` | 256 KiB (`0x40000`) | |
| `0:CDT` | `0x2c0000` | 256 KiB (`0x40000`) | |
| `0:APPSBLENV` | `0x300000` | 512 KiB (`0x80000`) | U-Boot environment (`fw_env.config` uses offset `0x0`, env size `0x40000`, erase `0x20000`) |
| `0:APPSBL` | `0x380000` | 1.25 MiB (`0x140000`) | U-Boot and TP-Link HTTP recovery server |
| `0:ART` | `0x4c0000` | 1 MiB (`0x100000`) | MAC fields are erased `0xFF` by factory design; caldata at `0x1000` and `0x26800` |
| `0:TRAINING` | `0x5c0000` | 512 KiB (`0x80000`) | |
| `rootfs` | `0x640000` | 53.5 MiB (`0x3580000`) | Image A (Slot 0, 428 eraseblocks) |
| `rootfs_1` | `0x3bc0000` | 53.5 MiB (`0x3580000`) | Image B (Slot 1, 428 eraseblocks) |
| `tp_data` | `0x7140000` | 8.25 MiB (`0x840000`) | `[VERIFIED]` UBIFS volume containing `default-mac`, mounted during preinit (v0.4-3) |
| `radio` | `0x7980000` | 4.25 MiB (`0x440000`) | |
| `data` | `0x7dc0000` | 512 KiB (`0x80000`) | |

**A/B boot mechanism note:** an earlier version of this document assumed sysupgrade
needed write access to BOOTCONFIG/BOOTCONFIG1 to switch boot slots. This was
incorrect. Cross-referenced from three places in the vendor's own GPL source
(`configs/ipq5018.h`'s `BOOT_IDX_FLAG` under `CONFIG_TP_IMAGE`, `nvrammanager`'s
`nm_api.h` `TP_BOOT_IDX`, and literal strings `tp_boot_idx` / `fw_setenv %s` inside the
`nvrammanager` binary itself), the actual mechanism is `fw_setenv tp_boot_idx <0|1>`
against the U-Boot environment (stored in `APPSBLENV`), the same mechanism used by
`kuncy7`'s `platform.sh` case for the sibling `tplink,archer-ax55-v1` board. The
correct install path is writing `rootfs`/`rootfs_1` plus `fw_setenv tp_boot_idx`, with
BOOTCONFIG/BOOTCONFIG1 left read-only.

## Credits

Hardware identification in this document combines static analysis of OEM firmware
with physical confirmation by **vram** and **Veraxis**, community members with UART
access to physical units, via OpenWrt forum threads `t/249493` and `t/254876`. Items
marked `[REPORTED]` above reflect that collaboration. Subsequent OEM runtime measurements
and OpenWrt serial logs are described in the relevant sections.

The rtl8365mb switch driver patches referenced throughout this document were
not written by this project, see [CREDITS.md](CREDITS.md) for their authors.
