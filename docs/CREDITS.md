# Credits

This file separates this project's own work from work carried in from other
authors, so that credit lands where it belongs.

## AI assistance

I built this port with AI assistance and I want to be upfront about it. Claude helped me from the start: reverse engineering notes, drafts of the device tree and the patches, scripts, build and test tooling, and most of the documentation. Antigravity was my second opinion and independent reviewer, mostly for going through large logs and for challenging my conclusions before I acted on them.

I read and reviewed everything before it ran on any device. The decisions, the testing on my own Archer AX23 v2 and what gets published are mine. The AI tools are there to help me review and develop the port, and the rest stays with me, security and reliability included. That is why on the main branch I don't let the AI commit anything I haven't reviewed.

Some of the work carried in from other contributors, like John's branches, has AI assistance trailers in its own commit history. Those trailers record how that work was made, and I kept them as they were.

## This project's own work

- `target/linux/qualcommax/dts/ipq5018-archer-ax23-v2.dts` - device tree
- `target/linux/qualcommax/image/ipq50xx-ax23v2-snippet.mk` - image definition
- `patches/0001-add-tplink-archer-ax23-v2-caldata.patch` - ath11k caldata hotplug cases for this device (including `0:ART` regdomain preservation verified against factory partition dumps)
- `patches/0002-add-tplink-archer-ax23-v2-network-defaults.patch` - AX23 v2 LAN/WAN interface roles
- `patches/0003-add-tplink-archer-ax23-v2-label-mac.patch` - factory MAC address retrieval from tp_data
- `patches/0004-add-tplink-archer-ax23-v2-tp-data-mount.patch` - preinit mount for tp_data UBIFS volume
- `patches/0019`-`0023`, `patches/0025`, `patches/0028` - VM/network defaults, unused package stripping, A/B `sysupgrade`, `ax23-radio` integration, event-driven 3-state WAN LED, `kmod-ledtrig-network` LAN LED wiring + `sysupgrade` migration, and wired NSS kernel flags/defaults on the `nss` branch
- Second-layer `rproc_shutdown()` / `RPROC_CRASHED` refcount fix folded into `patches/0012-q6-mpd-root-user-pd-recovery.patch` and scenario `S9` in `tests/host/check_mpd_recovery.py` (see [`CONTRIBUTION-INVENTORY.md`](CONTRIBUTION-INVENTORY.md))
- All of `docs/` - written for this repository, except where it describes or
  quotes someone else's work (credited inline and here)

## Community testing and hardware validation

- **Veraxis** (OpenWrt forum) - Extensive physical hardware validation on an
  Archer AX21 v5 (FCC ID `2BH7FAX53`, same PCB/radio platform as AX23 v2, with
  `RTL8367S-VB` family D switch) using UART and TFTP RAM boots. Confirmed initial
  boots (v0.2), `br-lan` switch membership and LAN-to-LAN forwarding (v0.3), LED
  polarity and LAN/WAN `netdev` triggers (v0.4/v0.4-2), direct WAN connectivity
  (v0.4-2/v0.4-3), automated preinit factory MAC reading from `tp_data/default-mac`
  (v0.4-3), UNIPHY PCS cold-boot 2.5G trunk lock (v0.5), dual-radio Wi-Fi bring-up
  (v0.6), 1 Gbps symmetrical fiber throughput (v0.7-3: 600-650 Mbps Ethernet,
  500/600 Mbps 5 GHz, 160-180 Mbps 2.4 GHz; v0.7-4: 763/663 Mbps wired, 514/570 Mbps
  5 GHz, 188/181 Mbps 2.4 GHz), and wired NSS line-rate saturation on v0.8-beta
  (936 Mbps down / 964 Mbps up, 99.8% TX/RX offload, first hardware confirmation of
  family D with `rtl8365mb-8021q` and patch 783), and the `v0.8.1-refb-ramtest-1`
  UART + TFTP boot on AX21 v5 (confirming `qcom_q6v5_wcss_sec` + Candidate A 48 MiB DT +
  54.6 MiB available RAM post-radio with `wifi_offload=0`, and exposing the `nss.init`
  early `ath11k` autoload quirk). Also reported the `-28` download burst
  drops, the `br-lan` Ethernet LED behavior, and the FCC ID 2BH7FAX53 match that
  drove the v0.7-4 fixes. Active testing documented in OpenWrt forum thread `t/254876`.

### Honorable mentions

- **ankit360** (`ankitsagwekar`, OpenWrt forum) - independent researcher working
  on his own AX23 v2 build. Not a contributor to this repository. His work is at
  https://github.com/ankitsagwekar/archer-ax23-v2-wifi-nss.

## Technical contributors

- **Giannis (John, GitHub: `john35413`, `fitsiosjohn@gmail.com`)** - independent
  engineering work in `john35413/openwrt-archer-ax23-v2-build`, PR #2 (ath11k
  low-memory support and Q6 multi-PD recovery), PR #4 (`ax23-radio`, DT-based
  IRQ affinity, OF-alias Wi-Fi LED binding, `tools/prepare-openwrt.sh`, and host tests),
  and PR #7 (`patches/0026` TX publication ordering fix, `patches/0027` `tx_resource_stats`
  diagnostics, `tests/host/check_ax23_tx_resources.py`,
  `reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`, and the `tools/` diagnostic and RAM-test
  FIT scripts), PR #8 (preserving explicit `nss.general.enabled='0'` across `sysupgrade`
  with `tests/host/test_ax23_nss_default_preserves_disable.py`), PR #9 (`switch_to_8021q`
  failure guard in `nss-dwmac.init` with `package/nss/nss-tools/tests/tagger-guard.test.py`),
  and ongoing v0.8.1 Wi-Fi NSS research in Issue #10 (`v0.8.1-refb-ramtest-1` and the
  Stage 4a manual-activation gate in `v0.8.1-refb-ramtest-2`).
  Patches `0007` through `0017`, `0026`, `0027`, `package/ax23-radio/`,
  and the host-model verification scripts in `tests/host/` are carried in from that work
  (with the `wcss_pd_put_rpd()` refcount fix folded into `0012` and
  `DP_TX_COMP_RING_SIZE_LOWMEM` raised to `4096` in `0008`) and are **not this project's
  own work**; authorship stays with their original author and the headers in the patch
  files and [`CONTRIBUTION-INVENTORY.md`](CONTRIBUTION-INVENTORY.md) record it.
- **Stanislaw Pal (`kuncy7`, `kuncy7@gmail.com`)** - author of
  `0958a-net-stmmac-dwmac1000-keep-PAUSE-frames-out-of-the-receive-path.patch`
  (carried in as `patches/0024-qualcommax-stmmac-keep-pause-frames-out-of-rx-path.patch`)
  and the IPQ5018 Linux 6.18 wired NSS stack carried on the `nss` branch from
  `kuncy7/openwrt-nss-edma` (`13b4ecfd`) and `kuncy7/nss-packages` (`dfbcb502`): the 28
  wired NSS/DSA/stmmac/ECM kernel patches, `ipq5018-nss.dtsi`, `target/linux/qualcommax/files/`
  helpers, `qca-dsa-nss`, `qca-dwmac-nss`, `qca8337-nss`, `rtl8367s-nss`, `nss-tools`, and `luci-app-nss`. All original
  patch headers and authorship are preserved verbatim.
- **Mieczyslaw Nalewaj (`mietekn`, `namiltd@yahoo.com`)** - author of the ten
  `rtl8365mb` patches (`777-01` through `777-10`) and OpenWrt's `kmod-ledtrig-network`
  module, and suggested using `ledtrig-network` (`lan(link)`) for the AX23 v2 Ethernet
  LED in `v0.7-4`.

## Financial support

- **Lamuaha** (OpenWrt forum: `lamuaha`) - supports the project financially through
  GitHub Sponsors. This credit is for financial support only; it does not attribute
  any technical contribution or hardware testing.

## Carried-in third-party patches

The ten `rtl8365mb` switch driver patches in
`target/linux/generic/pending-6.18/777-01` through `777-10` are **not this
project's own work**. The files currently carry `net-next v7` headers
and correspond to the pre-v7/v7 series used in this project's builds
and tests (OpenWrt PR [#19644](https://github.com/openwrt/openwrt/pull/19644)).
Those labels are equivalent in this project; they do not identify two
separately validated implementations. v9 and v10 have not been
incorporated or tested here. The authors are:

- **Mieczyslaw Nalewaj** (`namiltd@yahoo.com`) - author of all ten patches
  (`777-01` through `777-10`)
- **Fabiano Tassotti** (`fabianotassotti@gmail.com`) - co-developed `777-07`
  (`Co-developed-by:`/`Signed-off-by:`)

The following reviewers are credited in the carried patch headers:

- **Linus Walleij** (`linusw@kernel.org`) - `Reviewed-by` on `777-01`, `777-02`,
  and `777-07`
- **Luiz Angelo Daros de Luca** (`luizluca@gmail.com`) - `Reviewed-by` on
  `777-01` and `777-02`

Each patch file keeps its original `From:`/`Signed-off-by:`/`Reviewed-by:`
header, which records authorship and review. See the patch files for
exact attribution. This repository carries them because retail AX23 v2 / AX21 v5
units ship with either RTL8367S (family C, `0x6367`) or RTL8367S-VB (family D,
`0x6642`; see `KNOWN-ISSUES.md` §1 - RTL8367SC is only the commercial name printed
on some units, not the driver-level chip identity), so family-D units need the
functionality they add, and the DTS in this tree assumes they are applied; see
[`DEVICE-TREE.md`](DEVICE-TREE.md). They are licensed `GPL-2.0-or-later`
per the kernel tree they patch; see each patch file for specifics.

> **Note on the earlier (v1) revision:** this repository previously carried
> an early v1 revision of this same series (eight patches, `777-01` through
> `777-08`). That revision was also written by Mieczyslaw Nalewaj, with
> `Fabiano Tassotti` and `Oleg Gavrilov` credited as co-signers on individual
> patches. It was replaced in full by the current ten-patch series; see
> [`KNOWN-ISSUES.md`](KNOWN-ISSUES.md) §8 for what changed between revisions,
> and §8.1-8.2 for how this series relates to the separate, already-merged
> Johan Alvarado SerDes/PCS series.

### Upstream work behind v0.5

- **Johan Alvarado** (`c127dev`) - author of openwrt/openwrt#26597, the UNIPHY PCS
  preconfiguration that patch `0006` rebases manually for this device. The original PR
  was tested on family C hardware (MR80X v2, AX55 v1, H3C RC3000 v3); family D with
  HSGMII 2.5G was first tested by this project.

## Hardware access and research credited elsewhere

- **Nihilokrat** (OpenWrt forum) - opened the original AX23 v2 support thread in
  February 2025, extracted the UBI volumes and squashfs from the stock firmware,
  and posted the teardown photographs of the opened case (also credited in
  [`README.md`](../README.md)). He asked about the GPL source and reported when it
  was published. See OpenWrt forum thread `t/225168`.
- **erikeah** (OpenWrt forum) - first public UART access on this device, in the
  same thread in April 2025: photos of the opened board and the JP1 pads, the
  solder-bridge setup, the first boot log and the full U-Boot log, and the TFTP
  initramfs boot attempts. His stock UART boot log is also the one shared on
  issue #10 for the stock Q6 reserved-memory material. See OpenWrt forum thread
  `t/225168`.
- **vram** (OpenWrt forum) - UART access and OEM U-Boot DTB extraction,
  credited in [`HARDWARE.md`](HARDWARE.md) and referenced from the DTS header. See
  OpenWrt forum thread `t/249493`.
- **EX511 v2** (`kuncy7/openwrt-nss-edma`, branch `ipq50xx-nss`) and
  **AX55 v1** (`kuncy7/openwrt-ax55-v1`) - used as references while writing
  this device's DTS; see [`DEVICE-TREE.md`](DEVICE-TREE.md) for which values were copied
  versus derived independently.
- **gusfm** (OpenWrt forum) - reported testing the v5/v6 revision of the
  `777-0x` series on a TP-Link EX511 v2 (same switch family), referenced in
  [`KNOWN-ISSUES.md`](KNOWN-ISSUES.md) §8.
