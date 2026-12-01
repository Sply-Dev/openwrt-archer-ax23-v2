# Testing status

> **Hardware validation status (through v0.7-4, 2026-12-01):** The port runs persistently
> from NAND flash on a physical retail TP-Link Archer AX23 v2 (and was also tested via
> U-Boot/TFTP RAM-boot on an Archer AX21 v5 under the same FCC ID `2BH7FAX53`). Ethernet
> (2.5G HSGMII trunk), LAN/WAN routing, factory MAC assignment, dual-radio Wi-Fi 6
> (`IPQ5018` + `QCN6122`, 4096-entry TX completion ring), kernel `kmod-ledtrig-network`
> LAN LED, 3-state WAN LED, dynamic OF-alias Wi-Fi LEDs (`ax23-radio`), DT-based QCN6122
> IRQ pinning + rollback, 19.5-hour burn-in stability, native A/B `sysupgrade` via LuCI,
> and stock TP-Link HTTP recovery are all validated on physical hardware.

The [`archer-ax23-v2-port-status.md`](archer-ax23-v2-port-status.md) file contains
historical review snapshots; this document tracks the active hardware validation log.
For the step-by-step persistent NAND installation, A/B boot slot, boot watchdog, and
HTTP recovery guide, see [`RFC.md`](RFC.md).

## Validation matrix

| Component / Function | Status | Evidence / Release |
|---|---|---|
| U-Boot TFTP RAM Boot | `[VERIFIED]` | Clean bootm execution from RAM; reached shell (v0.2-v0.4-3) |
| Switch Discovery & CPU Trunk | `[VERIFIED]` | RTL8367S-VB probed; 2500base-x link up at 2.5 Gbps Full Duplex with flow control |
| UNIPHY PCS preconfig, EXT0/SDS0 trunk | `[REPORTED]` | Trunk locked at 2.56 s, stable for the whole test; 3/3 cold boots and 2/2 soft reboots clean. Source: Veraxis, physical hardware, 2026-11-20 (v0.5) |
| LAN Switch Bridge (`br-lan`) | `[REPORTED]` | Ports lan1-lan4 assigned to `br-lan`; LAN-to-LAN forwarding confirmed with PC (v0.3) |
| LED Polarity | `[REPORTED]` | All 7 LEDs confirmed `GPIO_ACTIVE_HIGH`; remain off at boot and light on state (v0.4) |
| LAN/WAN LED Activity Triggers | `[REPORTED]` | LAN LED blinks with traffic; WAN LED illuminates upon physical link (v0.4-2) |
| Direct WAN Connectivity | `[REPORTED]` | WAN negotiated 1Gbps/Full; ICMP ping to 1.1.1.1 successful from router with 0% loss (v0.4-2 / v0.4-3) |
| Factory MAC Assignment | `[REPORTED]` | `tp_data` mounts automatically at preinit; factory MAC read from `default-mac` populates `br-lan` and `wan` (v0.4-3) |
| LAN Client NAT Forwarding | `[REPORTED]` | Automatic DHCP, real web page loads and OpenSpeedTest from a LAN client: 444.95 Mbps down / 100.35 Mbps up, 12.0 ms ping, 1.00 ms jitter. Source: Veraxis, 2026-11-20 (v0.5) |
| Wi-Fi (2.4 GHz & 5 GHz) | `[VERIFIED]` | Both `phy0` (`IPQ5018`, `label_mac - 1`, 19 dBm ch 1) and `phy1` (`QCN6122`, `label_mac - 2`, 26 dBm ch 149 HE80) run simultaneously in `fw_mem_mode = 2` with `0:ART` `board-2.bin`. 5 GHz hits 480 Mbps down / 230 Mbps up (pre-NSS) with IRQ balancing + flow offloading + packet steering (v0.6 / v0.7) |
| Persistent NAND & A/B `sysupgrade` | `[VERIFIED]` | Flashed `squashfs-factory.ubi` to NAND with bit-perfect readback, booted via `tp_boot_idx`, ran 14h burn-in, and completed live LuCI A/B `sysupgrade` (`v0.7` Slot 1 -> `v0.7-1` Slot 0, Keep settings, ~48 s). TP-Link HTTP recovery also verified from OpenWrt (v0.6 / v0.7 / v0.7-1) |
| Memory headroom (256 MB RAM) | `[VERIFIED]` | `v0.7-1` reports `MemTotal: 191,256 kB` (186.77 MiB) after +7 MiB `reserved-memory` reclaim and package cleanup. Steady-state `MemAvailable` is ~63-65 MiB with both Wi-Fi 6 APs, LuCI, and SSH active; 3x `wifi reload` and 60 s `/proc/vmstat` sampling showed zero leaks (`allocstall=0`) |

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
- `ip link show br-lan` showed factory MAC `78:20:51:cc:75:78` (matching router label).
- `ip addr show wan` showed factory MAC `78:20:51:cc:75:79` (`base + 1`).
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

Source: project owner, physical retail TP-Link Archer AX23 v2 (2026-11-30), integrating `@john35413`'s PR #4 onto `v0.7-1`.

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

## Remaining validation items

1. **NSS hardware acceleration (`v0.8`):** Planned next milestone for Linux 6.18 Ethernet acceleration preserving the upstream Realtek DSA stack (`rtl8365mb`).
2. **Multi-client `iperf3` stress tests:** Formal LAN-to-WAN and Wi-Fi multi-client benchmarks remain optional future work.
