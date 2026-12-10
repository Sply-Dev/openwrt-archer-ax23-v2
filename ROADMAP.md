# Roadmap

This document tracks the split between the non-NSS `main` branch and the `nss` branch, along with active and planned work. Items marked **`[PLANNED]`** have not been built or tested on physical hardware yet.

## Branch policy

- **`main` (non-NSS):** Clean, upstreamable OpenWrt base (and currently the best daily driver on 500 Mbps lines: 470-490 Mbps 5 GHz and ~65-70 MiB available RAM).
- **`nss` (NSS beta line):** Stays on its own branch as beta pre-releases until NSS works end to end, including Wi-Fi offload saturating the radio link with healthy 256 MiB RAM headroom.

## Current baselines (2026-12-10)

- **`main` (non-NSS, v0.7-4 + PR #7 / Mixed-Control, commit `f0fb0d6`):** Hardware-validated on a retail Archer AX23 v2 (and v0.7-4 validated via TFTP RAM-boot on an Archer AX21 v5 under FCC ID 2BH7FAX53). Runs Linux 6.18.55 with `rtl8365mb`, Software Flow Offloading, `packet_steering=2`, `DP_TX_COMP_RING_SIZE_LOWMEM=4096`, the `ath11k` TX publication ordering fix (`patches/0026`), and per-radio `tx_resource_stats` debugfs counters (`patches/0027`). Steady-state available RAM sits around 65-70 MiB.
- **`nss` branch (wired NSS/ECM + PR #7 0026/0027, `wifi_offload=0`, ring 4096):** Hardware-validated on both AX23 v2 (family C, v0.8-1-beta) and AX21 v5 (family D, Veraxis on v0.8-beta). Combines the 28 wired NSS patches (`NSS.FW.12.2-156-MP.R`, `rtl8365mb-8021q`, `luci-app-nss`, `nss@40000000` 8 MiB, `coherent_pool=2M`) with 0026/0027 and ring 4096. On 1 Gbps fiber (Veraxis, AX21 v5, v0.8-beta), wired routing hits 936 Mbps down / 964 Mbps up at 99.8% TX/RX offload and 1% NSS core0 load. On AX23 v2 (v0.8-1-beta), wired NAT hits 490-500 Mbps, 5 GHz WAN sits at 120 Mbps (`wifi_offload=0`), local 5 GHz bursts reach 412 Mbps TCP / 91.6 Mbps UDP (`tx_idr[0] peak=1575/4094`, `used=0`, `full=0`), cold-boot passes cleanly (52.36 MiB post-boot), and a 20.1-hour continuous burn-in averaged 45.12 MiB available RAM with 0 errors.

See the [side-by-side RAM and throughput comparison](README.md#tested-versions-ram-and-throughput-comparison) in `README.md` and the detailed logs in [`docs/TESTING.md`](docs/TESTING.md).

## `[DONE ON BRANCH nss]` Unify wired NSS (v0.8) with PR #7 (0026 / 0027)

Completed and hardware-validated at `91ead84` (v0.8-1-beta), with three follow-up host-tested fixes merged on top of `nss`:

1. **Wired NSS stack staged on top of `main` (`f0fb0d6`):** 28 wired NSS kernel patches (9 generic + 19 qualcommax), `ipq5018-nss.dtsi` (`nss@40000000` at 8 MiB, `coherent_pool=2M`, `wcss@4b000000` at 48 MiB, GPIO39 switch reset), 4 qualcommax helpers, `patches/0028`, and in-tree packages (`qca-dsa-nss`, `qca-dwmac-nss`, `qca8337-nss`, `rtl8367s-nss`, `nss-tools`, `luci-app-nss`). Proprietary NSS firmware (`NSS.FW.12.2-156-MP.R`) stays locally supplied at build time and is not committed to this repository.
2. **Post-review fixes on `nss` (host-tested, pending next hardware build):**
   - PR #8 (`5dfc6f7` by @john35413): preserves an explicit `nss.general.enabled='0'` across settings-preserving `sysupgrade` in `98z-ax23-v08-nss-defaults`, with regression coverage in `tests/host/test_ax23_nss_default_preserves_disable.py`.
   - PR #9 (`2069e95` by @john35413): aborts NSS takeover in `nss-dwmac.init` and falls back to the host stack if `switch_to_8021q` fails, with coverage in `package/nss/nss-tools/tests/tagger-guard.test.py`.
   - Commit `6973895`: vendors `package/kernel/qca8337-nss` and `package/kernel/rtl8367s-nss` unmodified from `kuncy7/openwrt-nss-edma` (`13b4ecfd`) and copies them in `tools/prepare-openwrt.sh` so `nss-tools-dwmac` resolves all dependencies cleanly with zero `does not exist` warnings.
3. **Host and hardware verification:** Host suites pass (`41` tests in `tests/host`, `tagger-guard.test.py`, `qca8337-nss/tests/init.test.py`, `check_ax23_tx_resources.py`, `check_ath11k_ring_alloc.py` 10/10, `check_ath11k_cleanup.py`, `check_mpd_recovery.py` S1-S10). Hardware validation passed on AX23 v2 (v0.8-1-beta mixed load, 15 s cold-boot, and 20.1h continuous burn-in) and on AX21 v5 (Veraxis, v0.8-beta 1 Gbps line rate on family D).
4. **`[PLANNED]` TX `-ENOSPC` (-28) follow-up:** Capture `tx_resource_stats` on a 1 Gbps symmetrical WAN line to evaluate ring sizing (4096 vs 8192) and any future mac80211/ath11k TX flow-control work. See [`reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`](reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md).

## `[IN PROGRESS]` v0.8.1 - Wi-Fi NSS offload (`ath11k` / `wifili`)

Active engineering work with @john35413 tracked in GitHub Issue #10:

- Goal: enable NSS Wi-Fi datapath offload (`wcss-sec-pil` + `ath11k`/`wifili`) to lift the 120-160 Mbps 5 GHz WAN ceiling seen while `wifi_offload=0`, while preserving 48 MiB `wcss@4b000000`, `0:ART` calibration and regdomains, and safe 256 MiB RAM headroom.
- Current milestone: Veraxis's UART + TFTP run of `v0.8.1-refb-ramtest-1` on AX21 v5 (family D) passed N1/W1/S1/C1 and booted `qcom_q6v5_wcss_sec` + Candidate A 48 MiB DT with 54.6 MiB `MemAvailable` (`wifi_offload=0`, APs disabled), but `/etc/init.d/nss` loaded `ath11k` automatically at boot, so true pre-`ath11k` M1 and verbose `debug_mask=0x61` QMI traces were not captured. Separately, a squashfs trial (`v0.8.1-alpha1`) with `Keep settings` (APs enabled) on the owner's AX23 v2 (family C) hit a ~17-20 s reset loop (recovered via stock TP-Link HTTP recovery; switch-driver diff/timing ruled out offline, leaving QSEE/Wi-Fi AP startup under investigation pending AX23 UART). The Stage 4a manual-activation RAM-only image `v0.8.1-refb-ramtest-2` (`d1f22f4d`, 22/22 offline gates PASS, do not flash to NAND) is now published and waiting on UART + TFTP runs before any Wi-Fi offload changes land on `nss`.
- See [`reports/AX23-V08-NSS-FEASIBILITY.md`](reports/AX23-V08-NSS-FEASIBILITY.md) for the earlier pre-implementation feasibility notes.

## `[PLANNED]` v0.9 - LuCI, A/B `sysupgrade`, and long-run validation

- Run full persistent-install validation on the unified build with LuCI, `ax23-boot-watchdog`, A/B `sysupgrade`, and all front-panel LED triggers (`kmod-ledtrig-network`, `ax23-radio`, `ax23-wan-led`).
- Complete multi-hour burn-in and multi-client `iperf3` stress tests across both switch silicon batches (RTL8367S `0x6367` family C and RTL8367S-VB `0x6642` family D).

## `[PLANNED]` v1.0 - Stable release and upstream preparation

- Publish clean daily-driver release builds and updated docs.
- Prepare a clean, non-NSS patch series from `main` for OpenWrt mainline once upstream dependencies (`rtl8365mb` family D, UNIPHY PCS preconfig direction, low-memory `ath11k` / Q6 recovery, and `ipq-wifi` board data) are aligned with `qualcommax` maintainers.
