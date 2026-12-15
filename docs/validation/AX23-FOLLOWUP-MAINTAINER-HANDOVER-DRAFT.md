# AX23 v2 NSS: Dec 15 follow-up maintainer handover (DRAFT, not sent)

**Nothing in this campaign was pushed, posted or flashed.** The ON-3b and OFF
images are unchanged. Nothing here is a production-readiness, throughput or
stability claim.

## Branches (local only)

| Branch | Head | Content |
|---|---|---|
| `research/dec15-followup-correctness` | see `outputs/dec15-followup/followup-export.meta` | consolidated correctness fixes, no descriptor experiment |
| `research/dec15-qcn6122-txdesc-experiment` | correctness head + 1 | 8192 QCN6122 TX descriptors behind `ath11k.nss_tx_desc_qcn6122` (default 4096) |
| `research/dec15-nand-ab-safety` | `664fbf3` | NAND A/B sysupgrade fail-closed (already the base of the correctness branch) |

## Commits on the correctness branch (on top of `beca886`)

| Commit | Area | Evidence |
|---|---|---|
| `664fbf3` | sysupgrade A/B fail closed | HOST TESTED |
| `dfb1ce3` | nss-drv n2h extra pbuf fail closed; ath11k ctx teardown (09) | HOST TESTED (+ negative control); TARGET COMPILED per integrated doc |
| `b724be2` | ath11k RADIO_BUF_CFG length + ACK (10) | HOST TESTED (apply); TARGET COMPILED per integrated doc |
| `c7a7f4a` | fw4 guard: untyped include, nft include files | HOST TESTED 21/21 (+ negative control) |
| `9feb54d` | nss-dwmac-up ECM init: conntrack events, idempotent load, front-end check | HOST TESTED 9/9 |
| `2bf5321` | AX23 pbuf sizing on wired-only boots | HOST TESTED 16/16 dash+ash |
| `aa00ec7` | 99-nss-topology: disable before early exit; AX23 DSA-only | HOST TESTED (+ negative control) |
| `9058ba9` | ramboot logcheck: no verdict = UNKNOWN | HOST TESTED on 9Wi1RiFi |
| `75bb38b` | reporter real headers/per-SoC/per-port; collector additions; ash tc stub | HOST TESTED (+ negative control) |
| `c396a3f` | R1 analysis JSON regenerated (CSV identical) | HOST TESTED |
| `39e078e` | test fixes (failed_ecm count; run_dw tc stub) | HOST TESTED |
| `522be01`, `4802c25` | the ten Dec 15 follow-up documents; compile record | n/a |
| `d9c4735` | patch 10: a late RADIO_BUF_CFG reply cannot complete the next wait; timeout stops the remaining ranges | TARGET COMPILED |
| `2d8492f` | F2: wired-only ECM vs flow offloading, one owner per boot, `mode=wired-ecm` fw4 guard | HOST TESTED (8 new tests + negative control) |
| `80c32fc` | patch 10: RADIO_BUF_CFG on its own completion; one timeout wedges the SoC (supersedes the `d9c4735` flag) | TARGET COMPILED; invariants HOST TESTED 6/6 |
| `11877dd` | fw4 guard: a wired-mode script that creates a flowtable takes over flow ownership (ECM stopped and defuncted) | HOST TESTED (5 tests + negative control) |
| `f9db230` | docs: family C/D wording | n/a |

**Validation:**
- 257 host tests OK, 29/29 runner steps.
- nss-status 79/79 in dash and in BusyBox ash.
- Two RAM-test image checks NOT RUN (unverified).

**ARM64 target compile:** both module sets pass `check-modules.sh`.
- ath11k.ko: correctness `f35d78c7…`, candidate `c40bf1b4…`.
- qca-nss-drv.ko `d7084f76…`.
- The full list is in the integrated validation doc and `build/ARTIFACTS.SHA256`.

**Branches:** correctness at the docs head; experiment = correctness + patch 11
only (124 lines).

**Upstream at review:** `63a0a93`. The newest Issue #10 comment is still
`7739189626`. Release `v0.8.1-refb-ramtest-3b`.

## For the maintainers (Sply, kuncy7)

1. **Upstream candidates**, which are small and self-contained:
   - the n2h extra pbuf fail-closed path (it applies after feed patch 0154);
   - ath11k 09 (context teardown) and 10 (RADIO_BUF_CFG length and ACK);
   - the fw4 guard include checks.
2. **Findings with no patch:**
   - LOW profile 512 connections is rejected by the 1023 quanta mask, so the
     firmware keeps 1024.
   - Three TCL slots are advertised against one allocated ring pair; slots 1
     and 2 alias `srng_list[0]`.
3. **Hardware asks, in order** (RAM boot only, attended):
   1. ON-3b-equivalent boot with the correctness branch. Check the collector
      output and the RADIO_BUF_CFG ACK in the log (patch 10 can add one 5 s
      wait per radio if the firmware is silent).
   2. Wired-only boot. Check the pbuf values 802816 / 16336 and that the Wi-Fi
      pool is unchanged.
   3. Wired-only flow ownership: enable flow offloading in LuCI with ECM up.
      The reload must be refused and the old rules kept. After a reboot, ECM
      must not load and the flowtable must be active.
   4. QCN6122 descriptor A/B (4096 vs 8192), same unit and same client
      position, three runs each, with the collector at before, mid and after.

## Blockers and limits

See `outputs/dec15-followup/BLOCKERS.md`.
