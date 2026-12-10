# Host-side ath11k and Q6 checks

These tests operate on prepared source files from an OpenWrt build tree. They do not require a router, firmware image, private calibration data, or network access.

```sh
python3 tests/host/check_ath11k_ring_alloc.py /path/to/openwrt/build_dir/target-*/linux-qualcommax_ipq50xx/mac80211-*/backports-*/drivers/net/wireless/ath/ath11k/dp.c
python3 tests/host/check_ath11k_cleanup.py /path/to/openwrt/build_dir/target-*/linux-qualcommax_ipq50xx/mac80211-*/backports-*/drivers/net/wireless/ath/ath11k/dp.c
python3 tests/host/check_ax23_tx_resources.py /path/to/openwrt/build_dir/target-*/linux-qualcommax_ipq50xx/mac80211-*/backports-*/drivers/net/wireless/ath/ath11k/dp_tx.c
python3 tests/host/check_mpd_recovery.py /path/to/openwrt/build_dir/target-*/linux-qualcommax_ipq50xx/linux-*/drivers/remoteproc/qcom_q6v5_mpd.c
python3 -m unittest discover -s tests/host -p 'test_*.py'
for t in package/nss/nss-tools/tests/*.test.py; do python3 "$t"; done
python3 package/kernel/qca8337-nss/tests/init.test.py
```

To verify the negative control against a pre-`0026` `dp_tx.c`, run `check_ax23_tx_resources.py <unpatched-dp_tx.c> --expect-publication-race`.

The first four programs compile extracted driver functions into host-side C models:
- `check_ath11k_ring_alloc.py` verifies exact DMA ring sizing and runtime alignment checks (`ath11k/965`, wrapper `0013`, with `DP_TX_COMP_RING_SIZE_LOWMEM = 4096` -> `1248 KiB/radio`, `max_order = 6`).
- `check_ath11k_cleanup.py` verifies descriptor-bank ownership unwinding and partial `ath11k_dp_alloc()` failure cleanup (`ath11k/963` and `ath11k/964`, wrappers `0010` and `0011`), including the ring diagnostic counters initialized by wrapper `0027`.
- `check_ax23_tx_resources.py` verifies TX pending accounting before TCL descriptor publication (`ath11k/966`, wrapper `0026`) and per-radio `tx_resource_stats` IDR/completion accounting (`ath11k/966a`, wrapper `0027`). See [`AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md`](../../reports/AX23-ATH11K-TX-ENOSPC-ROOT-CAUSE.md).
- `check_mpd_recovery.py` verifies ten Q6 multi-PD root/user-PD recovery and reference-counting scenarios (`S1`-`S10`, including repeated user-PD recovery attempts while the root PD is in `RPROC_CRASHED`, `qualcommax/0821`, wrapper `0012`).

The MPD model is not the Linux workqueue, full remoteproc core, SCM, hardware, or a proof of deadlock freedom. The DMA model approximates `dma-direct` page-order allocation and does not exercise a real DMA API/IOMMU. Physical hardware testing is still required to validate QMI/BDF acceptance, dual-radio initialization, sustained throughput, and Q6 crash recovery on the router.

The unit fixtures (`test_ath11k_rings.py`, `test_ax23_radio.py`, `test_ax23_wan_led.py`, `test_ax23_lan_led.py`, and `test_ax23_nss_default_preserves_disable.py` from PR #8) are part of `unittest` discovery (41 tests total). The `nss` branch also carries package-level host checks under `package/nss/nss-tools/tests/*.test.py` (including `tagger-guard.test.py` from PR #9; `nss-status.test.sh` expects the IPQ95xx `qca-ppe-nss` source tree and is not run on this IPQ50xx repo) and `package/kernel/qca8337-nss/tests/init.test.py`. The Q6 checker retains S1-S9 and adds S10 for successful shared-root shutdown in Linux 6.18.55. See [v0.7 PR #4 review notes](../../reports/AX23-V07-PR4-REVIEW.md).
