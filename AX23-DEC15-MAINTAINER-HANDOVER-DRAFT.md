# AX23 Dec 15 NSS performance campaign — maintainer handover draft

**Status:** campaign source, tools and reports published on the john35413 fork; maintainer update posted on Issue #10. No firmware release was made.
**Integration branch:** `research/dec15-nss-performance-integration`
**Validated source commit:** `571572c5e55d7371b0ca48be245558f5466ff87f`

## Executive summary

The eight-task campaign integrates the NSS telemetry collector and reporter, 12-pair hardware evidence analysis, a pbuf correctness fix, the LAN1/datapath investigation, ring-memory calculations, and a gated performance plan. The integration keeps the accepted 512/512 TCL baseline and the existing activation, memory, firewall and ownership protections. It introduces no speculative throughput tuning.

The pbuf correctness defect was that the 256 MiB profile requested `n2h_wifi_pool_buf=0`; the pinned driver rejects values below 32 before firmware messaging, while userspace suppressed the write error and a cached zero was accepted as success. The correction avoids issuing that invalid request, requires a successful current initialization and validates the remaining exact readbacks. It leaves the firmware-default Wi-Fi pool policy in place; the effective firmware pool remains unknown.

The integrated host suite passes. Hardware evidence is limited to the earlier attended ON-3b run reported by Sply/Veraxis. The available hardware was AX21 v5 with RTL8367S-VB; this does not establish behavior on AX23 v2 with RTL8367S. Throughput peaks and later drops were not captured as a synchronized sustained-rate time series. The unexplained GMAC/LAN1 counter anomaly remains unresolved.

## Campaign contributions and provenance

All seven task commits are ancestors of the integration head. The merge and Task 8 fixture corrections retain their individual history.

| Task | Commit | Contribution |
|---|---|---|
| 1 — telemetry collector | `83baf0d` | Schema-v2 timestamped complete NSS/WIFILI, per-device ath11k and Ethernet telemetry; explicit unavailable sources |
| 2 — reporter | `333932d3c5ae9434292e9cd12734bd1a15d0bd22` | Schema-v2/legacy parsing, per-radio identities, reset/missing handling and conservative INCONCLUSIVE verdicts |
| 3 — evidence analysis | `80bc1d1` | Reproducible analysis script and per-run CSV/JSON; 12 matched pairs and root-cause register |
| 4 — pbuf correctness | `f78226b` | Leave rejected Wi-Fi pool request unapplied; gate startup on fresh successful init and exact pbuf readbacks |
| 5 — datapath | `21e57db` | Reconciliation analysis and precise switch/GMAC diagnostic runbook; no forwarding change |
| 6 — ring/memory | `32e0298` | Exact ring DMA cost model and evidence-gated candidate decisions; no ring patch |
| 7 — performance plan | `ec0d42bb89e16796cd7f14eb15e82e8780dee628` | Prioritized hardware sequence, benchmarks, acceptance criteria and rollback gates |
| 8 — collector integration | `2e870ac732d06c815fd1e61129d569dbf61fd92e` | Clean merge of telemetry collector into Task 7 branch |
| Task 8 test isolation | `00c85370391395364b3b83f1006c799cf9287a4f` | Keep BusyBox ash DHCP `ip` lookup inside its fixture |
| Task 8 test isolation | `571572c5e55d7371b0ca48be245558f5466ff87f` | Ensure ash state-write failure test reaches the injected `mv` stub |

Operational changes from earlier tasks are confined to shell utilities/configuration and an init patch. The analysis, reporter, CSV/JSON, runbooks and plan are diagnostic/documentation work. Task 8 added only test-harness corrections. The final path audit found no changed C/header source, DTS, kernel driver source, module, firmware image or accepted artifact.

Detailed source and reasoning: [R1 evidence analysis](AX23-DEC15-R1-EVIDENCE-ANALYSIS.md), [root-cause register](AX23-DEC15-ROOT-CAUSE-REGISTER.md), [pbuf correctness](AX23-DEC15-PBUF-CORRECTNESS.md), [datapath investigation](AX23-DEC15-DATAPATH-INVESTIGATION.md), [datapath runbook](AX23-DEC15-DATAPATH-RUNBOOK.md), [ring tradeoffs](AX23-DEC15-RING-MEMORY-TRADEOFFS.md), [optimization plan](AX23-DEC15-OPTIMIZATION-PLAN.md), [hardware runbook](AX23-DEC15-HARDWARE-TEST-RUNBOOK.md), [integrated validation](AX23-DEC15-INTEGRATED-VALIDATION.md).

## Confirmed defects and corrections

1. **Telemetry truncation:** the old collector's 40-line WIFILI filter omitted the later QCN6122 block and important ring/resource counters. Schema-v2 collection now preserves full NSS and ath11k source blocks, identities and read-only Ethernet `ethtool -S` data. Missing inputs remain unavailable.
2. **Reporter interpretation:** indexed counters are retained per radio/PDEV; missing data is not zero, decreases are resets, and the reporter does not turn aggregate activity into a flow-ownership claim.
3. **pbuf false-success path:** source tracing confirmed that zero is rejected before firmware communication and a cached zero does not prove a firmware ACK. The init policy no longer asks for that unsupported zero value. Exact 802816-byte extra pool and high-water 16336 are retained. The firmware-default Wi-Fi pool is left alone.
4. **Task 8 validation fixtures:** the clean-export failure was caused by stripping a component from an already root-relative archive. The two ash fixture corrections are recorded above. The tests retain their original expected outcomes and negative controls.

No LAN1 forwarding, Ethernet flow-control, NSS ring, descriptor, OCM, DDR, CPU steering or Wi-Fi pool tuning defect was established by the available data.

## Validation results and evidence class

The integrated archive at `571572c` was extracted in native Ubuntu WSL under `/home/jfits` in one process. Python and shell tools, pinned fixtures, full host tests, focused negative controls, snapshot analysis and CSV/JSON reproduction passed. Exact counts and persistent log hashes are in [the integrated validation report](AX23-DEC15-INTEGRATED-VALIDATION.md). Headline result: 185/185 full host tests and 19/19 package tests; combined 204 PASS, 0 FAIL, 0 ERROR, 0 SKIP. The separate NSS status fixture passes all 79 checks under its default shell and dash; BusyBox ash reports 58 PASS and 2 explicit `tc`-applet SKIP groups (0 FAIL/ERROR).

- **Host-tested:** all changes and integration tests described above, including the pbuf failure controls and ash/dash fixtures.
- **Target-compiled:** no Task 8 target compilation was performed or required because the integrated operational correction changes init/userspace behavior and makes no kernel driver change. The ring task made no candidate patch. Do not describe the integrated branch as a newly target-compiled image.
- **Hardware-verified (inherited evidence):** the reported attended ON-3b boot passed its boot/profile gates on the tester; these records are summarized from the supplied hardware reports and are not a new Task 8 device run.
- **Hardware-unverified:** Task 4 pbuf behavior on-device, effective Wi-Fi pool value, ring exhaustion, allocation fallback, LAN1 discrepancy cause, packet loss attribution, and sustained throughput stability.

## Verified hardware observations and limits

The latest Issue #10 findings available at handover are Sply's Dec 15 comment [7719828203](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7719828203), following [7718303879](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7718303879). No newer hardware result was found.

From the supplied 24 legacy snapshots, the three 5 GHz ON windows have independently reproduced excess GMAC RX/LAN1 TX ratios of 1.77567, 1.77596 and 1.77772. LAN1 TX exceeds reconstructed total eth0 TX by 305,086 and 203,179 packets in runs 2 and 3. This does not reconcile to simple one-copy forwarding. Frame class, physical delivery and cause are unavailable; PAUSE frames are excluded from `lan1 tx_packets`, so they cannot explain the entire discrepancy by assumption.

Other reported/derived observations:

- CPU0 OFF 5 GHz average: 38.67–47.48%; ON: 4.40–7.95%. These are whole-window averages, not aligned with individual throughput dips.
- Indexed WIFILI counters show activity on the active band. Across six ON runs the reports give IPQ5018/0 637,967 TX and 646,551 RX-delivered; QCN6122/0 2,056,947 TX and 1,986,861 RX-delivered. These aggregate cumulative counters do not identify a flow.
- ON 5 GHz OCM payload allocation-failure deltas: 72,776, 70,578 and 43,073. Reported DDR/default payload allocation failures remained flat. OCM misses are not packet-loss counts and do not prove successful fallback.
- MemAvailable was reported at 59,328 kB idle and 55,528 kB after six ON traffic runs; this endpoint is not an in-load minimum. Slab increased from 23,668 to 25,320 kB. Available order-10 blocks were reported; none guarantee a particular future DMA allocation.
- Reported 5 GHz peaks over 900 Mbps falling toward 400 Mbps are not sustained throughput distributions. There is no synchronized one-second receiver series establishing median, p10, loss or causation.
- Reported ON 2.4 GHz dips occurred without the 5 GHz LAN1 anomaly. NSS ring-full, descriptor exhaustion and effective Wi-Fi pool evidence were unavailable in those legacy captures.

The evidence was collected on AX21 v5 / RTL8367S-VB (family D). AX23 v2 uses RTL8367S (family C); switch findings must not be generalized across those variants without a matching hardware run.

## Prioritized next experiments

1. **Reproduce ON-3b baseline** with schema-v2 telemetry and receiver-side one-second TCP series, fixed test path/RF conditions, both directions, at least three repetitions and a wired-path ceiling. Keep the 512/512 rings and existing pbuf policy.
2. **Resolve GMAC/LAN1 accounting** on unchanged baseline: time-aligned `ethtool -S eth0`, `wan`, `lan1`, CPU-port MIBs, pause counters, unicast/multicast/broadcast, octets and errors; receiver/sender counters and a LAN1 peer/tap if available. Include 5 GHz ON, 2.4 GHz ON and OFF controls. No flow-control or forwarding changes during diagnosis.
3. **Validate the pbuf correction separately** on an attended RAM boot. Capture init invocation result/output, values before/after, both radio identities, safety gates and recovery. Confirm only that no invalid zero request was issued and existing supported values match; do not claim firmware-default value or throughput improvement.
4. **Measure external QCN6122 pressure** with full indexed `wifili`, descriptor/completion, RXDMA/WBM/REO, OCM/DDR, per-device ath11k resources and memtrace snapshots during dips, alongside wired counters. Separate idle and load deltas; OCM misses alone do not satisfy the ring gate.
5. **QCN6122-only TCL 1024 A/B remains NO-GO.** Reconsider only after repeated active-ring full events precede dips, firmware slot/depth compatibility is confirmed, competing RX/wired/RF/descriptor explanations are weaker, and targeted ARM64/ABI/symbol/vermagic/dependency checks pass. Keep IPQ5018 at 512, descriptors/completions/pbuf unchanged, and compare the candidate against the immutable baseline under the published thresholds.

## Explicit decisions

| Item | Decision |
|---|---|
| Integrate completed collector, reporter, analysis and diagnostic reports | **GO — local integration complete** |
| Keep existing activation, ECM ownership, firewall serialization, memory gates and accepted images | **GO — preserved and host-checked** |
| 802816 extra pbuf and high-water 16336; leave Wi-Fi pool at firmware default | **GO — correctness policy; on-device confirmation pending** |
| Ethernet forwarding/PAUSE modification | **NO-GO — cause not established** |
| 1024 or 2048 TCL rings / descriptor changes / pbuf increase | **NO-GO — no qualifying resource evidence** |
| Claim sustained 800–940 Mbps or causal fix for dips | **NO-GO — target only; insufficient measurement** |
| Publish campaign branches and handover | **GO — published to the john35413 fork; Issue #10 update posted** |
| Flash or release firmware | **NO-GO — no firmware release or image change** |

## Operator instructions

Use the accepted OFF/ON-3b artifacts and the [hardware runbook](AX23-DEC15-HARDWARE-TEST-RUNBOOK.md). Run only attended RAM tests with the existing preflight and recovery gates. Record image SHA, board/switch revision, firmware, boot ID, clients, channels, link rates and exact traffic interval. Capture before/after telemetry and receiver-side rate series. Stop on the documented M1/M2, allocation, recovery, thermal, association, DHCP or ownership gates. Preserve raw files. Do not change rings, pbuf policy, flow control, bridge/VLAN state or accepted images during baseline diagnosis.

## Suggested eventual publication structure

1. **Fixes:** pbuf false-success correction and exact deployment/source scope, with test evidence and remaining on-device check.
2. **Diagnostic tooling:** schema-v2 collector, conservative reporter, analysis scripts, regression controls and hardware runbooks.
3. **Research results:** measured R1 hardware facts, accounting calculations, limitations and unresolved causes; clearly label device variant and evidence source.
4. **Follow-up experiments:** benchmark criteria and gated ring candidate; no performance claim until paired sustained hardware results exist.

## Publication record

Published task branches and exact heads:

| Contribution | Branch | Commit |
|---|---|---|
| Telemetry collector | `research/dec15-r1-telemetry` | `83baf0dad099810160ba26e0ac0d73de811e23c9` |
| Reporter | `research/dec15-r1-reporter` | `333932d3c5ae9434292e9cd12734bd1a15d0bd22` |
| Hardware evidence analysis | `research/dec15-r1-analysis` | `80bc1d106c7dcacc89ff64bef61890b7a76d7407` |
| Pbuf correctness | `research/dec15-nss-pbuf-correctness` | `f78226be822717cd724ba0c0d7c51e6a3f67a204` |
| Datapath diagnostics | `research/dec15-nss-datapath` | `21e57db79c15356b6d3f4f3b1c4a6844fe631b78` |
| Ring and memory research | `research/dec15-nss-ring-memory` | `32e0298e905adad874fae594b1b170f0c25f74a2` |
| Performance plan and runbooks | `research/dec15-nss-throughput-stability` | `ec0d42bb89e16796cd7f14eb15e82e8780dee628` |
| Consolidated integration | `research/dec15-nss-performance-integration` | `03366f0a72f26706d5fa2e8ff7efb7794a27e3c4` |

Issue #10 maintainer update: https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7732700727

Outstanding hardware dependencies remain: synchronized sustained-rate series; complete external-radio ring/descriptor/RXDMA/WBM/REO and OCM/DDR counters; full Ethernet and CPU-port MIB reconciliation; attended on-device confirmation of pbuf initialization behavior; and QCN6122 TCL depth/firmware compatibility. The 1024-entry QCN6122 TCL experiment remains NO-GO until those prerequisites are met.
