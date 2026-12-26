# TP-Link Archer AX23 v2 - OpenWrt port (work in progress)

[![OpenWrt target: qualcommax/ipq50xx](https://img.shields.io/badge/OpenWrt-qualcommax%2Fipq50xx-0088CC?logo=openwrt&logoColor=white)](docs/HARDWARE.md)
[![License: GPL v2](https://img.shields.io/badge/license-GPL--2.0-8B8B8B.svg)](LICENSE)

This repository tracks an in-progress OpenWrt port for the **TP-Link Archer AX23 v2**
(hardware version `v2.0`, Qualcomm IPQ5018 / 256MB RAM - not to be confused with the
AX23 v1, which is MediaTek MT7621-based and already officially supported by OpenWrt).

> **Status (2026-12-10, nss branch):** This branch integrates the wired NSS/ECM stack on top of the non-NSS `main` baseline (v0.7-4 + PR #7 Mixed-Control). `main` stays on the clean, upstreamable non-NSS base (also the best daily driver for 500 Mbps lines: 470-490 Mbps 5 GHz and ~65-70 MiB available RAM), while the nss branch tracks wired NSS beta releases and v0.8.1 Wi-Fi offload work.
>
> Both retail Archer AX23 v2 (RTL8367S family C, `0x6367`) and Archer AX21 v5 (FCC ID 2BH7FAX53, RTL8367S-VB family D, `0x6642`) are hardware-validated with LuCI, SSH, 2.5 Gbps HSGMII switch trunk, dual-radio Wi-Fi 6 (IPQ5018 2.4 GHz + QCN6122 5 GHz), front panel LEDs (`kmod-ledtrig-network` for `lan1`-`lan4` via patch 0025, dynamic Wi-Fi LEDs via `ax23-radio`, event-driven 3-state WAN status via patch 0023), DT-based QCN6122 IRQ pinning, native A/B `sysupgrade` via LuCI, and the PR #7 `ath11k` TX publication fix (0026) and `tx_resource_stats` diagnostics (0027).
>
> What is verified on hardware:
> - **Wired NSS/ECM on the nss branch (v0.8-beta and v0.8-1-beta):** Hardware-validated on both AX23 v2 (family C) and AX21 v5 (family D, Veraxis) using `NSS.FW.12.2-156-MP.R`, the `rtl8365mb-8021q` DSA tagger, `luci-app-nss`, 8 MiB `nss@40000000`, and `coherent_pool=2M`. On 1 Gbps symmetrical fiber (Veraxis, AX21 v5, v0.8-beta), wired routing hits **936 Mbps down / 964 Mbps up** (14 ms ping, 0.5 ms jitter, 99.8% TX/RX offload, 1% NSS core0 load), confirming family D + patch 783 on real hardware. On AX23 v2 (500 Mbps ISP), v0.8-1-beta (combining wired NSS with PR #7 0026/0027 and ring 4096) hits **490-500 Mbps wired**, passes real 15 s cold-boots, and completed a 20.1-hour continuous burn-in averaging **45.12 MiB** available RAM with 0 errors and 0 OOM kills. While `wifi_offload=0`, 5 GHz WAN throughput sits around 120-160 Mbps; PR #8 (preserve explicit `nss.general.enabled='0'` on `sysupgrade`), PR #9 (abort takeover if `switch_to_8021q` fails), and `qca8337-nss`/`rtl8367s-nss` staging are merged and host-tested on this branch.
> - **v0.8.1 Wi-Fi offload research (Issue #10):** Veraxis ran the first UART + TFTP RAM-only image (`v0.8.1-refb-ramtest-1`) on his AX21 v5 (family D): `qcom_q6v5_wcss_sec` + Candidate A 48 MiB DT + wired NSS + both `ath11k` radios came up cleanly (`SUMMARY: failures=0`, 54.6 MiB `MemAvailable` in initramfs with `wifi_offload=0` and APs disabled), but `/etc/init.d/nss` auto-loaded `ath11k` during boot so neither pre-`ath11k` M1 nor verbose `debug_mask=0x61` QMI traces were captured. Separately, a squashfs trial (`v0.8.1-alpha1`) with `Keep settings` (APs enabled) on the project owner's AX23 v2 (family C) hit a ~17-20 s reset loop and was recovered cleanly via stock TP-Link HTTP recovery. A second RAM-only diagnostic image, `v0.8.1-refb-ramtest-2` (Stage 4a manual-activation gate by @john35413, do not flash to NAND), passed all 22/22 offline gates and is published awaiting UART + TFTP testing.
> - **Dual-radio Wi-Fi 6 and PR #7 TX fixes (v0.6 through v0.7-4 + PR #7 on `main`):** Both radios run cleanly in `fw_mem_mode = 2` with `0:ART`-derived `board-2.bin` files, matching stock TX power (26.00 dBm on 5 GHz HE80, 19.00 dBm on 2.4 GHz) and factory MAC offsets (`label_mac - 1` and `- 2`). Patch 0008 sets `DP_TX_COMP_RING_SIZE_LOWMEM = 4096` (+128 KiB/radio, `max_order = 6`), while PR #7 adds 0026 and 0027 (`tx_resource_stats`). On AX23 v2 (`main`, Slot 0), Mixed-Control hit **490 Mbps** on Fast.com and **444 Mbps avg / 469 Mbps peak** on `iperf3 -R -t 20 -P 4` (0 retransmits, `tx_idr[0] peak=1496/4094`, `full=0`).
> - **Non-NSS performance and tuning (`main`, patches 0019-0027 + `ax23-radio`):** DT-based QCN6122 IRQ affinity (`DP_EXT_IRQ` + `ce1`/`ce2` on CPU1, with Linux 6.18 GIC-400 `/proc/interrupts` fallback and single-CPU rollback), Software Flow Offloading, and `packet_steering=2` deliver **470-490 Mbps** 5 GHz on a 500 Mbps line and **763/663 Mbps wired, 514/570 Mbps 5 GHz, and 188/181 Mbps 2.4 GHz** on 1 Gbps fiber (Veraxis, v0.7-4 on AX21 v5, pre-NSS). Patch 0024 (`0958a` by Stanislaw Pal / kuncy7) keeps IEEE 802.3x PAUSE frames (`0x8808`) out of the DSA RX path.
> - **Front panel LEDs (patches 0023 + 0025 + `ax23-radio`):** `white:lan` uses kernel `kmod-ledtrig-network` (`mode="link"`) to track physical `lan1`-`lan4` carrier without lighting up for Wi-Fi-only clients. `white:wan` (physically green) and `amber:wan` (physically amber/orange) are driven by `/usr/libexec/ax23-wan-led` via `netifd` iface hotplug (zero polling: OFF when unplugged, amber when link is up without WAN IP, green when WAN is up).
> - **Persistent NAND and A/B `sysupgrade`:** Native LuCI A/B `sysupgrade` (with Keep settings enabled) completed cleanly across upgrades from v0.7 through v0.8-1-beta, automatically migrating legacy default LED entries while leaving the previous slot intact as fallback. Stock TP-Link HTTP recovery was also verified from OpenWrt.
>
> See [`ROADMAP.md`](ROADMAP.md) for current branch policy and v0.8.1 Wi-Fi offload progress,
> [`docs/RFC.md`](docs/RFC.md) for the step-by-step persistent NAND flashing, A/B boot slot,
> watchdog, and recovery guide, [`docs/TESTING.md`](docs/TESTING.md) for the full hardware test log,
> and [`docs/BUILD.md`](docs/BUILD.md) for build instructions.

## Tested versions: RAM and throughput comparison

> Note: These stacks are **not comparable 1:1**. They use different kernels
> (Linux 6.18.55 vs vendor QSDK 11.4), different memory accounting (`MemAvailable`
> vs BusyBox `free` `-/+ buffers`), and different offload stacks (wired-only NSS vs
> vendor full NSS/Wi-Fi vs CPU Software Flow Offloading). All numbers are listed
> side by side so you can see where each tested stack stands on 256 MiB hardware.

| Build / stack | Kernel & offload | Measured free / available RAM (real numbers) | Measured throughput & notes |
|---|---|---|---|
| **v0.8-beta / v0.8-1-beta** (nss branch, wired NSS enabled) | OpenWrt Linux 6.18.55, NSS/ECM wired (`NSS.FW.12.2-156-MP.R`, `rtl8365mb-8021q`, `wifi_offload=0`, 8 MiB `nss@40000000`, `coherent_pool=2M`, ring 4096 + 0026/0027 on v0.8-1-beta) | **~40-48 MiB available** (`MemTotal: 183,008 kB` / 178.72 MiB; v0.8-1-beta 20.1h burn-in avg 45.12 MiB, range 33.69-52.09 MiB; post-cold-boot 52.36 MiB; v0.8-beta initramfs 31 MiB with 34.6 MiB in `shared`) | AX21 v5 (Veraxis, 1 Gbps fiber, family D, v0.8-beta): wired **936/964 Mbps** (14 ms ping, 0.5 ms jitter, 99.8% offload, 1% core0). AX23 v2 (500 Mbps ISP, v0.8-1-beta): wired **490-500 Mbps**; 5 GHz WAN **120-160 Mbps** (expected while `wifi_offload=0`), local 5 GHz `iperf3` 412 Mbps TCP / 91.6 Mbps UDP (`tx_idr[0] peak=1575/4094`, `full=0`). Cold-boot and burn-in leak-free |
| **Stock TP-Link v1.1.2** (vendor OEM firmware) | Vendor QSDK 11.4 (different kernel/driver stack, NSS + ECM + vendor Wi-Fi offload + OEM UI) | **~70 MiB free** (`total 198,032 KiB` / 193.39 MiB; `-/+ buffers` free `72,488 KiB` / 70.79 MiB; raw `MemFree` `67,324 KiB` / 65.75 MiB) | Vendor baseline (2.4 GHz 24 dBm, 5 GHz 26 dBm, Max Stations: 128). Different kernel and memory accounting; listed as hardware reference only |
| **v0.7-4 + PR #7 (Mixed-Control)** (non-NSS `main`, 0026/0027) | OpenWrt Linux 6.18.55, non-NSS, Software Flow Offloading + `packet_steering=2` + `ath11k` TX ring 4096 + 0026/0027 | **~65-70 MiB available** (`MemTotal: 191,256 kB` / 186.77 MiB; v0.7-4 steady-state 63-66 MiB; Mixed-Control measured 75.69 MiB idle and 71.27 MiB after 1.04 GB `iperf3` load with both Wi-Fi 6 APs, LuCI, and SSH) | AX23 v2 (500 Mbps ISP): 5 GHz **490 Mbps** Fast.com, **444 Mbps avg / 469 Mbps peak** `iperf3 -R -P 4` (0 Retr, `peak=1496/4094`, `full=0`). AX21 v5 (Veraxis, 1 Gbps fiber, v0.7-4): wired **763/663 Mbps**, 5 GHz **514/570 Mbps**, 2.4 GHz **188/181 Mbps** |


<div align="center">
  <img src="docs/img/IMG_20250218_223854_762.jpg" alt="Archer AX23 v2.0 board overview" width="650">
  <p><strong>Archer AX23 v2.0 PCB overview</strong> - Photo credit: <a href="https://forum.openwrt.org/u/nihilokrat">Nihilokrat</a> via OpenWrt forum thread <a href="https://forum.openwrt.org/t/adding-openwrt-support-for-tp-link-archer-ax23v2/225168">t/225168</a></p>
</div>


## Why this exists

The AX23 v2 uses a Qualcomm IPQ5018, 256 MB of RAM, and a QCN6122-class
5 GHz radio. The related AX55 v1 has 512 MB of RAM and an RTL8367S
switch. Static analysis of the AX23 v2 OEM `qca-ssdk.ko` detection
routine and runtime MDIO probes on retail hardware show that TP-Link
ships two switch batches under this platform: RTL8367S (family C, chip ID
`0x6367`) and RTL8367S-VB (family D, chip ID `0x6642`).

This tree carries the project's pre-v7/v7 ten-patch series based on
OpenWrt PR #19644, which handles both families. A third party reported a
stable SGMII link, VLAN bridging and clean reboots on an EX511 v2 with
the `0x6642` switch ID. The AX23 v2 and AX21 v5 have separate hardware
results described below; the EX511 v2 report does not validate this board.

<div align="center">
  <img src="docs/img/hardware-topology.svg" alt="Hardware topology: IPQ5018 SoC connected via HSGMII 2.5G to the RTL8367S / RTL8367S-VB switch, which exposes 5 Ethernet ports; both radios connect to the SoC; NAND below">
</div>

## Repository layout

| Path | Contents |
|---|---|
| `ROADMAP.md` | Branch policy (`main` vs nss), current baselines, and v0.8.1 Wi-Fi offload progress |
| `docs/HARDWARE.md` | SoC, RAM, flash, switch, radios, GPIO map, NAND partition layout |
| `docs/BUILD.md` | How to reproduce the build from this tree |
| `docs/RFC.md` | Safe persistent NAND flashing, A/B boot slots, boot watchdog (v0.6+), native `sysupgrade` (v0.7+), and recovery guide |
| `docs/DEVICE-TREE.md` | Walkthrough of the device tree and the decisions behind it |
| `docs/RESEARCH.md` | Vendor firmware / kernel module analysis that informed the port |
| `docs/FIRMWARE-EXTRACTION-METHOD.md` | How the vendor firmware image itself was unpacked (signature, decryption, UBI/FIT/SquashFS) - the pipeline that made `RESEARCH.md` possible |
| `docs/TESTING.md` | What has and hasn't been tested, and how to test it |
| `docs/KNOWN-ISSUES.md` | Open problems, unknowns, and licensing notes |
| `docs/archer-ax23-v2-port-status.md` | Historical status snapshot with evidence tags |
| `docs/CREDITS.md` | Who wrote what - this project's own work vs. carried-in third-party patches |
| `docs/CONTRIBUTION-INVENTORY.md` | Historical patch-by-patch disposition of the v0.6 series and the 27-patch reference tree |
| `reports/` | Technical reports and audits (`AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`, `AX23-V08-NSS-FEASIBILITY.md`, v0.7 review/test plans) |
| `tests/host/` | Host-side `ath11k`, Q6 multi-PD, LED, radio, and NSS first-boot regression checks (not hardware tests) |
| `tools/` | Build preparation (`prepare-openwrt.sh`, `ensure-build-git-trust.sh`), read-only router diagnostics (`ax23-snapshot.sh`, `ax23-ab-client.py`), and read-only RAM-test FIT tooling (`tools/ramtest/`) |
| `package/` | In-tree packages: `ax23-radio` plus wired NSS packages (`qca-dsa-nss`, `qca-dwmac-nss`, `qca8337-nss`, `rtl8367s-nss`, `nss-tools`, `luci-app-nss`) and their host tests |
| `target/` | DTS (including `ipq5018-nss.dtsi`), image definition snippet, `rtl8365mb` switch patches, wired NSS kernel patches, and qualcommax helpers |
| `patches/` | Locally maintained patches (0001-0028), including caldata, board defaults, UNIPHY preconfig, `ath11k` low-mem/TX publication/diagnostics, Q6 recovery, tuning, A/B `sysupgrade`, LEDs, and wired NSS defaults |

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

## AI assistance

This port was built with AI assistance (Claude and Antigravity) and reviewed and tested by me. Details in [`docs/CREDITS.md`](docs/CREDITS.md).

## Hardware support matrix (summary)

| Component | Status |
|---|---|
| Boot & NAND persistence | `[VERIFIED]` on physical hardware. RAM boot via U-Boot/TFTP validated through v0.8-beta and `v0.8.1-refb-ramtest-1`. Persistent NAND boot (`squashfs-factory.ubi`), A/B slot switching (`tp_boot_idx`), native LuCI A/B `sysupgrade` (v0.7 through v0.8-1-beta, patch `0021`), and TP-Link HTTP recovery (writes Slot 0 / `mtd11` and sets `tp_boot_idx=0`) are all confirmed on physical hardware |
| Ethernet switch (RTL8367S / RTL8367S-VB) | `[VERIFIED]` / `[REPORTED]`. Retail units ship with either RTL8367S (`0x6367`, family C) or RTL8367S-VB (`0x6642`, family D), both handled by `777-01..10` + patch 0006. 2.5 Gbps HSGMII trunk locks at ~2.56 s across cold and soft reboots; patch 0024 (`0958a`) keeps IEEE 802.3x PAUSE frames (`0x8808`) out of the DSA RX path. Wired routing on 1 Gbps fiber hits 763/663 Mbps pre-NSS (v0.7-4) and **936/964 Mbps** with wired NSS (`rtl8365mb-8021q` + patch 783, Veraxis on AX21 v5, v0.8-beta) |
| Default network roles | `[VERIFIED]` on physical hardware. `lan1`-`lan4` grouped in `br-lan`, `wan` on WAN port; `tp_data` mounts automatically in preinit and assigns factory MACs (`br-lan` = `label_mac`, `wan` = `label_mac + 1`) |
| 2.4 GHz and 5 GHz Wi-Fi | `[VERIFIED]` on physical hardware (v0.6 through v0.8-1-beta). Both IPQ5018 (2.4 GHz, `label_mac - 1`) and QCN6122 (5 GHz, `label_mac - 2`, HE80, 26.00 dBm) run live APs simultaneously in `fw_mem_mode = 2` using `0:ART`-derived `board-2.bin`, a 4096-entry TX completion ring (0008), TX publication ordering fix (0026), and `tx_resource_stats` counters (0027). Non-NSS `main` reaches 444-490 Mbps on 500 Mbps ISP (AX23 v2) and 514/570 Mbps 5 GHz / 188/181 Mbps 2.4 GHz on 1 Gbps fiber (AX21 v5). On the wired-only nss branch (`wifi_offload=0`), 5 GHz WAN stays around 120-160 Mbps until v0.8.1 Wi-Fi offload lands |
| Memory headroom (256 MB RAM) | `[VERIFIED]` on physical hardware. Non-NSS `main` (`MemTotal` 186.77 MiB after reclaiming 7 MiB from `tz_apps`, `bootloader`, and `sbl`) keeps ~65-70 MiB available (zero leaks across a 19.5-hour burn-in). Wired NSS on the nss branch (`MemTotal` 178.72 MiB with 8 MiB `nss@40000000`) averages 45.12 MiB available across a 20.1-hour continuous burn-in on v0.8-1-beta (0 errors, 0 OOM kills). Stock TP-Link v1.1.2 (QSDK 11.4) reports ~70 MiB free under different accounting. See the comparison table above |
| LEDs / buttons | `[VERIFIED]` on physical hardware (`v0.7-4`). All 7 LEDs are `GPIO_ACTIVE_HIGH`; physically the normal front LEDs are green (DTS/sysfs currently uses `white:*` labels) and the WAN globe also has an amber LED (`amber:wan`). `white:lan` uses kernel `kmod-ledtrig-network` (`lan(link)` on `lan1`-`lan4`, patch `0025`, stays off when only Wi-Fi is active), `white:wlan2g` and `white:wlan5g` are bound dynamically via DT OF-aliases (`ax23-radio`, default `led_mode='link'`, optional `'activity'`), and `white:wan` / `amber:wan` use 3-state event-driven hotplug (patch `0023`: OFF when unplugged, amber when link is up without WAN IP, green when WAN is up) |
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

See [`ROADMAP.md`](ROADMAP.md), [persistent NAND flashing & recovery RFC](docs/RFC.md), [ath11k TX -ENOSPC root-cause analysis](reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md), [historical v0.7 PR #4 review notes](reports/AX23-V07-PR4-REVIEW.md), [source comparison](reports/AX23-V06-WORKING-VS-STANDALONE.md), [hardware test plan](reports/AX23-V07-HARDWARE-TEST-PLAN.md), and [v0.8 NSS feasibility](reports/AX23-V08-NSS-FEASIBILITY.md).
