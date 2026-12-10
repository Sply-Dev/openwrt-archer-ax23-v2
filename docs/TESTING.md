# Testing status

> **Hardware validation status (2026-12-10):** Both the non-NSS `main` branch (v0.7-4 + PR #7
> Mixed-Control) and the `nss` branch (v0.8-beta / v0.8-1-beta, wired NSS/ECM with `wifi_offload=0`)
> are hardware-validated on physical retail Archer AX23 v2 (RTL8367S family C, `0x6367`) and
> Archer AX21 v5 (FCC ID 2BH7FAX53, RTL8367S-VB family D, `0x6642`). On 1 Gbps symmetrical fiber
> (Veraxis, AX21 v5, v0.8-beta), wired NSS hits 936 Mbps down / 964 Mbps up at 99.8% offload and
> 1% NSS core0 load. On AX23 v2, v0.8-1-beta (wired NSS + PR #7 0026/0027) passed mixed load,
> real 15 s cold-boot, and a 20.1-hour continuous burn-in (45.12 MiB avg available RAM, 0 errors).
> Follow-up fixes on `nss` (PR #8, PR #9, and `6973895`) are host-tested pending the next wired
> hardware build. Under Issue #10 (v0.8.1 Wi-Fi NSS research), Veraxis ran `v0.8.1-refb-ramtest-1`
> on AX21 v5 cleanly (54.6 MiB available post-radio, `wifi_offload=0`), a squashfs trial (`v0.8.1-alpha1`)
> on AX23 v2 hit a ~17-20 s reset loop under `Keep settings`, and the Stage 4a manual-activation
> RAM-only build `v0.8.1-refb-ramtest-2` (22/22 offline gates PASS) is now published awaiting UART + TFTP runs.

The [`archer-ax23-v2-port-status.md`](archer-ax23-v2-port-status.md) file contains
historical review snapshots; this document tracks the active hardware validation log.
For the step-by-step persistent NAND installation, A/B boot slot, boot watchdog, and
HTTP recovery guide, see [`RFC.md`](RFC.md). For branch policy and active v0.8.1 Wi-Fi
offload work, see [`ROADMAP.md`](../ROADMAP.md).

## Tested versions comparison (RAM and throughput)

> Note: These stacks are **not comparable 1:1**. They run different kernels
> (Linux 6.18.55 vs vendor QSDK 11.4), different RAM counters (`MemAvailable` vs
> BusyBox `free` `-/+ buffers`), and different offload paths (wired-only NSS vs vendor
> NSS/Wi-Fi vs CPU Software Flow Offloading). All numbers are listed together so each
> build can be judged in context.

| Tested build | Stack & offload | Real measured free / available RAM | Real measured throughput & stability |
|---|---|---|---|
| **v0.8-beta / v0.8-1-beta** (`nss` branch, wired NSS enabled) | Linux 6.18.55, NSS/ECM wired (`NSS.FW.12.2-156-MP.R`, `rtl8365mb-8021q`, `wifi_offload=0`, 8 MiB `nss@40000000`, `coherent_pool=2M`, plus ring 4096 + 0026/0027 on v0.8-1-beta) | **~40-48 MiB available** (`MemTotal: 183,008 kB` / 178.72 MiB; v0.8-1-beta 20.1h burn-in avg 45.12 MiB, range 33.69-52.09 MiB; post-cold-boot 52.36 MiB; v0.8-beta initramfs 31 MiB with 34.6 MiB `shared`) | AX21 v5 (Veraxis, 1 Gbps fiber, family D, v0.8-beta): wired **936/964 Mbps** (14 ms ping, 0.5 ms jitter, 99.8% offload, `core0 1%`). AX23 v2 (500 Mbps ISP, v0.8-1-beta): wired **490-500 Mbps**, 5 GHz WAN **120-160 Mbps** (expected while `wifi_offload=0`), local 5 GHz `iperf3` 412 Mbps TCP / 91.6 Mbps UDP (`peak=1575/4094`, `full=0`). Real cold-boot and burn-in leak-free (`dmesg_err_cnt=0`) |
| **Stock TP-Link v1.1.2** (OEM firmware) | Vendor QSDK 11.4 (different kernel/driver stack, NSS + ECM + vendor Wi-Fi offload + OEM UI) | **~70 MiB free** (`total 198,032 KiB` / 193.39 MiB; `-/+ buffers` free `72,488 KiB` / 70.79 MiB; raw `MemFree` `67,324 KiB` / 65.75 MiB) | Vendor baseline (`ath0` 2.4 GHz 24 dBm, `ath1` 5 GHz 26 dBm, Max Stations: 128). Recorded live on physical AX23 v2 (2026-11-04) |
| **v0.7-4 + PR #7 (Mixed-Control)** (non-NSS `main`, 0026/0027) | Linux 6.18.55, non-NSS, Software Flow Offloading + `packet_steering=2` + TX ring 4096 + 0026/0027 | **~65-70 MiB available** (`MemTotal: 191,256 kB` / 186.77 MiB; v0.7-4 steady-state 63-66 MiB; Mixed-Control measured `77,504 kB` / 75.69 MiB idle and `72,980 kB` / 71.27 MiB after 1.04 GB `iperf3` load) | AX23 v2 (500 Mbps ISP, Mixed-Control): 5 GHz **490 Mbps** Fast.com, **444 Mbps avg / 469 Mbps peak** `iperf3 -R -P 4` (0 Retr, `peak=1496/4094`, `full=0`). AX21 v5 (Veraxis, 1 Gbps fiber, v0.7-4): wired **763/663 Mbps**, 5 GHz **514/570 Mbps**, 2.4 GHz **188/181 Mbps** |

## Validation matrix

| Component / Function | Status | Evidence / Release |
|---|---|---|
| U-Boot TFTP RAM Boot | `[VERIFIED]` | Clean `bootm` execution from RAM; reached shell (v0.2-v0.8-beta) |
| Switch Discovery & CPU Trunk | `[VERIFIED]` | Both RTL8367S (`0x6367`, family C) and RTL8367S-VB (`0x6642`, family D) probed over MDIO; 2500base-x link up at 2.5 Gbps Full Duplex with flow control |
| UNIPHY PCS preconfig, EXT0/SDS0 trunk | `[REPORTED]` | Trunk locked at 2.56 s, stable for the whole test; 3/3 cold boots and 2/2 soft reboots clean. Source: Veraxis, physical hardware, 2026-11-20 (v0.5) |
| LAN Switch Bridge (`br-lan`) | `[REPORTED]` | Ports `lan1`-`lan4` assigned to `br-lan`; LAN-to-LAN forwarding confirmed with PC (v0.3) |
| LED Polarity & Triggers | `[VERIFIED]` | All 7 LEDs confirmed `GPIO_ACTIVE_HIGH` (v0.4); `white:lan` uses kernel `kmod-ledtrig-network` (v0.7-4), Wi-Fi LEDs use `ax23-radio` (v0.7-2), WAN globe uses 3-state `ax23-wan-led` hotplug (v0.7-3) |
| Direct WAN Connectivity & Factory MAC | `[VERIFIED]` | WAN negotiated 1Gbps/Full; `tp_data` mounts in preinit and reads factory MAC from `/tmp/tp_data/default-mac` (`br-lan` = base, `wan` = base + 1) (v0.4-3 onward) |
| LAN Client NAT (CPU / SFO, non-NSS `main`) | `[VERIFIED]` / `[REPORTED]` | 763/663 Mbps wired, 514/570 Mbps 5 GHz, 188/181 Mbps 2.4 GHz on 1 Gbps fiber (Veraxis, AX21 v5, v0.7-4); 444-490 Mbps 5 GHz on AX23 v2 (Mixed-Control, PR #7) |
| Wired NSS/ECM Offload (`nss` branch) | `[VERIFIED]` / `[REPORTED]` | `NSS.FW.12.2-156-MP.R` + `rtl8365mb-8021q` + patch 783 validated on both family C (AX23 v2: 490-500 Mbps wired, 15 s cold-boot, 20.1h burn-in) and family D (AX21 v5, Veraxis: 936/964 Mbps on 1 Gbps fiber, 99.8% offload, `core0 1%`) (v0.8-beta / v0.8-1-beta) |
| Wi-Fi (2.4 GHz & 5 GHz) | `[VERIFIED]` | Both `phy0` (IPQ5018, `label_mac - 1`, 19 dBm) and `phy1` (QCN6122, `label_mac - 2`, 26 dBm HE80) run simultaneously in `fw_mem_mode = 2` with `0:ART` `board-2.bin`, ring 4096, and PR #7 0026/0027. Full speed on non-NSS `main`; 120-160 Mbps WAN ceiling while `wifi_offload=0` on `nss` (v0.8.1 Wi-Fi offload in progress) |
| Persistent NAND & A/B `sysupgrade` | `[VERIFIED]` | Flashed `squashfs-factory.ubi` with bit-perfect readback, live LuCI A/B `sysupgrade` across v0.7 -> v0.8-1-beta with Keep settings, `ax23-boot-watchdog`, and TP-Link HTTP recovery all verified on physical hardware |
| Memory headroom (256 MB RAM) | `[VERIFIED]` | Non-NSS `main`: `MemTotal` 186.77 MiB, ~65-70 MiB available (19.5h burn-in clean). Wired NSS (`nss` branch): `MemTotal` 178.72 MiB, 45.12 MiB avg available across 20.1h continuous burn-in (`dmesg_err_cnt=0`, `oom_kill=0`) |

## Hardware test log by release

### v0.2 (2026-11-10): Initial RAM boot
- U-Boot serial console access verified via UART (115200 8N1, 1.8V).
- Initramfs FIT image loaded via TFTP and executed with `bootm`.
- Linux kernel 6.18.55 booted to an interactive OpenWrt shell.
- RTL8367S-VB switch detected over MDIO; 2.5 Gbps CPU link established.

### v0.3 (2026-11-12): LAN bridge and forwarding
- Patch `0002` applied to configure default interface roles.
- `br-lan` bridge correctly grouped `lan1` through `lan4`.
- A PC connected to physical LAN ports received link, entered forwarding state, and verified bidirectional LAN-to-LAN packet traffic.

### v0.4 (2026-11-13): LED polarity correction
- Corrected all 7 LED nodes from `GPIO_ACTIVE_LOW` to `GPIO_ACTIVE_HIGH` in the DTS based on stock device tree registers (`flags 00 00 00 00`).
- Hardware verification confirmed LEDs stay off upon boot and correctly respond to active events without inverted behavior.

### v0.4-2 (2026-11-14): WAN negotiation, ping, and LED triggers
- Patch `0005` added `netdev` LED triggers for LAN and WAN in `board.d/01_leds`.
- Connecting a PC to LAN caused the LAN LED to illuminate and blink with traffic.
- Connecting an upstream modem/router to WAN caused the white WAN LED to illuminate.
- The WAN interface negotiated 1Gbps/Full link.
- ICMP ping test from the router console (`ping -c 6 1.1.1.1`) passed with 6/6 packets received, 0% loss, ~10ms latency.
- Factory MAC address fell back to U-Boot default (`00:11:22:33:44:56`) due to a preinit mount failure. Manual investigation confirmed `tp_data` held valid data and `default-mac` matched the router's bottom label.

### v0.4-3 (2026-11-15): Preinit mount fix and factory MAC validation
- Root-caused the preinit mount failure: a leftover `09_mount_tp_data.orig` patch backup file was being sourced alphabetically after `09_mount_tp_data`, silently redefining the preinit function without the AX23 v2 case.
- Removed `.orig` and added `.gitignore` rules.
- Hardware verification confirmed that `tp_data` mounts automatically at boot without manual intervention.
- `ip link show br-lan` showed factory MAC `78:20:51:xx:xx:78` (matching router label).
- `ip addr show wan` showed factory MAC `78:20:51:xx:xx:79` (`base + 1`).
- WAN link negotiation and external ping to 1.1.1.1 were re-verified clean.

### v0.5 (2026-11-20): UNIPHY PCS preconfiguration

Source for every result in this section: Veraxis, physical hardware, 2026-11-20
(OpenWrt forum thread `t/254876`).

**What changed:** patch `0006` adds `qca_uniphy_pcs_preconfig()`, called at GMAC probe
time. It is a manual rebase of openwrt/openwrt#26597 (Johan Alvarado, `c127dev`), which
was previously tested on family C hardware (MR80X v2, AX55 v1, H3C RC3000 v3) and had
not been tested on family D with an HSGMII 2.5G trunk before this project. The family D
re-latch worker (`777-08`) is unchanged and remains active as a fallback; it was not
replaced and not tested as an alternative to the preconfig.

**Why:** on IPQ5018 the UNIPHY is only programmed to the target PHY mode (`2500base-x`
for this device's HSGMII trunk) on the first `ndo_open` of the Ethernet interface. The
RTL8367S-VB brings up its own SerDes about 2 seconds earlier, during probe, and trains
against whatever the bootloader left behind rather than the rate OpenWrt wants.

**Results:** `[REPORTED]` by Veraxis on physical hardware (EXT0/SDS0 trunk). The tester
device is an Archer AX21 v5 (US variant) that identifies as AX23 v2 hardware; the
boot log shows `Machine model: TP-Link Archer AX23 v2` and an RTL8367S-VB switch. This
project has not compared that unit against a retail AX23 v2 board, so the result is
tagged for the tester's unit.
- The 2.5G CPU-to-switch trunk locked at 2.56 s and stayed stable for the whole test.
- 3/3 cold boots (power unplugged) and 2/2 soft reboots were clean. This closes the
  timing race that was the open item of v0.5. Cold boots are historically the main
  problem on IPQ5018 devices, which often fail to synchronize the SerDes.
- LAN-to-WAN works: automatic DHCP, real web page loads, and an OpenSpeedTest run
  (2026-11-20, 9:46 AM EST) of 444.95 Mbps down / 100.35 Mbps up / 12.0 ms ping /
  1.00 ms jitter. The tester's own experience is that 400-500 Mbps is typical for
  IPQ5018 devices without NSS, so the download figure is plausible. The tester does not
  fully trust the upload figure: their ISP upload speed fluctuates with time of day, so
  it reflects the connection rather than the router. The client used automatic DHCP
  from the router for all runs.
- A brief `lan1` link bounce between 65 s and 73 s is standard Gigabit auto-negotiation
  on the physical RJ45 port combined with the bridge STP delay. It is expected
  behavior and does not affect the user.

**Status correction:** the v0.5 entry previously read `[OPEN]` ("not yet validated on
physical hardware"). It is now `[REPORTED]` as described above (third-party hardware result, not a
command run by this project).

**Possible optional future work:** formal multi-client throughput under load (iperf3).
This is not a blocker.

### v0.6 (2026-11-28): Dual-radio Wi-Fi 6 bring-up & first persistent NAND boot

Source: project owner, physical retail TP-Link Archer AX23 v2 (2026-11-28).

- **NAND write & readback:** Flashed `squashfs-factory.ubi` to `mtd11` (Slot 0) while running stock firmware on `mtd12` (Slot 1), verified bit-perfect readback on both `vol-kernel.ubifs` and `vol-rootfs.ubifs`, and switched `tp_boot_idx` from `1` to `0`.
- **Dual-radio Wi-Fi (`ath11k`, `fw_mem_mode = 2`):** Both `phy0` (`c000000.wifi`, IPQ5018 2.4 GHz, `label_mac - 1`, `19.00 dBm` on ch 1) and `phy1` (`b00a040.wifi`, QCN6122 5 GHz, `label_mac - 2`, `26.00 dBm` on ch 149 `HE80`) brought up live APs simultaneously (`hostapd` `AP-ENABLED` in ~1 s each, country `BR`). Matching the stock 26 dBm TX power confirmed that `0:ART`-derived `board-2.bin` calibration and regdomain handling work on real hardware without hitting the 13 dBm fallback cap.
- **Baseline performance (stock OpenWrt defaults, pre-tuning):** Wired NAT reached 420 Mbps down / 280 Mbps up (4 ms unloaded / 26 ms loaded latency on a 500 Mbps ISP line). 5 GHz Wi-Fi started at 250 Mbps (single-core IRQ bottleneck on `CPU0`); 2.4 GHz HE20 reached 84 Mbps (286.7 Mbit/s PHY, HE-MCS 11 NSS 2).
- **Stability & leak check:** Controlled 3x `wifi reload` test from a clean boot showed no per-reload memory leak (`30,684` -> `30,684` -> `30,628 kB` available, within noise). A 14-hour overnight burn-in (`13h 57m 41s` uptime, load `0.03, 0.01, 0.00`) completed with zero crashes or OOMs.

### v0.7 & v0.7-1 (2026-11-29): Tuning, +7 MiB RAM reclaim & native A/B `sysupgrade`

Source: project owner, physical retail TP-Link Archer AX23 v2 (2026-11-29), preceded by a 10/10 QEMU BusyBox `ash` validation gate for `platform.sh` and boot scripts.

- **IRQ balancing & network tuning (patches `0018`, `0019`):** `ax23-smp-affinity` automatically pins QCN6122 IRQs to `CPU1` at boot. Combined with Software Flow Offloading and Packet Steering, 5 GHz Wi-Fi throughput jumped from 250 Mbps to **480 Mbps down / 230 Mbps up** (10 ms unloaded / 20 ms loaded latency, saturating the 500 Mbps ISP link without NSS).
- **Front panel LEDs (updated patch `0005`):** Removed broken `phy0tpt`/`phy1tpt` triggers from DTS and set `white:lan`, `white:wan`, `white:wlan2g`, and `white:wlan5g` to `netdev` with `mode='link'` only so all 5 front LEDs stay solid ON like stock firmware.
- **VM & RAM headroom (`v0.7-1`, patch `0020` + DTS):** Setting `vm.min_free_kbytes = 8192`, stripping 7 unused packages (`kmod-usb3`, `kmod-usb-dwc3`, `kmod-usb-dwc3-qcom`, `kmod-rtc-pcf8563`, `e2fsprogs`, `kmod-fs-ext4`, `losetup`), and dropping `tz_apps@4a400000` (+4 MiB), `bootloader@4a800000` (+2 MiB), and `sbl@4aa00000` (+1 MiB) from `reserved-memory` raised `MemTotal` to `191,256 kB` (`186.77 MiB`). Steady-state `MemAvailable` sits at **63-65 MiB** (`66,428 kB` / `64.87 MiB` with both Wi-Fi 6 APs, LuCI, and SSH active; `AnonPages` ~5.7 MiB). A 60 s `/proc/meminfo` + `/proc/vmstat` capture confirmed `allocstall=0`, `pgscan_kswapd=0`, and flat `Cached`/`Slab`/`VmallocUsed`.
- **First live A/B `sysupgrade` (patch `0021`) & HTTP recovery:** Stock TP-Link HTTP recovery was confirmed working from OpenWrt. Upgrading `v0.7` (Slot 1 / `mtd12`) to `v0.7-1` (Slot 0 / `mtd11`) directly through LuCI Web UI with *Keep settings* enabled finished in ~48 s, flipped `tp_boot_idx=0`, preserved all Wi-Fi, LED, and network settings, and left `v0.7` intact on Slot 1 as fallback.
- **Public `v0.7-1` build SHA-256 (rebuilt without test-only default password; `unsquashfs` + `diff -rq` verified identical rootfs/DTB/`board-2.bin` except for the removed password script, plus 4/4 host Python checks and QEMU smoke test):**
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb`: `daf8147b2f9ea4fafcc368718bd712016de5c9a85fd99793a98fdf034b9f01c0`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi`: `b7185ca3b30b44fd7b922f5c91e5653340421ebb6051f161717cd8a1ae849bf3`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi`: `9f8ad3b07c74b69f36fb047dfcac919535619e0a90fa0a4f8ba0ba259fb14438`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin`: `d1efedaa874c27359664075e24dc1cc4356bea805d65a6b71b6719ebf27e653a`

### v0.7-2 (2026-11-30): PR #4 integration (`ax23-radio`), GIC-400 fixes & controlled A/B throughput

Source: project owner, physical retail TP-Link Archer AX23 v2 (2026-11-30), integrating @john35413's PR #4 onto v0.7-1.

- **19.5-hour `v0.7-1` burn-in (`[VERIFIED]`):** 53 samples at 15-min intervals (`12h 45m` logged, `19.5h` continuous uptime) confirmed no memory leak: `MemAvailable` averaged `55.89 MiB` across the first 10 samples and `54.56 MiB` across the last 10 (`min 49.4 MiB`, `max 60.8 MiB`, final `56.9 MiB`); `Slab` stayed flat at `26.9-27.1 MiB`, `AnonPages` at `5.5-5.6 MiB`, `Cached` at `31.8 MiB`, `oom_kill=0`, `allocstall_dma=0`, `pgscan_direct=0`, `pgsteal_direct=0`, `compact_fail=0`, `6-7` contiguous 4 MiB blocks free, `53-55 °C`.
- **Dynamic Wi-Fi LEDs & `sysupgrade` migration (`ax23-radio`, patch `0022`):** `ax23-radio` discovers `2g`/`5g` interfaces via DT OF-aliases (`ax23-wifi-2g` / `ax23-wifi-5g`) with `led_mode='link'` solid default (optional `'activity'`). `/etc/uci-defaults/99-ax23-migrate-wifi-leds` cleanly removed legacy `v0.7-1` `led_wlan2g`/`led_wlan5g` entries (`list mode 'link'`) while preserving `led_lan`/`led_wan` and any user-customized LEDs; all 5 front panel LEDs came up solid ON automatically.
- **Two Linux 6.18.55 GIC-400 hardware fixes in `ax23-radio`:**
  - Empty `/sys/kernel/irq/*/chip_name` on GIC-400 (`irq_print_chip()`): added `/proc/interrupts` chip-column fallback while still rejecting non-GIC chips (`GPIO`, etc.).
  - Multi-CPU mask (`0-1`) rejected on rollback write by GIC-400: added single-CPU fallback (`0`) in `restore_irqs()`.
- **Empirical `/proc/interrupts` & rollback validation:** Clean boot with `irq_include_ce='1'` pinned QCN6122 `ce1` (`irq 64`, `hwirq 449`), `ce2` (`irq 65`, `hwirq 450`), and `DP_EXT_IRQ` (`irq 70-75`, `hwirq 455-460`) to `CPU1` (live interrupts observed on `CPU1`), leaving IPQ5018 2.4 GHz `ce1`/`ce2` (`irq 45`/`46`) untouched on `0-1`. Setting `irq_include_ce='0'` + reload returned `RET=0` and rolled `64`/`65` cleanly back to `CPU0` while keeping `70-75` on `CPU1`.
- **Controlled same-boot 5 GHz A/B throughput (Fast.com, 500 Mbps ISP line):**
  - `packet_steering=1` + `DP_EXT_IRQ`-only (`ce1`/`ce2` on `CPU0`): **370 Mbps**
  - `packet_steering=2` (all CPUs) + `DP_EXT_IRQ`-only: **410 Mbps** (+40 Mbps)
  - `packet_steering=2` (all CPUs) + `DP_EXT_IRQ + ce1/ce2` on `CPU1`: **470 Mbps** (+60 Mbps, +100 Mbps total)
  - Updated `patches/0019` (`99-ax23-network-tuning`) to default `packet_steering='2'` when unset (preserving user overrides on `sysupgrade`).
- **Final `v0.7-2` build SHA-256 (clean build without default password; 25/25 host `unittest` `OK`, `check_mpd_recovery` `S1`-`S10` `PASS`, `tools/prepare-openwrt.sh` `PASS`):**
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb`: `179ef9fd21c5fced0706a122fde9714d04e8500b9ad0e84ae6e976f1f41062e2`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi`: `36a31dddeb64ad2e61c6260c16d118e2344cb6d10038b4a320f47850d0a32dad`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi`: `f341678d250164dddebf88238a4ce4233e9d070e5837b163f11ab23f621cb9fd`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin`: `e287b8c51708a283163decfc1ecdea1d1e83bb9e7d256c890de1bf082a4880fd`

### v0.7-3 (2026-11-30): Event-driven WAN status LED (`amber:wan` / `white:wan`) & Q6 memory audit

Source: project owner, physical retail TP-Link Archer AX23 v2 (2026-11-30), upgraded from `v0.7-2` via native LuCI A/B `sysupgrade` (Keep settings enabled).

- **Event-driven 3-state WAN status LED (`patches/0005` + `patches/0023`):**
  - Removed the static `white:wan` `netdev` entry from `01_leds` (`patches/0005`) and added `/usr/libexec/ax23-wan-led`, `/etc/hotplug.d/iface/95-ax23-wan-led`, `/etc/init.d/ax23-wan-led` (`START=97`), and `/etc/uci-defaults/99-ax23-migrate-wan-led` (`patches/0023`).
  - Physically the front panel LEDs are green (with `white:*` sysfs labels) and the WAN globe also has an amber LED (`amber:wan`, GPIO12). To match stock TP-Link behavior without background polling, `ax23-wan-led` uses 3 states driven by `ifup`/`ifdown`/`ifupdate`/`iflink` events and `/sys/class/net/wan/carrier`:
    1. Cable unplugged (`carrier=0`): both LEDs OFF.
    2. Cable plugged without a WAN IP (`carrier=1`, `wan` and `wan6` down): solid amber (`amber:wan` ON, `white:wan` OFF).
    3. WAN up (`carrier=1`, `wan` or `wan6` up): solid green (`white:wan` ON, `amber:wan` OFF).
  - Hardware test on the initial `v0.7-3` build confirmed `99-ax23-migrate-wan-led` removed only the default `v0.7-1`/`v0.7-2` `led_wan` entry while keeping `led_lan` intact, `IRQ 64` and `IRQ 65` pinned to `CPU1` (`1`), `73.60 MiB` available RAM right after boot (`66.01 MiB` after 35 min and 460-520 Mbps Fast.com), and English `ax23-confirm-boot` output. The 3-state carrier-off refinement (`carrier=0` -> OFF) is host-tested (`10/10 OK` in `test_ax23_wan_led.py`) and ready for hardware verification.
- **Boot log `0x8808` check (`[CLOSED / VERIFIED]`):** Checked `/sys/class/net/eth0/statistics/*` after ~5 hours of uptime (`2.98 GB` / `2.52M` packets RX and `2.97 GB` / `2.52M` packets TX): `0` CRC, FIFO, frame, length, missed, over, TX, and collision errors. Confirms `net eth0: non-realtek ethertype 0x8808` (`rtl8_4_read_tag`) is cosmetic IEEE 802.3x PAUSE frame noise on the promiscuous bridge CPU port, not trunk instability.
- **Q6 `wcss@4b000000` (`48 -> 42 MiB`) audit (`[CLOSED: DO NOT REDUCE]`):**
  - Direct ELF32 header inspection of `q6_fw.mdt` + `m3_fw.mdt` (`reloc=False`), compiled DTB, `qcom_q6v5_mpd.c`, and `ath11k/qmi.c` proved the OpenWrt Q6 firmware (`WLAN.HK.2.7.0.1-01744`) loads up to `0x4c4e1000` (`20.88 MiB`, ~5 MiB larger than OEM), places QCN6122 `qcom,bdf-addr` at `0x4d100000`, uses `0x4d140000..0x4df00000` (`13.75 MiB`) for QCN6122 `pd-2` heap, and places `qcom,m3-dump-addr` at `0x4df00000..0x4e000000` (the top 1 MiB of the 48 MiB region).
  - Shrinking `wcss@4b000000` to 42 MiB (`0x4da00000`) would expose active QCN6122 memory and `m3-dump-addr` to Linux RAM. Keeping `wcss@4b000000` at 48 MiB (`0x3000000`, matching upstream `ipq5018-wn-dax3000gr.dts`) is final; current 55-65 MiB steady-state RAM headroom already leaves ample room for `8 MiB` `nss@40000000` in `v0.8`.
- **Updated `v0.7-3` build SHA-256 (3-state WAN LED, clean build without default password; kernel bit-identical to `v0.7-2`; 10/10 `test_ax23_wan_led.py` tests `OK`; `tools/prepare-openwrt.sh` `PASS`):**
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb`: `3c7492160a7d6d1d6de5254422f241d26370dca1651fd16e4869a42f7cc412fb`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi`: `315b6c97d0b4106083b8b18812cad7ce8ad39f413d3d35561359d54d84d65b27`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi`: `d9c0e0a6930de2c580e7d8274078b6e1c28591dd634c38fc17027002cf6abf67`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin`: `0d104da4981b72b4db0e19e2188e652430713d22f37fdb16800afc41a929149e`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2.manifest`: `71e7253cffead7465fce68904ef1cd964530e3cbf92ea61db66c072de6b50050`

### v0.7-4 (2026-12-01): `ath11k` TX ring 4096 (`-28` fix), `stmmac` PAUSE filter (`0958a`), and `kmod-ledtrig-network` LAN LED

Sources: Veraxis (physical Archer AX21 v5, 1 Gbps symmetrical fiber, `v0.7-3` report) and project owner (physical retail Archer AX23 v2, upgraded via native LuCI A/B `sysupgrade` with Keep settings enabled).

- **Multi-unit & FCC ID `2BH7FAX53` confirmation (`[VERIFIED]` / `[REPORTED]`):**
  - Veraxis tested `v0.7-3` on his Archer AX21 v5 (`RTL8367S-VB`, family D `0x6642`, vs. owner's AX23 v2 with `RTL8367S`, family C `0x6367`) on 1 Gbps symmetrical fiber: **600-650 Mbps symmetrical** over Ethernet, **500 Mbps down / 600 Mbps up** over 5 GHz, and **160-180 Mbps symmetrical** over 2.4 GHz (CPU-only, pre-NSS).
  - FCC filing `2BH7FAX53` (original grant `2025-01-06`, C2PC `2025-05-26` / `2025-06-03`) lists both `Users Manual_Archer AX1800_ Archer AX23 _Archer AX20` and `Users Manual_Archer AX53_ Archer AX21` under the same radio grant, with C2PC changes limited to model/product name, RJ45 transformer, and higher-gain antennas.
- **Fix for `failed to transmit frame -28` (`-ENOSPC`) under high-rate downloads (`patches/0008`):**
  - On `v0.7-3`, four 20 s `iperf3 -c 192.168.1.1 -R -t 20 -P 4` runs over 5 GHz reproduced `10` `-28` errors in a 45 ms burst. Both `IPQ5018` and `QCN6122` have `num_tx_rings = 1`, so `DP_TX_COMP_RING_SIZE_LOWMEM = 2048` capped in-flight MSDUs at `2046`, below Q6 `TARGET_NUM_MSDU_DESC = 2500` and `ATH11K_QUEUE_LEN = 4096`.
  - Raised `DP_TX_COMP_RING_SIZE_LOWMEM` to `4096` (+64 KiB DMA order-5 + 64 KiB `kmalloc` order-5 = +128 KiB/radio, `1248 KiB` DMA/radio, `max_order` unchanged at `6`).
  - Hardware retest on `v0.7-4`: three 20 s `iperf3 -c 192.168.1.1 -R -t 20 -P 4` runs over 5 GHz averaged **459 / 498 / 497 Mbps** (peaks **506 / 558 / 536 Mbps**, only `0 / 2 / 4` TCP retransmits) + **460 Mbps** on Fast.com -> **`0` occurrences of `failed to transmit frame -28`**.
- **Fix for `net eth0: non-realtek ethertype 0x8808` log noise (`patches/0024`):**
  - Added `0958a-net-stmmac-dwmac1000-keep-PAUSE-frames-out-of-the-receive-path.patch` by Stanislaw Pal (`kuncy7`), setting `GMAC_FRAME_FILTER_PCF_NOPAUSE` (`PCF=0b01`) in promiscuous mode so IEEE 802.3x PAUSE frames stay in MAC flow control. Hardware retest confirmed **`0` occurrences of `ethertype 0x8808`**.
- **Kernel `kmod-ledtrig-network` LAN LED (`patches/0025`, removed `patches/0005`):**
  - Veraxis reported that enabling 2.4 GHz or 5 GHz Wi-Fi turned on the Ethernet LED (`white:lan`) even with all Ethernet cables unplugged, because `0005` bound `white:lan` to `br-lan` (whose carrier comes up when `phy0-ap0`/`phy1-ap0` join the bridge).
  - Following `mietekn`'s recommendation, switched `led-lan` in the DTS to `linux,default-trigger = "network"` and `mode = "link"` (family `"lan"` is inferred from `function = LED_FUNCTION_LAN`), added `kmod-ledtrig-network` to `DEVICE_PACKAGES`, and added `/etc/uci-defaults/99-ax23-migrate-lan-led` to remove the old `br-lan` UCI entry on `sysupgrade` while keeping custom overrides.
  - Hardware test confirmed `ledtrig_network` registered `lan1`-`lan4` (`LED white:lan - trigger lan(link) attached`), turning `white:lan` OFF immediately when LAN cables are unplugged (even with a Wi-Fi client connected) and solid ON without blinking when a LAN cable is plugged in.
- **Final `v0.7-4` build SHA-256 (clean build without default password; host `unittest`, `check_ath11k_ring_alloc`, `check_ath11k_cleanup`, `check_mpd_recovery` `S1`-`S10`, and `tools/prepare-openwrt.sh` all `PASS`):**
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb`: `13cd4ffe894ceea228fdbe6b76ee8684985410efbfb6d0077f9557e84537d466`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi`: `54b7a898d805e239d13a6cbe016addc44be254029666f74da88572c57ec2cfba`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi`: `bcf27b611d344addefcfad92a116b3930b0726f2d99125a797aee5e9eeaba457`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin`: `9093f66a3c1dd8998379c685bfd78cf77fa95656a9431d507fd6088cd7f88f1f`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2.manifest`: `6b5fe61cce7049f9e3d32a2f74d70aa76dfb741fc1b68ff0b6ac30d1ef6015a9`

### v0.7-4 follow-up & PR #7 / Mixed-Control (2026-12-02 to 2026-12-05): `ath11k` TX publication fix (`0026`) and diagnostics (`0027`)

Sources: Veraxis (`v0.7-4` on physical Archer AX21 v5, `RTL8367S-VB` family D, 1 Gbps symmetrical fiber) and project owner (`Mixed-Control` on physical retail Archer AX23 v2, Slot 0 via LuCI A/B `sysupgrade`).

- **Veraxis `v0.7-4` hardware report on AX21 v5 (2026-12-02, `[REPORTED]`):**
  - Confirmed `kmod-ledtrig-network` (`LED white:lan - trigger lan(link) attached`), zero `ethertype 0x8808` PAUSE noise (`0958a`), and identical 16-partition `/proc/mtd` layout to AX23 v2 (128 MiB ESMT SPI-NAND).
  - Measured throughput (CPU-only, pre-NSS): wired **763 Mbps down / 663 Mbps up**, 5 GHz **514 Mbps down / 570 Mbps up**, 2.4 GHz **188 Mbps down / 181 Mbps up**. Initramfs `free -m`: `191,256 kB` total, `45,144-49,708 kB` available (with ~29 MiB occupied by initramfs rootfs in RAM).
  - Reported that `failed to transmit frame -28` (`-ENOSPC`) still appeared during 1 Gbps forwarded 5 GHz download bursts on v0.7-4 (forwarded WAN -> Wi-Fi traffic has no TCP Small Queues pacing, unlike local router-sourced `iperf3`). An aggressive manual AQL test (`2 2000 5000` / `8000`) dropped throughput to 185 / 10 Mbps and was reverted; see [`reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`](../reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md) for the root-cause analysis by @john35413.
- **PR #7 (`Mixed-Control`, merged at `e8e8ad4`, commits `5c6e150`..`b08c9be`):**
  - Added `patches/0026-ath11k-tx-publication.patch` (moves `atomic_inc(&ar->dp.num_tx_pending)` before TCL descriptor publication and debug `skb` access before DMA mapping) and `patches/0027-ath11k-tx-diagnostics.patch` (adds read-only `tx_resource_stats` per radio in debugfs, separating IDR-full from allocator errors and tracking `used`/`peak`, `dma_fail`, `fifo_full`, `invalid_release`, `unknown_fw`, `unknown_non_fw`).
  - Added host-side verification (`tests/host/check_ax23_tx_resources.py` + `check_ath11k_cleanup.py` update) and read-only testing/RAM-FIT helpers under `tools/` (`ax23-snapshot.sh`, `ax23-ab-client.py`, `ensure-build-git-trust.sh`, `tools/ramtest/*`).
  - Keeps `v0.7-4` non-NSS defaults (`DP_TX_COMP_RING_SIZE_LOWMEM = 4096`, `flow_offloading=1`, `packet_steering=2`).
- **Physical hardware validation (`Mixed-Control`, AX23 v2 Slot 0, 2026-12-05, `[VERIFIED]`):**
  - Preceded by full host test suite (`38/38 unittest`, `check_ax23_tx_resources.py` positive + negative control, `check_ath11k_ring_alloc.py` 10/10, `check_ath11k_cleanup.py`, `check_mpd_recovery.py` `S1`-`S10`), verbatim `.config` / `nm vmlinux` / `ath11k.ko` symbol checks, and a real `qemu-system-aarch64` boot gate.
  - Upgraded via LuCI A/B `sysupgrade` to Slot 0 (`tp_boot_idx=0`), leaving `v0.8-beta` untouched in Slot 1 (`tp_boot_idx=1`). Watchdog auto-confirmed in 85 s.
  - Idle `MemAvailable`: **`77,504 kB` (`75.69 MiB`)** out of `191,256 kB` (`186.77 MiB`).
  - Fast.com (5 GHz, 500 Mbps ISP): **490 Mbps**, `ahb-b00a040.wifi` `peak=1071`, `full=0`, `dmesg` clean, `75,352 kB` available.
  - `iperf3 -c 192.168.1.1 -R -t 20 -P 4` (5 GHz, 1.04 GB transferred): **444 Mbps avg / 469 Mbps peak**, `0` retransmits, `ahb-b00a040.wifi` `tx_idr[0] limit=4094 used=1 peak=1496 full=0 other=0` (`36.5%` of the 4094 pool, clean drain back to `used=1`), `tx_completion[0] dma_fail=0 fifo_full=0 invalid_release=0 unknown_fw=0 unknown_non_fw=0`, `dmesg` clean, post-load `MemAvailable`: **`72,980 kB` (`71.27 MiB`)**.
  - Compiled `Mixed-Control` build SHA-256:
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb`: `6badad900805d9621122a0ec9c3a31e0e02bd3ac64a202de2f25f568b387c6bb`
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi`: `45cf70779c323f2f377d50a1400c875431e5b149873700ed066e2bd4f618bba9`
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi`: `7d3127299cf30a1c8575c21ad27d415597e6b1fc7d8e094b852883260edbd324`
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin`: `02a477899c9fa30367732258d1fd9f37a366180d61bc07b1cbabd898eeb8ae36`

### v0.8-beta (2026-12-04 to 2026-12-05): Wired NSS/ECM pre-release (`wifi_offload=0`, separate NSS branch)

Source: project owner, physical retail TP-Link Archer AX23 v2 (Slot 1, `tp_boot_idx=1`), built from an isolated local NSS branch (28 wired NSS patches, `NSS.FW.12.2-156-MP.R` locally supplied, `rtl8365mb-8021q` DSA tagger, `luci-app-nss`, `nss@40000000` 8 MiB, `coherent_pool=2M`).

- **Stage 4a (`v0.8-rc0` #3) manual arm & ~20h burn-in (`[VERIFIED]`):**
  - Confirmed `coherent_pool=2M` is required for Q6 `mdt_loader` DMA (`512K` fails Q6 boot with `-12`).
  - Live manual NSS arm booted `nss core 0` (`NSS.FW.12.2-156-MP.R`), switched DSA tagger to `rtl8365mb-8021q`, claimed `eth0` data plane, registered all 3 firmware VLAN nodes (`wan`, `br-lan`, `lan3`), and started ECM while both Wi-Fi 6 APs stayed UP (`phy0-ap0` `19 dBm`, `phy1-ap0` `26 dBm`).
  - ~20-hour burn-in (`75+` samples, ~7.90 GiB `eth0_rx`): `MemAvailable` settled at `40,852-43,356 kB` (`39.9-42.3 MiB`), `Slab` flat (`31.6-32.2 MiB`), `AnonPages` flat (`5.7-6.0 MiB`), `oom_kill=0`, `allocstall=0`, `dmesg_err_cnt=0`, `54-55 °C`.
- **Stage 4b (`v0.8-rc1` / published `v0.8-beta`, `[VERIFIED]`):**
  - Auto-boot via LuCI A/B `sysupgrade` brought up both Wi-Fi 6 radios (`[28.35s]` / `[30.08s]`), `nss core 0` (`[30.77s]`), and all 3 DSA VLAN nodes (`[32.07s]`) cleanly; watchdog auto-confirmed in 85 s; `luci-app-nss` live on Overview.
  - **Real cold-boot (15 s unplugged from wall):** Came back cleanly on Slot 1 (`nss-status`: `verdict: OFFLOAD ACTIVE`, `core0 1%`, `heartbeat 1595 pkts/s`, `kernel log: clean`), both Wi-Fi 6 APs up, `MemAvailable = 47,056-51,040 kB` (`45.95-49.84 MiB`).
  - **Measured throughput:** Wired NAT hit **500 Mbps down / 280 Mbps up** (3 ms unloaded / 15 ms loaded latency on 500 Mbps ISP, `eth0` ~87% offloaded, `core0 1%`). 5 GHz Wi-Fi sits at **~120-160 Mbps** (`120 Mbps` on `v0.8-rc1`, `130-160 Mbps` on `v0.8-rc0`) as expected under wired-only `wifi_offload=0` with `flow_offloading=0` and `packet_steering=0`; lifting this ceiling is planned for `v0.8.1` (`ath11k`/`wifili` offload).
  - **Passive burn-in (`v0.8-beta`):** `MemAvailable` avg `39.85 MiB` (range `30.80-45.95 MiB`, steady-state `40.04-45.95 MiB`), `Slab` `29.09-30.65 MiB`, `AnonPages` `5.45-5.50 MiB`, `54-56 °C`, `dmesg_err_cnt=0`.
  - **Published `v0.8-beta` build SHA-256:**
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb`: `2dc0e9737fa6b04aa6dd7d176110d3c08a2bfd7ae08170254ef939dc888e0aeb`
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi`: `d38da088f89621e2ca417da46d24b9a3fe3ccbe9e920db8eb7f157e496979ce6`
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi`: `c90d2d10e7045be0a65522fdeba5f3b80bc35e8a9c429e80dbe30e56d7e3b4f0`
    - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin`: `f4cc0b42481dc25b38d328f2b66b3250347cd814564fe9b9a1f83a8ac990ef4d`
- **Reference stock TP-Link v1.1.2 RAM baseline (`[VERIFIED]` on physical AX23 v2, 2026-11-04):**
  - BusyBox `free` on stock QSDK 11.4 (NSS + ECM + dual Wi-Fi 6 + OEM UI): `total 198,032 KiB` (193.39 MiB), `used 130,708 KiB` (127.64 MiB), `free 67,324 KiB` (65.75 MiB), `buffers 5,164 KiB` (5.04 MiB), `-/+ buffers: 125,544 KiB used / 72,488 KiB free` (**70.79 MiB** / 36.6%).
- **Independent 2nd-unit hardware validation on AX21 v5 (2026-12-06, `[REPORTED]` by Veraxis, forum `t/254876` post #104):**
  - Tested `v0.8-beta` (`initramfs-uImage.itb` over TFTP) on physical Archer AX21 v5 (RTL8367S-VB, family D `0x6642`) on 1 Gbps symmetrical fiber: **936 Mbps down / 964 Mbps up**, 14 ms ping, 0.5 ms jitter (up from 763/663 Mbps CPU+SFO on v0.7-4: +173 Mbps down / +301 Mbps up).
  - First real hardware confirmation of family D (RTL8367S-VB) with `rtl8365mb-8021q` and patch 783: `qca-dsa-nss` created non-colliding firmware VLAN nodes `wan` (`if_num 28 vid 3072`) and `lan1`/`br-lan` (`if_num 29 vid 3088`, `lan1`-`lan4`) on `phys_if 1` (`eth0` 2.5G HSGMII), `nss core 0 booted successfully` (`NSS.FW.12.2-156-MP.R`, `40000000..40800000`) at 25.3 s, and `ECM init complete` at 27.0 s.
  - `nss-status` reported **99.8% TX/RX offload** (`4,340,088` TX / `4,340,081` RX offloaded vs `10,526`/`8,436` host), `core0 1% avg`, `heartbeat 1592 pkts/s`, 49 IPv4 ECM flows, `kernel log: clean`, `OFFLOAD ACTIVE`.
  - Initramfs `free -m` with both Wi-Fi 6 APs enabled: `183,008 kB` total, `31,036 kB` available (with `34,656 kB` in `shared` occupied by the initramfs rootfs in RAM; on NAND squashfs `shared` is ~400 kB, leaving ~45-50 MiB available). Clean 550 s bootlog with `kmod-ledtrig-network` attached and 0 `-28`, `0x8808`, OOM, WARN, or oops entries.

### v0.8-1-beta (2026-12-06 to 2026-12-08): Unified wired NSS/ECM + PR #7 (0026/0027, ring 4096) on `nss` branch

Source: project owner, physical retail TP-Link Archer AX23 v2 (Slot 0, `tp_boot_idx=0`, upgraded via LuCI A/B `sysupgrade` from v0.8-beta in Slot 1, keeping v0.8-beta intact as fallback).

- **Host & Hardened Gate 3 (`[VERIFIED]`):**
  - `check_ath11k_ring_alloc.py`: 10/10 PASS (1248 KiB DMA/radio, `max_order = 6`, misaligned rejected `-22`).
  - `check_ath11k_cleanup.py`: PASS; `check_ax23_tx_resources.py`: positive PASS + negative control `--expect-publication-race` PASS; `check_mpd_recovery.py`: S1-S10 PASS; `unittest`: 38/38 OK (`skipped=11`) at `91ead84` (41 tests after PR #8).
  - Verbatim `linux-6.18.55/.config`, `nm vmlinux`, `ath11k.ko` (`ath11k_debugfs_dump_tx_resources`, `fops_tx_resources`, `tx_resource_stats`), DTB (`memory@40000000` 8 MiB, `wcss@4b000000` 48 MiB, `coherent_pool=2M`, GPIO39), bit-identical `board-2.bin` and `.manifest`, and real `qemu-system-aarch64 -M virt -cpu cortex-a53 -m 256M` boot (`REAL_QEMU_SYSTEM_AARCH64_V08_1_BETA_PASS`).
- **Physical hardware load battery (mixed NSS + software paths, `[VERIFIED]`):**
  - Post-boot: `tp_boot_idx=0`, watchdog `CONFIRMED (elapsed=85s)`, `nss-status` `OFFLOAD ACTIVE` (`NSS.FW.12.2-156-MP.R`, `core0 1% avg`, DSA nodes `wan 28/3072`, `br-lan 29/3088`, `lan3 30/3075`), `MemAvailable = 45,252 kB` (44.19 MiB).
  - Wired LAN <-> WAN (Fast.com, NSS path): **490-500 Mbps down / 380 Mbps up** (3 ms unloaded / 17 ms loaded on 500 Mbps ISP), `702,679` TX / `708,087` RX offloaded, `core0 1% avg`.
  - 5 GHz <-> WAN (Fast.com, `wifi_offload=0`, repeated >10 times): **120 Mbps** (expected wired-only ceiling).
  - 5 GHz -> router local TCP (`iperf3 -c 192.168.1.1 -R -t 20 -P 4`, software path): **412 Mbps avg / 460 Mbps peak**, 983 MB, 16 Retr.
  - 5 GHz -> router local UDP burst (`iperf3 -c 192.168.1.1 -u -R -b 300M -t 15`, unpaced software path): **91.6 Mbps**, 164 MB, 0.258 ms jitter, 0.083% loss (`98 / 117,827` datagrams).
  - Post-stress `/sys/kernel/debug/ath11k/*/tx_resource_stats`:
    - `ahb-b00a040.wifi` (5 GHz): `tx_idr[0] limit=4094 used=0 peak=1575 full=0 other=0` (38.5% of pool, clean drain to `used=0`), `tx_completion[0] dma_fail=0 fifo_full=0 invalid_release=0 unknown_fw=0 unknown_non_fw=0`.
    - `ahb-c000000.wifi` (2.4 GHz): `tx_idr[0] limit=4094 used=0 peak=0 full=0 other=0`, `tx_completion[0]` all 0.
  - Post-stress `MemAvailable`: **49,024 kB (47.88 MiB)**; `dmesg`: 0 `-28`, 0 `unknown msdu`, 0 `0x8808`, 0 OOM/WARN/oops.
- **Real cold-boot (15 s unplugged from wall, `[VERIFIED]`):**
  - Returned cleanly on Slot 0 (`tp_boot_idx=0`), `nss-status` `OFFLOAD ACTIVE` (`heartbeat 1633 pkts/s`, `core0 1% avg`, ECM 33 IPv4, `kernel log: clean`), `MemAvailable = 53,616 kB` (52.36 MiB), `tx_resource_stats` clean (5 GHz `peak=31, used=0, full=0`), `dmesg` clean.
- **20.1-hour continuous burn-in (server-side read-only collector, `[VERIFIED]`):**
  - 78 samples over 20.10 h continuous uptime (zero router NAND writes): `MemAvailable` min 33.69 MiB / avg **45.12 MiB** / max 52.09 MiB / last 45.41 MiB, flat `Slab` 28.78-31.23 MiB, `temp_max` 56 C, `nss_active=1`, `nss_core0_pct=1%`, `dmesg_err_cnt=0`, `oom_kill=0`.
- **Compiled v0.8-1-beta build SHA-256 (commit `91ead84`):**
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb`: `3bc5116da48bd4d7f25a47b8aae5c7a0be1f068733a38ded96f0942f11e61dff`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-factory.ubi`: `31bdb5dad93283e9442757181d41cf163e9c03a64292b9b2fa12857630b1008d`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi`: `060e677d834e55bbae3ba78e7b616566f6dc89c7e00a5f411b14f1cc572bdb93`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin`: `106401ee175f9dd5e53c8317a2398c6a56a0a7c521ccd1ec0f13487a57873f4e`
  - `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2.manifest`: `bf9f6a3442376d3c5f300d3b93c91f68b01e75047a46d8d698b8eccd316e27e4`

### Post-v0.8-1-beta fixes on `nss` and v0.8.1 Wi-Fi NSS research (2026-12-06 to 2026-12-10)

- **Host-tested fixes merged on `nss` (pending next wired hardware build):**
  - PR #8 (`5dfc6f7` by @john35413): `98z-ax23-v08-nss-defaults` preserves an explicit `nss.general.enabled='0'` across settings-preserving `sysupgrade`; verified by `tests/host/test_ax23_nss_default_preserves_disable.py` (3/3 PASS + negative control).
  - PR #9 (`2069e95` by @john35413): `nss-dwmac.init` aborts NSS takeover and falls back to `wifi_load 0` when `switch_to_8021q` fails; verified by `package/nss/nss-tools/tests/tagger-guard.test.py` (2/2 PASS + negative control).
  - Commit `6973895`: vendors `package/kernel/qca8337-nss` (`02a7d49d`) and `package/kernel/rtl8367s-nss` (`73eb176c`) unmodified from `kuncy7/openwrt-nss-edma` (`13b4ecfd`) and copies them in `tools/prepare-openwrt.sh`; verified by clean worktree run + `package/kernel/qca8337-nss/tests/init.test.py` (5/5 PASS) and 41 host tests.
- **`v0.8.1-refb-ramtest-1` UART + TFTP run on AX21 v5 (`[REPORTED]` by Veraxis, 2026-12-09, forum `t/254876` posts #114-#115):**
  - Built from a disposable checkout combining `nss` (`a46525f`) with @john35413's `research/v081-wifi-nss-ref-b` (`d30a451`, `wcss-sec-pil` + `ath11k`/`ath11k_ahb` NSS + `ATH_DEBUG`, LuCI stripped, `ath11k-ahb` autoload disabled, read-only NAND DTB via `make_ramtest_fit.sh`). Published `ax23-refb-ramtest.itb` (12,807,920 B, SHA-256 `bcd58a894b713ad69e6a622663040772cd407b1dd618513b7e7d733fb766c900`).
  - Hardware result on AX21 v5 (family D `RTL8367S-VB`, U-Boot `2016.01 (Feb 24 2025 - 17:23:24 +0800), Build: jenkins-Router-Archer_AX23v2-8`): `ax23-ramboot-check.sh` returned `SUMMARY: failures=0` with all 16 MTDs `flags=0x0 ro`, `NSS.FW.12.2-156-MP.R` active (`OFFLOAD ACTIVE`, `core0 1%`), Candidate A 48 MiB contiguous reserved memory (`20 + 13 + 14 + 1 MiB`), `remoteproc0` (`q6wcss` via `qcom_q6v5_wcss_sec`) booting `q6_fw.mbn` in 110 ms without `-95` (code-path deduction on this AX21 v5 unit; does not prove AX23 v2 QSEE behavior), both `phy0` and `phy1` registered with `0:ART` caldata (`country US: DFS-FCC`, APs `disabled='1'`), and post-radio `MemAvailable` at `55,524-55,880 kB` (~54.6 MiB) in initramfs with `wifi_offload=0`.
  - **Harness finding (do not reuse `ramtest-1` for M1):** `/etc/init.d/nss` called `wifi_load 0` automatically at ~17.34 s even with `wifi_offload=0`, so `ath11k` loaded before the shell prompt. As a result, true pre-`ath11k` M1 was not measured and the later `modprobe ath11k debug_mask=0x61` was a no-op (no verbose QMI segment dump).
- **Local `v0.8.1-alpha1` squashfs trial on AX23 v2 (2026-12-09, `[VERIFIED]` failure & recovery):**
  - Flashing an experimental squashfs build (`wcss-sec-pil` + `ath11k` NSS + LuCI) into Slot 1 (`mtd12`) via LuCI with `Keep settings` (both APs enabled, verified via `uci show wireless | grep disabled` returning empty on the restored backup) caused a reproducible ~17-20 s reset loop on the owner's UART-less AX23 v2 (family C `RTL8367S`), resetting before LAN link or the 300 s userspace watchdog could run.
  - Recovered cleanly via stock TP-Link HTTP recovery (flashed stock 1.1.2 into Slot 0 / `mtd11` and set `tp_boot_idx=0`), then restored `v0.8-1-beta` (`060e677d...`) into Slot 1 (`mtd12`, `tp_boot_idx=1`). Read-only AX23 v2 checks confirmed the same U-Boot build date (`Feb 24 2025 - 17:23:24 +0800`).
  - Offline source and config audit between `v0.8-1-beta` and `v0.8.1-alpha1` showed byte-identical `drivers/net/dsa/realtek/` and `net/dsa/` C sources, inert `CONFIG_NET_DSA_REALTEK_SMI=y` under MDIO DTB, and synchronous `42-dsa-rtl8365mb` boot loading at ~2.6 s (~14 s before `S19nss`), pointing away from the switch driver and leaving `wcss-sec-pil` / QSEE / AP startup as the primary open hypothesis pending an AX23 v2 UART trace. Do **not** use `ramoops@4a600000` for crash capture on this board: it overlaps the historical 4 MiB `tz_apps@4a400000` range.
- **Stage 4a manual-activation RAM-test image (`v0.8.1-refb-ramtest-2`, `[VERIFIED OFFLINE - PENDING UART TFTP HARDWARE TEST]`):**
  - Built in a clean disposable tree from OpenWrt `98b1185d`, NSS ref `13b4ecfd`, and @john35413's `research/dec09-stage4a-ramtest-guard` (`d1f22f4d`), which adds `manual_activation='1'`, `wifi_autoload='0'`, `wifi_offload='0'`, AP quarantine, and fail-closed `zz-stage4a-manual` checks so native DSA, wired NSS (M1), and `ath11k` (`debug_mask=0x61`, QMI, M2) can be stepped manually.
  - Passed all offline artifact gates (`check-refb-ramtest.py` Parts A-D: `22/22 RESULT: PASS`, with a 1-line local fix in host checker `fill_only()` accepting `zz-stage4a-manual` setting `wifi_offload='0'`; 0 bytes changed in firmware/DTB/rootfs/FIT; 1 positive + 3 negative controls PASS; `stage4a-ramtest-check.test.py` 27/27 OK; 0 installable images in `bin/`).
  - Published as a UART + TFTP RAM-only pre-release (`DO NOT FLASH`):
    - `ax23-refb-ramtest.itb` (12,748,380 B): SHA-256 `6b8cc73c0cd6dcc5fde28fd5ca45b7c20405e704699b218f7fab1990a126ee9c`
    - `ax23-ramboot-check.sh`: SHA-256 `5d1c88575795b8330f39cb22dfa80f3bacbac2e5be624370f4d1ebf1baa402bd`
  - Waiting on UART + TFTP runs (Veraxis on AX21 v5 for true M1 + `debug_mask=0x61` QMI segment trace, and a family-C AX23 v2 UART tester to isolate the AX23 reset loop).

## Remaining validation items

See [`ROADMAP.md`](../ROADMAP.md) for the full plan. Current open items:

1. **Hardware validation of `v0.8.1-refb-ramtest-2` (Issue #10):** Waiting on Veraxis's AX21 v5 UART + TFTP run (true pre-`ath11k` M1 >= 37 MiB + verbose `debug_mask=0x61` QMI segment sizes + M2 >= 16 MiB) and an AX23 v2 (family C) UART run to isolate the `v0.8.1-alpha1` ~17-20 s reset loop.
2. **Next wired NSS hardware build (`nss` HEAD `6973895`):** Validate PR #8 (`sysupgrade` disable preservation), PR #9 (`switch_to_8021q` fallback guard), and `tx_resource_stats` under 1 Gbps symmetrical WAN load.
3. **Multi-client `iperf3` stress tests:** Formal LAN-to-WAN and Wi-Fi multi-client benchmarks remain optional future work.
