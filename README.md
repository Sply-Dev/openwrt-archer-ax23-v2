# TP-Link Archer AX23 v2 - OpenWrt port (work in progress)

[![OpenWrt target: qualcommax/ipq50xx](https://img.shields.io/badge/OpenWrt-qualcommax%2Fipq50xx-0088CC?logo=openwrt&logoColor=white)](docs/HARDWARE.md)
[![License: GPL v2](https://img.shields.io/badge/license-GPL--2.0-8B8B8B.svg)](LICENSE)

This repository tracks an in-progress OpenWrt port for the **TP-Link Archer AX23 v2**
(hardware version `v2.0`, Qualcomm IPQ5018 / 256MB RAM - not to be confused with the
AX23 v1, which is MediaTek MT7621-based and already officially supported by OpenWrt).

> **Status (2026-11-30): v0.7-3 validated on physical hardware.** The port runs
> persistently from NAND flash on a retail Archer AX23 v2 with LuCI, SSH, Ethernet
> (2.5 Gbps HSGMII trunk to the RTL8367S-VB switch), dual-radio Wi-Fi 6 (`IPQ5018`
> 2.4 GHz + `QCN6122` 5 GHz), dynamic front panel LEDs (including event-driven
> green/amber WAN status via patch `0023`), unified DT-based QCN6122 IRQ pinning,
> and native A/B `sysupgrade` via LuCI.
>
> Key hardware-verified milestones since v0.5:
> - **Dual-radio Wi-Fi 6 (`v0.6`):** Both radios initialize cleanly in `fw_mem_mode = 2`
>   with `0:ART`-derived `board-2.bin` files, matching stock TX power (`26.00 dBm` on
>   5 GHz HE80, `19.00 dBm` on 2.4 GHz) and factory MAC offsets (`label_mac - 1` / `- 2`).
> - **Performance & tuning (`v0.7` / `v0.7-2`, patches `0019`-`0023` + `ax23-radio`):**
>   Unified DT-based QCN6122 IRQ affinity (`DP_EXT_IRQ` + `ce1`/`ce2` pinned to `CPU1`,
>   with Linux 6.18 GIC-400 `/proc/interrupts` fallback and single-CPU rollback) +
>   Software Flow Offloading + `packet_steering=2` (all CPUs) validated in controlled
>   A/B testing at **470-480 Mbps down / 230-250 Mbps up** on 5 GHz (pre-NSS, vs.
>   370 Mbps with `packet_steering=1` + `DP_EXT_IRQ`-only and 410 Mbps with
>   `packet_steering=2` + `DP_EXT_IRQ`-only).
> - **Event-driven 3-state WAN status LED (`v0.7-3`, patch `0023`):** `white:wan`
>   (physically green) and `amber:wan` (physically amber/orange) are controlled by
>   `/usr/libexec/ax23-wan-led` via `netifd` iface hotplug (`ifup`/`ifdown`/`ifupdate`/`iflink`)
>   and `START=97` boot init with zero polling: cable unplugged (`carrier=0`) turns both
>   LEDs off, cable plugged without a WAN IP (`carrier=1`, WAN down) lights solid amber,
>   and WAN up lights solid green.
> - **Memory headroom (`v0.7-1` / `v0.7-3`):** Reclaiming `tz_apps`, `bootloader`, and
>   `sbl` from `reserved-memory` (+7 MiB) and stripping unused USB/RTC/ext4 packages leaves
>   `MemTotal = 186.77 MiB` and **~55-65 MiB available RAM** at steady state with both
>   Wi-Fi 6 APs, LuCI, and SSH active. A 19.5-hour burn-in (53 samples at 15-min intervals)
>   confirmed zero memory leak (`oom_kill=0`, `allocstall_dma=0`, `pgscan_direct=0`,
>   6-7 contiguous 4 MiB blocks free). Byte-level ELF/MDT and DTB inspection confirmed
>   `wcss@4b000000` must remain at 48 MiB (`0x3000000`).
> - **Persistent NAND & A/B `sysupgrade` (`v0.7` -> `v0.7-3`):** Native LuCI A/B
>   `sysupgrade` (with Keep settings enabled) completed cleanly across upgrades. Legacy
>   default Wi-Fi and WAN LED entries are migrated automatically while custom LED
>   entries stay untouched, and the previous slot remains intact as fallback. Stock TP-Link
>   HTTP recovery was also verified from OpenWrt.
>
> See [`docs/TESTING.md`](docs/TESTING.md) for the full hardware test log and
> [`docs/BUILD.md`](docs/BUILD.md) for build instructions.


<div align="center">
  <img src="docs/img/IMG_20250218_223854_762.jpg" alt="Archer AX23 v2.0 board overview" width="650">
  <p><strong>Archer AX23 v2.0 PCB overview</strong> - Photo credit: <a href="https://forum.openwrt.org/u/nihilokrat">Nihilokrat</a> via OpenWrt forum thread <a href="https://forum.openwrt.org/t/adding-openwrt-support-for-tp-link-archer-ax23v2/225168">t/225168</a></p>
</div>


## Why this exists

The AX23 v2 uses a Qualcomm IPQ5018, 256 MB of RAM and a QCN6122-class
5 GHz radio. The related AX55 v1 has 512 MB of RAM and an RTL8367S
switch. Static analysis of the AX23 v2 OEM `qca-ssdk.ko` detection
routine and the upstream `rtl8365mb` register definitions identifies
its switch as the RTL8367S-VB family D device, chip ID `0x6642`.

This tree carries the project's pre-v7/v7 ten-patch series based on
OpenWrt PR #19644. A third party reported a stable SGMII link, VLAN
bridging and clean reboots on an EX511 v2 with the same switch ID.
The AX23 v2 has separate hardware results described below;
the EX511 v2 report does not validate this board.

<div align="center">
  <img src="docs/img/hardware-topology.svg" alt="Hardware topology: IPQ5018 SoC connected via HSGMII 2.5G to the RTL8367SC switch, which exposes 5 Ethernet ports; both radios connect to the SoC; NAND below">
</div>

## Repository layout

| Path | Contents |
|---|---|
| `docs/HARDWARE.md` | SoC, RAM, flash, switch, radios, GPIO map, NAND partition layout |
| `docs/BUILD.md` | How to reproduce the build from this tree |
| `docs/DEVICE-TREE.md` | Walkthrough of the device tree and the decisions behind it |
| `docs/RESEARCH.md` | Vendor firmware / kernel module analysis that informed the port |
| `docs/FIRMWARE-EXTRACTION-METHOD.md` | How the vendor firmware image itself was unpacked (signature, decryption, UBI/FIT/SquashFS) - the pipeline that made `RESEARCH.md` possible |
| `docs/TESTING.md` | What has and hasn't been tested, and how to test it |
| `docs/KNOWN-ISSUES.md` | Open problems, unknowns, and licensing notes |
| `docs/archer-ax23-v2-port-status.md` | Point-in-time status snapshot with evidence tags |
| `docs/CREDITS.md` | Who wrote what - this project's own work vs. carried-in third-party patches |
| `docs/CONTRIBUTION-INVENTORY.md` | Patch-by-patch disposition of the `v0.6-wifi-integration` series and the 27-patch reference tree |
| `tests/host/` | Host-side `ath11k` and Q6 multi-PD source/model regression checks (not hardware tests) |
| `target/` | DTS, image definition snippet, and carried-in switch driver patches for this device |
| `patches/` | Locally maintained patches applied manually during the build, including ath11k caldata and AX23 v2 board defaults |

## What is and isn't here

**Included:** our own device tree, our own image definition and caldata hotplug patch,
documentation, and OEM-vs-OpenWrt comparisons - each conclusion tagged with where it
came from (GPL source, vendor firmware inspection, upstream code, or our own testing).
The `rtl8365mb` switch driver patches under `target/linux/generic/pending-6.18/` are
**not this project's own work** - they are carried in from upstream patch submissions
by their original authors; see `docs/CREDITS.md` for who wrote what. This repo also
includes a method-level description of how the vendor firmware image was unpacked (see
`docs/FIRMWARE-EXTRACTION-METHOD.md`) - described at the mechanism level, without any
recovered key material.

**Not included, on purpose:** OEM firmware images, decrypted rootfs, partition dumps,
config backups, any keys/credentials/tokens, personal data, or logs containing real
MAC addresses or other identifiers. GPL coverage of the kernel and some drivers does
not extend to the rest of the vendor firmware, so none of that is redistributed here.
See `docs/KNOWN-ISSUES.md` for a specific note on GPL source completeness for one
vendor-supplied kernel module.

## Hardware support matrix (summary)

| Component | Status |
|---|---|
| Boot & NAND persistence | `[VERIFIED]` on physical hardware. RAM boot via U-Boot/TFTP validated through v0.5. Persistent NAND boot (`squashfs-factory.ubi`), A/B slot switching (`tp_boot_idx`), native LuCI A/B `sysupgrade` (`v0.7` -> `v0.7-1`, patch `0021`), and TP-Link HTTP recovery are all confirmed on physical hardware |
| Ethernet switch (RTL8367 family D) | `[VERIFIED]` / `[REPORTED]`. Switch detected as RTL8367S-VB (`0x6642`), 2.5 Gbps HSGMII trunk locks at ~2.56 s across cold and soft reboots (patch `0006` + `777-01..10`). LAN-to-WAN routing with DHCP validated at 420-445 Mbps down (CPU-only, pre-NSS) |
| Default network roles | `[VERIFIED]` on physical hardware. `lan1`-`lan4` grouped in `br-lan`, `wan` on WAN port; `tp_data` mounts automatically in preinit and assigns factory MACs (`br-lan` = `label_mac`, `wan` = `label_mac + 1`) |
| 2.4 GHz and 5 GHz Wi-Fi | `[VERIFIED]` on physical hardware (`v0.6` / `v0.7` / `v0.7-2`). Both `IPQ5018` (2.4 GHz, `label_mac - 1`) and `QCN6122` (5 GHz, `label_mac - 2`, HE80, `26.00 dBm`) run live APs simultaneously in `fw_mem_mode = 2` using `0:ART`-derived `board-2.bin`. With `ax23-radio` (`DP_EXT_IRQ` + `ce1`/`ce2` on `CPU1`) + Software Flow Offloading + `packet_steering=2`, 5 GHz hits 470-480 Mbps down / 230-250 Mbps up (pre-NSS) |
| Memory headroom (256 MB RAM) | `[VERIFIED]` on physical hardware (`v0.7-1` / `v0.7-2`). `MemTotal` is 186.77 MiB after reclaiming 7 MiB from unused `reserved-memory` nodes (`tz_apps`, `bootloader`, `sbl`). Steady-state `MemAvailable` sits around 55-65 MiB with both Wi-Fi 6 APs, LuCI, and SSH running; 19.5-hour burn-in (53 samples, `oom_kill=0`, `allocstall_dma=0`) and 3x `wifi reload` checks confirmed no leak |
| LEDs / buttons | `[VERIFIED]` on physical hardware (`v0.7-3`). All 7 LEDs are `GPIO_ACTIVE_HIGH`; physically the normal front LEDs are green (DTS/sysfs currently uses `white:*` labels) and the WAN globe also has an amber LED (`amber:wan`). `white:lan` stays solid ON via `01_leds` (patch `0005`), `white:wlan2g` and `white:wlan5g` are bound dynamically via DT OF-aliases (`ax23-radio`, default `led_mode='link'`, optional `'activity'`), and `white:wan` / `amber:wan` use 3-state event-driven hotplug (patch `0023`: OFF when unplugged, amber when link is up without WAN IP, green when WAN is up) |
| MAC address assignment | `[VERIFIED]` on physical hardware. Factory MAC is read from `/tmp/tp_data/default-mac` during preinit (`br-lan` = base, `wan` = base + 1, 2.4 GHz = base - 1, 5 GHz = base - 2) |

The OEM running configuration uses a forced speed of 2500, and a 312.5 MHz
UNIPHY/GMAC clock was measured on stock hardware. Its DTB also contains
`phy-mode = "sgmii"`. The HSGMII 2.5 Gbit/s CPU trunk is confirmed from four
independent sources; see [`docs/DEVICE-TREE.md`](docs/DEVICE-TREE.md) for details.

## Related upstream discussion

- OpenWrt forum thread `t/254876` - active development thread for this port (v0.2 onward), including hardware test results from community tester Veraxis.
- OpenWrt forum thread `t/249493` - UART access and OEM DTB extraction by community member `vram`.
- OpenWrt forum thread `t/225168` - earlier AX23 v2 support discussion.

See `docs/CREDITS.md` for the origin of the `rtl8365mb` switch driver patches used here.

## License

Code in `target/` follows the licensing of the OpenWrt tree it patches (GPL-2.0-or-later
unless otherwise noted in the file, and unless otherwise noted in `docs/CREDITS.md` for
carried-in third-party patches). Documentation in `docs/` is original work by the
repository author, except where it describes or credits someone else's work.

## Additional v0.7 / v0.8 references

See [v0.7 build, controls and rollback](docs/V07.md), [source comparison](reports/AX23-V06-WORKING-VS-STANDALONE.md), [hardware test plan](reports/AX23-V07-HARDWARE-TEST-PLAN.md) and [v0.8 NSS feasibility](reports/AX23-V08-NSS-FEASIBILITY.md).
