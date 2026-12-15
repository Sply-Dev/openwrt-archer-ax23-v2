# AX23 v2 NSS: Dec 15 follow-up integrated validation

## Provenance

| Item | Value |
|---|---|
| Consolidated branch | `research/dec15-followup-correctness` |
| Validated code commit | `39e078eea10077d208c117dc09d9dca762ecda18` (base `beca886`) |
| Source archive | `outputs/dec15-followup/followup-source.tar`, sha256 `f1d348223769f1999644cd1207e59c02d4f24dcb17363c35b419c9a93b799b44` (`followup-export.meta`) |
| Changed files vs base | 35 (`followup-changed-files.txt`) |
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
| Host unittest suite (`tests/host`, `AX23_VALIDATE_SHELLS='dash busybox-ash'`) | **238 run, OK, 0 skipped** (single run, both shells inside) | — |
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
- `test_fw4_ecm_flowtable_guard` 12 → 21;
- `test_nss_dwmac_ecm_gate` 3 → 9;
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
| ramtest-config, ramtest-safety | **NOT RUN**: they need a built RAM-test tree and candidate images, and this branch does not change their scripts |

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

**NOT YET TARGET COMPILED with NSS. A rebuild is in progress.**

- Script: `outputs/dec15-followup/build/build-target-compile.sh`. Ubuntu WSL,
  own worktree of core `98b1185`, nss feed `dfbcb502`, ref `13b4ecf`.
- First run: the toolchain, the kernel (6.18.55) and every module compiled,
  and every module passed the checks (`module-check-correctness.log`):
  - aarch64 ELF;
  - vermagic `6.18.55 SMP mod_unload aarch64`;
  - all undefined symbols resolved;
  - no GPL-only or namespace violations.
- qca-nss-drv **with the 0999 n2h patch** is TARGET COMPILED.
- That run's ath11k is not valid evidence. The script ran `make defconfig`
  before staging, which dropped `ATH11K_NSS_SUPPORT`, so ath11k was built
  without NSS and patches 09 and 10 were not compiled.
- The script is fixed (stage → defconfig → assert symbols). The rebuild is
  `build-fix-config.sh`.
- Next: run `check-modules.sh /home/jfits/ax23-dec15-build/core`, which now
  also requires ath11k to depend on qca-nss-drv. Then stage patch 11 and run
  `check-modules.sh … experiment`.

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
| E17 | Sply's review figures (7739189626) | MAINTAINER REPORTED; reconciled with REfgZqHG in the evidence analysis |

## Not claimed

- No sustained 900 Mbps.
- Throughput instability is not solved.
- No production readiness.
- No hardware run with any of these changes.
- The accepted ON-3b and OFF images are unchanged.
