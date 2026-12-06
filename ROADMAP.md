# Roadmap

This document tracks the current split between the non-NSS `main` branch and the `v0.8-1-beta` wired NSS branch, and the planned work ahead. Items marked **`[PLANNED]`** are future work that has not been implemented, built together, or tested on physical hardware.

## Current baselines (2026-12-06)

- **`main` (non-NSS, `v0.7-4` + PR #7 / Mixed-Control, commit `f0fb0d6`):** Hardware-validated on a retail Archer AX23 v2 (and `v0.7-4` validated via TFTP RAM-boot on an Archer AX21 v5 under FCC ID `2BH7FAX53`). Runs Linux `6.18.55` with `rtl8365mb`, Software Flow Offloading, `packet_steering=2`, `DP_TX_COMP_RING_SIZE_LOWMEM=4096`, the `ath11k` TX publication ordering fix (`patches/0026`), and per-radio `tx_resource_stats` debugfs counters (`patches/0027`). Steady-state available RAM sits around 65-70 MiB.
- **`v0.8-1-beta` branch (wired NSS/ECM + PR #7 `0026`/`0027`, `wifi_offload=0`, ring `4096`):** Hardware-validated on physical AX23 v2 (Slot 0, with `v0.8-beta` kept intact in Slot 1). Combines the 28 wired NSS patches (`NSS.FW.12.2-156-MP.R`, `rtl8365mb-8021q`, `luci-app-nss`, `nss@40000000` 8 MiB, `coherent_pool=2M`) with `0026`/`0027` and ring `4096`. Hits 490 Mbps wired NAT at 1% NSS core0 load, 120 Mbps 5 GHz WAN (`wifi_offload=0`), 412 Mbps TCP / 91.6 Mbps unpaced UDP software bursts with `tx_idr[0] peak=1575/4094`, `used=0`, `full=0`, zero completion errors, and clean 15 s cold-boot (`52.36 MiB` post-cold-boot / ~40-48 MiB steady-state available RAM).

See the [side-by-side RAM and throughput comparison](README.md#tested-versions-ram-and-throughput-comparison) in `README.md` and the detailed logs in [`docs/TESTING.md`](docs/TESTING.md).

## `[DONE ON BRANCH v0.8-1-beta]` Unify NSS (`v0.8`) with PR #7 (`0026` / `0027`)

This integration is completed and hardware-validated on the `v0.8-1-beta` branch (pending community review by `@john35413`; `main` remains on the clean non-NSS base until a merge decision is made):

1. **Wired NSS stack staged on top of `main` (`f0fb0d6`):** 28 wired NSS kernel patches (9 generic + 19 qualcommax), `ipq5018-nss.dtsi` (`nss@40000000` at 8 MiB, `coherent_pool=2M`, `wcss@4b000000` at 48 MiB, `GPIO39` switch reset), 4 qualcommax helpers, `patches/0028`, and in-tree packages (`qca-dsa-nss`, `qca-dwmac-nss`, `nss-tools`, `luci-app-nss`). Proprietary NSS firmware (`NSS.FW.12.2-156-MP.R`) remains locally supplied at build time and is not committed to this repository.
2. **PR #7 `0026` and `0027` verified inside the NSS build tree:** `ath11k.ko` exports `ath11k_debugfs_dump_tx_resources` / `tx_resource_stats` with ring `4096` (`DP_TX_COMP_RING_SIZE_LOWMEM = 4096`), passing all host checks (`check_ax23_tx_resources.py` positive + `--expect-publication-race`, `check_ath11k_ring_alloc.py` 10/10, `check_ath11k_cleanup.py`, `check_mpd_recovery.py` `S1`-`S10`, `38/38 unittest`) and real `qemu-system-aarch64` boot.
3. **Hardware validation on AX23 v2 (Slot 0):** Passed mixed NSS + software load (>10 Fast.com runs, 412 Mbps TCP `iperf3`, 91.6 Mbps unpaced UDP burst) with `peak=1575/4094`, clean drain to `used=0`, `full=0`, zero completion errors, clean `dmesg`, and clean 15 s real cold-boot.
4. **`[PLANNED]` TX `-ENOSPC` (`-28`) follow-up:** Capture `tx_resource_stats` on a 1 Gbps symmetrical WAN line (both `RTL8367S` family C and `RTL8367S-VB` family D) to evaluate ring sizing (`4096` vs `8192`) and any future mac80211/ath11k TX flow-control scheduler work. See [`reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`](reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md).

## `[PLANNED]` `v0.8.1` - Wi-Fi NSS offload (`ath11k` / `wifili`)

Only after the unified wired NSS base passes full hardware validation:

- Enable NSS Wi-Fi datapath offload (`ath11k` / `wifili`) to lift the current 120-160 Mbps 5 GHz ceiling seen on wired-only `v0.8-beta`.
- Verify coexistence with `fw_mem_mode=2` low-memory rings, Q6 multi-PD recovery, `0:ART` calibration and regulatory domains, and 256 MiB RAM headroom under sustained dual-band load.
- See [`reports/AX23-V08-NSS-FEASIBILITY.md`](reports/AX23-V08-NSS-FEASIBILITY.md) for the original feasibility notes and risks.

## `[PLANNED]` `v0.9` - LuCI, A/B `sysupgrade`, and long-run validation

- Run full persistent-install validation on the unified build with LuCI, `ax23-boot-watchdog`, A/B `sysupgrade`, and all front-panel LED triggers (`kmod-ledtrig-network`, `ax23-radio`, `ax23-wan-led`).
- Complete multi-hour burn-in and multi-client `iperf3` stress tests across both switch silicon batches (`RTL8367S` `0x6367` family C and `RTL8367S-VB` `0x6642` family D).

## `[PLANNED]` `v1.0` - Stable release and upstream preparation

- Publish clean daily-driver release builds and updated docs.
- Prepare a clean, non-NSS patch series from the upstreamable base for OpenWrt mainline (tracking upstream 256 MiB `ipq50xx` requirements).
