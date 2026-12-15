# AX23 v2 NSS: Dec 15 follow-up integrated validation

## Provenance

| Item | Value |
|---|---|
| Consolidated branch | `research/dec15-followup-correctness` |
| Validated code commit | `f9db230aebe6847f68b45e908575ca530ab6b312` (base `beca886`) |
| Source archive | `outputs/dec15-followup/followup-source.tar`, sha256 `c5c34a9a7d2e9cd4f84ccc49cbcdbc8c2bf57cf9ad39cd7ea5471179268d5439` (`followup-export.meta`) |
| Changed files vs base | 45 (`followup-changed-files.txt`) |
| Runner | `outputs/dec15-followup/validate-followup-wsl.sh`: one Ubuntu WSL invocation, native ext4, dash and BusyBox ash |
| Tools | Linux 6.6.87.2-microsoft-standard-WSL2, Python 3.14.4, dash, BusyBox v1.37.0 (Ubuntu 1:1.37.0-7ubuntu1), gcc 15.2.0 |
| Logs | `outputs/dec15-followup/validation/` (stdout, stderr, `step-exit-codes.tsv`, per-step logs) |

### Fixtures, checked in the same invocation

| Fixture | Check |
|---|---|
| firewall4 `fw4` (b6e5157) | git blob `d9ac8a19fb6247661b5b8bc73e8c73fb91c6b826` |
| `qca-nss-pbuf.init` | sha256 `5e3721c7061876a4f994a5feda07038728078311d2b78a3f1b31ba823d6e2d4e` |
| `qca_ppe_nss.c` | git blob `df84dd31c6283faa8615db33b8eb3839c47dd174` |
| `bootlog-9Wi1RiFi.txt` | sha256 `4000f1d66b32bc7d73bd4231321f3413f6b72eb4c5e69e7d74433805b5d33df4` |
| `nss_n2h.c` (feed-patched) | sha256 `96802e4c239206df73494dae1cf0d285e3570630b10de175ba559c6a1334c3b1` |
| REfgZqHG | sha256 `505f317b…` (`outputs/dec15-followup/evidence/`) |
| openwrt-nss-edma ref | `13b4ecfdaf944be08f4bc467b88ef5744e155f4d` |
| core | `98b1185d039344553aaf8270d0661cfad4f0a54d` |

## Protected-path audit

The audit **PASSED**.

Allowed changes:
- `research/wifi-nss-ref-b/nss-drv-ports/*.patch`;
- `research/wifi-nss-ref-b/ath11k-ports/*.patch`;
- `tests/fixtures/nss-n2h/*`.

Confirmed absent:
- any other `.c` or `.h`, DTS, `.ko`, `.itb`, `.bin` or `.mbn` file, and
  anything under `target/linux` or `drivers`;
- any `nss-radio-priority` change;
- the descriptor experiment.

The 802816, 16336 and `wifi=unchanged` pbuf values are still in place.

## Results: 29 steps, 0 failed, `ALL_FOLLOWUP_VALIDATION_STEPS=PASS`

| Suite | dash | BusyBox ash |
|---|---|---|
| Host unittest suite (`tests/host`, `AX23_VALIDATE_SHELLS='dash busybox-ash'`) | **257 run, OK, 0 skipped** (238 → 246 with F2 → 257 with the patch 10 invariants (6) and the fw4 hand-over (5)) (single run, both shells inside) | — |
| `nss-wifi-experiment.test.sh` | 100/100 | 100/100 |
| `nss-wifi-init-fallback.test.sh` | 6/6 | 6/6 |
| `ax23-pbuf.test.sh` | 16/16 | 16/16 |
| `nss-status.test.sh` | 79/79, 0 SKIP | **79/79, 0 SKIP** (was 58 + 2 skipped groups) |
| shell syntax (11 scripts) | PASS | PASS |
| fw4 fixture `busybox ash -n` | — | PASS |

The previous integrated run was 185. The +53 host tests, counted per module
from the two logs, are:
- `test_ax23_ab_sysupgrade` +22 (NAND A/B);
- `test_ax23_nss_n2h_buf_pool` +12;
- `test_fw4_ecm_flowtable_guard` 12 → 21, then 25 with F2;
- `test_nss_dwmac_ecm_gate` 3 → 9, then 13 with F2;
- `test_ax23_report_r1` 6 → 9;
- `test_ax23_validation` 39 → 40.

| Package/research Python tests | Result |
|---|---|
| dsa-fw-mask | 5/5 |
| nss-dwmac-defaults | PASS (all named scenarios) |
| ra74-dma | PASS |
| switch-init | 13 PASS |
| tagger-guard | 2 OK |
| wifi-autoload | 15 OK |
| wifi-experiment | 19 OK |
| fw-mbn-links | ALL PASS (8): pinned core and ref Makefiles from git objects |
| pbuf-ecm-owner | 3/3 in dash and ash; the unpatched negative control is detected |
| ramboot-logcheck | 0 failures |
| ramtest-artifacts | ALL PASS |
| stage4a-ramtest-check | 37 OK |
| switch-pkg-staging | ALL PASS (exercises the stage script with the new step 3b) |
| ramtest-config, ramtest-safety | **NOT RUN, UNVERIFIED**: they need a built RAM-test tree and candidate images, and this branch does not change their scripts |

| Other | Result |
|---|---|
| logcheck on 9Wi1RiFi | UNKNOWN, exit 2 (expected; it was a false PASS before) |
| Reporter: 24 snapshots, 12 matched pairs | 12/12 INCONCLUSIVE (expected) |
| R1 analysis reproduction | per-run CSV and JSON, datapath CSV and ring-budget CSV byte-identical; `verify_r1_analysis` PASS |
| compileall | PASS |

### Negative controls (each run when its fix was made; logs in the session record)

| Fix | Control | Result |
|---|---|---|
| n2h | `AX23_N2H_UNPATCHED=1` | 7/9 fail |
| fw4 | old patch and old flow-arm | 6 bypass tests fail, 3 controls pass |
| ECM gate | old file | harness setUpClass error |
| pbuf | old 0002 | rc 1 at the first wired case |
| topology | old defaults | AssertionError |
| logcheck | old script | exit 0 on 9Wi1RiFi |
| reporter | old file | 2 errors and 1 failure on the 3 new tests |

## Target compile

**TARGET COMPILED: both the correctness branch and the descriptor candidate,
built separately. `MODULE_CHECKS=PASS` for each.**

How it was built:
- Ubuntu WSL, in its own worktree of core `98b1185`, with nss feed `dfbcb502`
  and ref `13b4ecf`.
- Scripts in `outputs/dec15-followup/build/`:
  - `build-target-compile.sh` (stage → defconfig → assert the NSS symbols);
  - `build-fix-config.sh`;
  - `build-final.sh`, which uses patch 10 as of the final form (dedicated
    completion) and adds patch 11 for the candidate only.
- All module, source and config hashes are in `build/ARTIFACTS.SHA256`.
- The build tree then had `make clean` run on it (toolchain kept).

Build history:
- The first build compiled ath11k without NSS, because defconfig ran before
  staging. It was caught by the check that ath11k must depend on
  `qca-nss-drv`, and it was rebuilt.
- The WSL VM also restarted mid-build once. That was resumed; it was not a
  compile failure.

`check-modules.sh` checks each of the 7 modules:
- aarch64 ELF relocatable;
- vermagic `6.18.55 SMP mod_unload aarch64`;
- every undefined symbol resolved against the kernel and built symvers;
- no GPL-only export used by a non-GPL module;
- every symbol namespace imported;
- ath11k depends on `qca-nss-drv`;
- patch markers in the compiled sources:
  - n2h 0999 (`nss_n2h_buf_pool_wedged`);
  - 09 (`ab->nss.ctx = NULL`);
  - 10 (`sizeof(struct nss_wifili_radio_cfg_msg)`, `buf_cfg_pending`);
  - 11 is absent from the correctness build and present in the candidate
    (`parm nss_tx_desc_qcn6122:(uint)`).

| Module | correctness sha256 | candidate sha256 |
|---|---|---|
| ath11k.ko | `f35d78c729dca0827cac4d8b0a31681c205d8d026da34799a89c7ed5a24b880b` | `c40bf1b41675e22a9569873fd8f01ac1a21bf276fee036c7fd8734aec23a14de` |
| ath11k_ahb.ko | `58d44631a0bb70e78b89d931bfeb649a95f94bd5c1138b9189665de2d3a3e7f5` | `c763860fa95f389a307d0e12e8eae936b41e3ef706ba54ada8f3d3034242b1a7` |
| mac80211.ko | `ce2599526ea8c359ec5ce8b5e088af65e082f0e05f15ee95719575aada43d29e` | same |
| cfg80211.ko | `d713dba5c5c380f322e5ae3918c5f9508e22519ec963b9d9a0e1959f0370b670` | same |
| compat.ko | `971d76bff4818d011253dd9688d4058cafd9142e562ea789ed3799842a70794f` | same |
| qca-nss-drv.ko (0999) | `d7084f76fbae9f608c6b7abe87d38854b5d60529073d5bb26fc7c71ee3e4f3de` | same |
| qca-dwmac-nss.ko | `0092bea509f0015f2914d06902c0632cf4efc84dea3f019b338356b56fa5ae7e` | same |

The modules are kept, each set with its SHA256SUMS, in
`build/modules-correctness/` and `build/modules-experiment/`. They are compile
evidence only: no image was built.

### Firmware-facing sizes (from the compiled sources and headers)

- `nss_wifili_radio_cfg_msg`: 12 B. That is `radio_if_num` 4 plus a union of
  `radio_cmd_msg` 8 and `radio_buf_cfg_msg` 8, measured with gcc on
  `nss_wifili_if.h`. Patch 10 sends `sizeof()` of it.
- TX desc `WIFILI_NSS_TX_DESC_SIZE` is 80 B and ext desc
  `WIFILI_NSS_TX_EXT_DESC_SIZE` is 160 B. The chunk size is
  `WIFILI_NSS_TX_DESC_PAGE_LIMIT` × 1024, with at most 96 pages.
- WBM release (completion) entry `hal_wbm_release_ring`: 8 + 3×4 + 8 + 4 = 32 B.
- Descriptor pools: (N + num_pool) × size, with num_pool = 1 per SoC.
  - At N = 8192 (candidate, QCN6122 only):
    - 655,440 B in 3 chunks;
    - ext 1,310,880 B in 6 chunks.
  - At N = 4096:
    - 327,760 B in 2 chunks;
    - ext 655,520 B in 3 chunks.
  - Delta: 983,040 B.
- Completion ring: `min(DP_TX_COMP_RING_SIZE, ath11k_nss_256m_tx_desc)` entries,
  so 4096 → 8192 entries is +131,072 B.
- **Exact extra memory with the candidate enabled: 1,114,112 B (1088 KiB)**, on
  the QCN6122 only. The IPQ5018 is unchanged, and with the parameter at its
  default of 4096 the change is 0.

### DMA allocation and cleanup (SOURCE VERIFIED, HOST TESTED where a harness exists)

- **n2h extra pbuf (0999):**
  - Each batch is mapped and checked with `dma_mapping_error`.
  - On a send failure or NACK, only the current batch is unmapped and freed.
    Earlier ACKed batches belong to the firmware and are kept.
  - On timeout, the batch is left mapped and the core is wedged. Later
    requests get `-EIO`.
  - A late ACK or NACK only sets the response and the completion. It cannot
    free anything, because the free happens only on the requester's own path,
    and that path has already returned.
  - Host harness: 12/12, including the late-NACK `TT` scenario.
- **RADIO_BUF_CFG (10, final form):** see the ABI review, section H1. In
  short:
  - It has its own completion and response.
  - One timeout wedges the SoC, so no later request exists for a late reply to
    answer.
  - TARGET COMPILED, and the invariants are pinned by a host test (6/6).
  - `d9c4735`'s pending flag still had a window: a callback already past its
    check could complete a re-armed shared wait.

## Evidence register (this campaign)

| ID | Finding / change | Label |
|---|---|---|
| E1 | QCN6122 SW TX descriptor exhaustion under download (R-15-1) | HARDWARE VERIFIED counters; mechanism HYPOTHESIS |
| E2 | TCL/HW descriptors not limiting (R-15-2) | HARDWARE VERIFIED |
| E3 | Upload PAUSE from CPU port, 2.5G→1G (R-15-3/4) | HARDWARE VERIFIED counters; timing HYPOTHESIS |
| E4 | OCM pbuf alloc failures grow (R-15-5) | HARDWARE VERIFIED; impact HYPOTHESIS |
| E5 | n2h extra pbuf leak / UAF / positive return | SOURCE VERIFIED; fix HOST TESTED |
| E6 | ath11k NSS ctx not cleared on unregister | SOURCE VERIFIED; fix HOST TESTED (apply) |
| E7 | RADIO_BUF_CFG 8 vs 12 B, NULL callback | SOURCE VERIFIED; fix HOST TESTED (apply) |
| E8 | LOW profile 512 rejected by quanta mask | SOURCE VERIFIED; not patched |
| E9 | 3 TCL slots vs 1 allocated pair | SOURCE VERIFIED; impact HYPOTHESIS; not patched |
| E10 | fw4 untyped include / include files bypass | SOURCE VERIFIED; fix HOST TESTED |
| E11 | conntrack events=2 → no ECACHE for ECM | SOURCE VERIFIED; fix HOST TESTED |
| E12 | AX23 pbuf sizes skipped on wired-only boots | SOURCE VERIFIED; fix HOST TESTED |
| E13 | 99-nss-topology early exit before disable; vlan-trunk on AX23 | SOURCE VERIFIED; fix HOST TESTED |
| E14 | logcheck false PASS on 9Wi1RiFi | HOST TESTED |
| E15 | reporter loses real wifili counters; SoC/port collisions | HOST TESTED |
| E16 | QCN6122 8192 descriptor candidate | HARDWARE UNVERIFIED (experiment branch) |
| E18 | Wired-only ECM vs LuCI flow offloading (F2) | SOURCE VERIFIED; fix HOST TESTED (8 tests + negative control); HARDWARE UNVERIFIED |
| E19 | Late RADIO_BUF_CFG reply could complete the next wait (also through `d9c4735`) | SOURCE VERIFIED; fix TARGET COMPILED, invariants HOST TESTED |
| E20 | Wired-mode script include creates a flowtable while ECM owns flows | SOURCE VERIFIED; hand-over HOST TESTED (5 tests + negative control); transient split HYPOTHESIS |
| E17 | Sply's review figures (7739189626) | MAINTAINER REPORTED; reconciled with REfgZqHG in the evidence analysis |

## Not claimed

- No sustained 900 Mbps.
- Throughput instability is not solved.
- No production readiness.
- No hardware run with any of these changes.
- The accepted ON-3b and OFF images are unchanged.
