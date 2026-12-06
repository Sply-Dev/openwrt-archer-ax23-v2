# Roadmap

This document tracks the current split between the non-NSS `main` branch and the `v0.8-beta` wired NSS pre-release, and the planned work ahead. Items marked **`[PLANNED]`** are future work that has not been implemented, built together, or tested on physical hardware.

## Current baselines (2026-12-05)

- **`main` (non-NSS, `v0.7-4` + PR #7 / Mixed-Control, commit `e8e8ad4`):** Hardware-validated on a retail Archer AX23 v2 (and `v0.7-4` validated via TFTP RAM-boot on an Archer AX21 v5 under FCC ID `2BH7FAX53`). Runs Linux `6.18.55` with `rtl8365mb`, Software Flow Offloading, `packet_steering=2`, `DP_TX_COMP_RING_SIZE_LOWMEM=4096`, the `ath11k` TX publication ordering fix (`patches/0026`), and per-radio `tx_resource_stats` debugfs counters (`patches/0027`). Steady-state available RAM sits around 65-70 MiB.
- **`v0.8-beta` pre-release (wired-only NSS/ECM, `wifi_offload=0`):** Built from an isolated local NSS branch and validated on physical AX23 v2 hardware (`NSS.FW.12.2-156-MP.R`, `rtl8365mb-8021q` DSA tagger, `luci-app-nss`, cold-boot verified, leak-free across burn-in). Reaches 500/280 Mbps wired NAT at 1% NSS core0 load and ~40 MiB available RAM, while 5 GHz Wi-Fi stays around 120-160 Mbps because `wifi_offload=0`, `flow_offloading=0`, and `packet_steering=0` are enforced in wired-only mode.

See the [side-by-side RAM and throughput comparison](README.md#tested-versions-ram-and-throughput-comparison) in `README.md` and the detailed logs in [`docs/TESTING.md`](docs/TESTING.md).

## `[PLANNED]` Unify NSS (`v0.8`) with PR #7 (`0026` / `0027`)

Right now, the `v0.8-beta` wired NSS build and the PR #7 `ath11k` TX fixes (`0026` and `0027`) live on separate lines: `v0.8-beta` was built before PR #7 merged, and `main` does not yet carry the NSS kernel patches or DTS changes. Unifying them is planned future work and has not been built or tested yet.

Planned steps:

1. **Stage the wired NSS patch stack on top of `main` (`e8e8ad4`):** Bring the 28 wired NSS kernel patches, `ipq5018-nss.dtsi` inclusion (`nss@40000000` at 8 MiB, keeping `coherent_pool=2M`, `wcss@4b000000` at 48 MiB, and `GPIO39` switch reset), and NSS userspace scripts onto the `main` base. Proprietary NSS firmware (`NSS.FW.12.2-156-MP.R`) remains locally supplied at build time and will never be committed to this repository, matching the policy used for `board-2.bin`.
2. **Port `0026` and `0027` into the NSS (`v0.8`) line:** Apply `patches/0026-ath11k-tx-publication.patch` (pending TX accounting before TCL descriptor publication and debug `skb` read before DMA mapping) and `patches/0027-ath11k-tx-diagnostics.patch` (per-radio `tx_resource_stats` counters) inside the NSS build tree so both lines share the same TX publication ordering fix and debugfs instrumentation.
3. **Re-run host, QEMU, and hardware gates on the unified build:**
   - Host checks: `check_ax23_tx_resources.py` (positive check + `--expect-publication-race` negative control), `check_ath11k_ring_alloc.py`, `check_ath11k_cleanup.py`, `check_mpd_recovery.py` (`S1`-`S10`), and `unittest`.
   - Build and QEMU gate: verbatim kernel `.config` and `vmlinux` symbol checks plus `qemu-system-aarch64` boot to shell.
   - Physical hardware validation: cold-boot stability, wired + Wi-Fi throughput, `tx_resource_stats` under load (including 1 Gbps forwarded downloads on both `RTL8367S` family C and `RTL8367S-VB` family D units), and RAM burn-in.
4. **TX `-ENOSPC` (`-28`) follow-up:** Use live `tx_resource_stats` counters from both lines to evaluate TX completion ring sizing (`4096` vs `8192`) and any future mac80211/ath11k TX flow-control scheduler changes (such as the separate experimental TXQ admission branch). See [`reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`](reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md).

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
