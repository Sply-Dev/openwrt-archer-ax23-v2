# AX23 v2 NSS: QCN6122 TX descriptor candidate (Workstream G)

**Status: HARDWARE UNVERIFIED. Isolated branch only. It is not on the
correctness branch, and the runner fails if it appears there.**

- Branch `research/dec15-qcn6122-txdesc-experiment`. Its single commit
  (`1dd82a6` after rebasing onto `39e078e`) adds
  `ath11k-ports/999-999-11-ax23-ath11k-nss-qcn6122-tx-desc-experiment.patch`.

## Why

In REfgZqHG, the QCN6122 (`wifili[0]`, ATTACH 0) showed:
- `tx_desc_alloc_fail` +554,420 during the download phase only;
- `tx_desc_in_use` 1,833 at mid-run;
- every TCL and hardware descriptor counter at 0.

The software TX descriptor pool (4096 in the 256M profile) runs dry before the
hardware does (R-15-1, R-15-2 in the evidence analysis). The drop counter
(`tx_enqueue_drop` +1,201, 0.16 %) is about 461 times smaller than the
allocation failures. Most failures are therefore retried, not dropped. Whether
a larger pool raises throughput is a HYPOTHESIS.

## What the patch does

- Module parameter `ath11k.nss_tx_desc_qcn6122`: default **4096**, perm 0444.
  It can only be set at load time.
- `ath11k_nss_256m_tx_desc(ab)` returns 8192 only for `ATH11K_HW_QCN6122_HW10`
  with the parameter set to 8192. Every other case returns
  `ATH11K_NSS_256M_TX_DESC_LIMIT` (4096). The IPQ5018 always stays at 4096.
- The helper is used in `dp.c` (the completion ring cap), `nss.c`
  (`radio_buf_cfg` minimum, `tx_desc_limit_0/1`, debug) and `ce.c` (log).
- Unchanged:
  - TCL ring 512/512;
  - the `nss-radio-priority` setting;
  - NSS firmware;
  - every other profile and board.
- With the default 4096, the change is a no-op.

## Bounds (SOURCE VERIFIED arithmetic)

| Item | Value |
|---|---|
| TX desc / ext desc size | 80 B / 160 B |
| Extra descriptors | 4096 × (80 + 160) = 983,040 B = **960 KiB** |
| Completion ring (WBM release, 32 B) | 4096 → 8192 entries: +128 KiB |
| Total extra when enabled | **1,114,112 B = 1088 KiB** (983,040 descriptors + 131,072 completion ring) |
| Descriptor chunks at 8192 | (8192+1)×80 = 655,440 B → 3 pages; (8192+1)×160 = 1,310,880 B → 6 pages (240 KiB each) |
| Limits | 9 pages ≤ 32 per message and ≤ 96 maximum |

The descriptor pages are host memory that ath11k allocates and hands to the
NSS. They are not the NSS reserved region and not the pbuf pools. The headroom
cost on a 256 MiB board must be measured as a MemAvailable delta in the A/B
below (HYPOTHESIS until then).

## Open questions (must be answered on hardware)

1. Ring slots: three TCL slots are advertised but one pair is allocated
   (C4 in the kernel correctness doc). The experiment does not touch them. It
   needs confirming that the firmware uses only slot 0 at 8192.
2. Does the firmware accept `tx_desc_limit` above 4096 for an attached radio
   in the 256M profile? A NACK is visible now that patch 10 is in place.
3. Does throughput or `tx_enqueue_drop` improve? This needs a same-unit A/B:
   the same client position, both directions, and the counters collected at
   each phase.

## Test plan (attended, RAM boot only; not run)

- A: parameter unset (4096). B: `ath11k.nss_tx_desc_qcn6122=8192`.
- Run each three times, with the Workstream I collector at before, mid and after.
- Stop the test if the B log shows a RADIO_BUF_CFG NACK or timeout, or if
  MemAvailable drops below the existing thresholds.
- Make no claim about 900 Mbps or stability until this has been measured.

## Results

- HOST TESTED: applies stacked on 09 and 10.
- TARGET COMPILED, built separately from the correctness set:
  `MODULE_CHECKS=PASS (experiment)`, parm `nss_tx_desc_qcn6122:(uint)`,
  ath11k.ko `079c19ed…`.
- HARDWARE VERIFIED: no.
