# AX23 NSS throughput stability and optimization plan

**Status:** hardware validation plan; no optimization is yet proven. Keep the accepted NSS baseline at 512/512 TCL entries, the current pbuf policy, existing ownership and activation safeguards, and the 16 MiB diagnostic M2 floor.

## Decision summary

The goal is stable 5 GHz accelerated performance approaching 800–940 Mbps when the wired path, RF, client and channel permit it, while retaining NSS offload, low host CPU load, memory margin and recovery reliability. The existing >900 Mbps peaks followed by roughly 400 Mbps are reported observations, not sustained throughput results. The 24 legacy snapshots lack synchronized receiver time series and do not establish ring exhaustion, pbuf fallback behavior, pause-frame causality or packet loss.

Use the sequence below. Each comparison changes one variable only, uses the same ON-3b baseline and is gated by the previous stage. Do not mix pbuf policy, ring depth, switch settings, IRQ/RPS, channel or firmware changes in a comparison.

| Order | Experiment | Current decision | Evidence required to advance |
|---:|---|---|---|
| 1 | Reproduce accepted ON-3b baseline with schema-v2 telemetry | **GO** | Passing existing gates; repeatable receiver-rate series and full counter snapshots for both directions |
| 2 | Attribute GMAC/LAN1 discrepancy using the Task 5 runbook | **GO, diagnostic only** | Synchronized switch CPU-port, GMAC, LAN1 peer/tap, pause and traffic-class counters |
| 3 | Validate the pbuf correctness fix independently | **GO, correctness/reliability only** | Separate attended RAM-only candidate; exact current-init result, readbacks and logs; no throughput claim from this test |
| 4 | Measure QCN6122 ring, descriptor, OCM and DDR pressure | **GO, unchanged configuration** | Per-second samples across an observed dip and complete before/after schema-v2 captures |
| 5 | QCN6122-only 1024-entry TCL A/B | **NO-GO until all gates pass** | Repeated active-ring full events aligned before dips, no stronger competing signal, firmware slot/limit confirmation and targeted build checks |

Issue #10 was checked through its latest available Dec 15 comments, 7718303879 and 7719828203; no newer hardware measurements were present. Veraxis's report describes 5 GHz peaks over 900 Mbps falling toward 400 Mbps, 2.4 GHz peaks around 240 Mbps with dips, and a 54.2 MiB MemAvailable endpoint after six ON traffic runs. These are motivating observations, not qualified baseline metrics. OCM payload allocation failures increased in ON windows while reported DDR allocation failures stayed flat; this is not proof of packet loss or a proven allocation fallback. The three ON 5 GHz GMAC RX excess/LAN1 TX ratios (1.77567, 1.77596, 1.77772) remain unexplained. The Task 5 reconciliation also found LAN1 TX exceeded reconstructed total eth0 TX by 305,086 and 203,179 packets in runs 2 and 3.

## Evidence discipline and instrumentation

Use collector 83baf0d and reporter 333932d without duplicating them. Save raw snapshots and client/server iperf3 JSON, per-second receiver samples, UART log and timestamps. Keep each radio/PDEV, ring, descriptor pool, queue, SoC, Ethernet interface and OCM/DDR pool identity separate. Record a missing source as `UNAVAILABLE`; never replace it with zero. Reject counter decreases/resets and ambiguous intervals. Aggregate WIFILI activity remains `INCONCLUSIVE` for flow ownership unless the actual flow's ECM rule and byte deltas are also captured.

Every traffic interval must have a common run ID and start/end markers, uptime, exact actual receiver duration and direction. Capture the radio rate/MCS, channel, width, RSSI/retries where available, link rates, temperature, CPU/per-core softirq/IRQ deltas, MemAvailable, slab, buddy orders, NSS counters and host `soc_dp_stats`/`tx_resource_stats`. Run an uninstrumented control beside any high-frequency sampled run to detect observer overhead. Keep diagnostic sampling to one-second cadence only after confirming it does not perturb the result.

The validated tester hardware is AX21 v5 with RTL8367S-VB (family D). Do not generalize its switch results to AX23 v2 RTL8367S (family C). Record detected switch ID/revision on every device. Do not change flow control, bridge membership, VLANs, firewall, CPU steering, pbuf values or radio configuration during baseline/diagnostic stages.

## Benchmark protocol

1. **Path ceiling:** with the same wired server, client, cabling and test ports, measure the practical wired ceiling in both directions. Use a quiet dedicated LAN with no Internet speed test, competing transfers or WAN service bottleneck. Retain peer interface counters. Treat this as a ceiling `C`, not a Wi-Fi result.
2. **Fixed conditions:** log board/switch family, exact image SHA and boot ID, profile/gate result, client model/driver, channel and width, band, position, antenna orientation, wired endpoint, link negotiation, ambient/temperature and power. Fix these for an A/B pair. Run OFF controls only as controls; do not alter the accepted OFF image.
3. **Order and repetitions:** for each condition use three repetitions minimum, interleaved as A-B-A-B-A-B (or randomized with recorded order). Allow the same 60 s warm-up and 60 s cool-down between repetitions. Make one configuration change per comparison. Restore A at the end and confirm it returns to its baseline range.
4. **TCP:** run single-stream (`-P 1`) upload and download (`-R`) separately, then four-stream (`-P 4`) upload and download. Each measurement lasts 60 s with one-second JSON intervals and saved server output. Use receiver bytes and actual interval duration for goodput.
5. **UDP:** upload and download separately at 70% and 90% of `C`, 60 s each, reporting achieved rate, jitter and receiver loss. If the endpoint cannot sustain the offered rate, mark the run invalid rather than attributing it to Wi-Fi.
6. **Latency:** measure idle RTT for 60 s immediately before load, then loaded RTT during each TCP and UDP run using a wired endpoint that does not share the Wi-Fi path where practical. Report median and p95. Preserve one-second latency samples.
7. **Stability and recovery:** after selecting the repeatable representative 5 GHz workload, run 30 min sustained load on A and any candidate B, then 10 min idle. Capture counters before, during the transition/dips and after. Verify link, DHCP/association, CPU, memory, kernel log, firmware recovery/error counters and counter settling.
8. **Separate diagnostic controls:** on unchanged ON-3b, capture 5 GHz ON in both directions and a 2.4 GHz ON control plus the unchanged OFF control. This distinguishes effects common to both bands from the 5 GHz-only counter anomaly. Do not combine these controls with a candidate patch.

For every run report the median and p10 of one-second receiver goodput, 60 s mean, fraction of seconds below 80% of `C`, longest such low interval, loss/jitter, TCP retransmits, idle/loaded RTT median and p95, CPU0/CPU1 and softirq use, minimum MemAvailable, slab/SUnreclaim, buddy orders, OCM and DDR pool gauges/failure deltas, per-radio counters, drops/errors, ring fullness, descriptor in-use/failures, pause/MIB deltas, and recovery time. Do not report only peak or aggregate speed-test values.

## Quantitative gates

These are pre-registered project acceptance thresholds, not results measured by the existing snapshots.

### Baseline quality and objective

- The run is valid only when all three repetitions use the same test path and RF configuration, no source is missing for the metric being claimed, counters are monotonic within the interval, and the wired endpoint demonstrates enough capacity.
- The performance objective is a median sustained receiver rate of at least **800 Mbps** on eligible 5 GHz conditions, with one-second p10 at least **max(700 Mbps, 80% of C)**, and fewer than **5%** of measured seconds below **80% of C**. If the measured RF/client ceiling is lower, report the attainable measured ceiling and do not claim the 800 Mbps objective was achieved.
- Across a qualification set, single-stream TCP is required; multistream is diagnostic and may not mask a single-flow regression. Upload and download are reported independently.
- UDP at 70% of C must show no more than **0.1%** receiver loss; at 90% of C no more than **1.0%**. Compare jitter with the paired baseline and report absolute values; an offered-rate run that cannot be sustained is a failure of that condition, not evidence that the router achieved the offered rate.

### Candidate performance GO

A candidate is a performance improvement only when all three paired repetitions show the same direction of change and the candidate achieves either:

- at least **10% higher p10 goodput** and at least **50% fewer** one-second intervals below 80% of C; or
- at least **10 percentage points** more time at/above 80% of C, with p10 not lower.

In both cases, the candidate median must not regress by more than **5%**, and loaded RTT p95 must not regress by more than **10% or 5 ms, whichever is larger**. Report all paired values and baseline run spread; these thresholds do not turn three repeats into broad statistical proof. Keep a candidate only after extended load also passes.

### Reliability, resource and stop gates

- Keep existing activation gates and memory protections. M1 below **37 MiB** means do not proceed to probe; diagnostic M2 below **16 MiB** means stop the traffic run. A candidate may not reduce minimum MemAvailable by more than **2 MiB** versus the paired baseline minimum even when it remains above the floor.
- Stop immediately for Oops/BUG/panic, Q6/WCSS/NSS firmware crash or recovery, watchdog/reset, unexpected ownership/activation change, new host allocation failure or rising `nbuf_alloc_errors`, page allocation errors, loss of DHCP/association, radio disconnect, or platform thermal-limit/throttling event. Do not induce recovery to test a hypothesis.
- After load, no new recovery/error/drop counter may continue increasing during the 10 min idle recovery. MemAvailable must return within **max(2 MiB, 5%)** of its pre-load value within 10 min. Failure is a NO-GO even if throughput is higher.
- For an asserted ring bottleneck, require repeated increments in the correct *active attached-radio* TCL-full event during or immediately before dips, evidence that the corresponding ring is mapped and used by firmware, and no correlated descriptor/completion, RXDMA/WBM/REO, OCM/DDR, switch/PAUSE, RF or endpoint limitation that better explains the dip. A cumulative event after the interval is not enough to establish ordering.

Any stop condition returns to the last accepted RAM-test baseline through the documented power-cycle/recovery procedure. Preserve logs. No NAND/flash writes.

## Prioritized experimental matrix

| Priority | Comparison / question | Single variable | Minimum workload and capture | Benefit / risk / cost | GO / NO-GO |
|---:|---|---|---|---|---|
| 0 | Does the reported instability reproduce, and what is sustained baseline? | None; accepted ON-3b only | Step 1 protocol; 5 GHz TCP P1/P4 both directions, UDP both directions, three reps; one 30 min representative load | Highest diagnostic value; negligible implementation risk; moderate operator time | GO to diagnosis only if gates pass and time series are valid; otherwise fix measurement conditions, not firmware |
| 1 | Can the GMAC/LAN1 discrepancy be assigned to frames, PAUSE, switch accounting or forwarding? | None; read-only instrumentation | Task 5 runbook: 5 GHz ON upload/download, 2.4 ON and OFF controls; full `ethtool -S eth0/wan/lan1`, CPU-port `s00_p06_*`, `dot3OutPauseFrames`, MMC pause, all class/byte counters, peer counters and tap if available | Highest causal value for datapath anomaly; no setting risk; moderate to high operator cost | No forwarding/flow-control change until accounting reconciles or wire evidence identifies the mechanism |
| 2 | Does the pbuf correctness change preserve safe behavior and expose truthful configuration status? | Init-script policy only: stop issuing invalid Wi-Fi pool=0 write; preserve extra pool 802816, high-water 16336 and all else | Separate ON-only attended RAM candidate; before/after init exit/output/readback, kernel log, OCM/DDR, memory, same 5 GHz representative workload and recovery; three reps | Correctness/diagnostic benefit; low resource cost but image/boot risk; moderate cost | GO for correctness if the current invocation is explicitly successful, settings/readbacks match policy, no errors and recovery passes. Do not claim a throughput gain or effective firmware pool size |
| 3 | Which resource changes during the dip? | None; unchanged 512/512 and pbuf policy | Per-second external WIFILI, n2h, drv, per-radio `soc_dp_stats`, `tx_resource_stats`, CPU/IRQ, memtrace, Ethernet MIBs; uninstrumented control; three repeatable runs per direction | High gating value; no implementation risk; highest capture/analysis cost | Advance only a source-supported resource signal; OCM misses alone are not loss or fallback proof |
| 4 | Does extra QCN6122 TCL capacity reduce ring-full events and low-tail instability? | QCN6122 TCL 512→1024 only | Only after priority 3 gates and source/firmware/build gates; paired baseline/candidate, identical matrix, three reps, 30 min stress and recovery | Potential burst tolerance; 16 KiB exact extra coherent DMA; moderate firmware/fragmentation/latency risk; high build and hardware cost | **NO-GO now.** Candidate GO only with ring-pressure evidence and all performance, reliability, memory and compatibility thresholds passed |
| 5 | Would 2048 help beyond a successful 1024? | QCN6122 TCL 1024→2048 only | New evidence review after a successful 1024 run; separate candidate and test | Speculative additional 32 KiB vs 1024; higher fragmentation, queue-latency and compatibility risk | **NO-GO** unless 1024 improves but recurrent active-ring pressure remains; never skip 1024 |

## Current evidence versus hypotheses

**Measured/derived:** ON-3b boot and validation gates passed on the tester; indexed aggregate per-radio activity advanced only on the active band; ON host CPU use was much lower than OFF in the snapshot intervals; the three 5 GHz ON packet-accounting ratios are approximately 1.776; OCM allocation-failure counters increased; DDR allocation-failure counters did not; endpoint MemAvailable after six runs was 54.2 MiB. The data and limitations are detailed in the Task 3–6 reports.

**Not established:** sustained throughput distribution, root cause of 400 Mbps dips, ring exhaustion, descriptor starvation, successful allocation fallback, packet loss caused by OCM misses, PAUSE contribution, duplicate traffic, effective firmware Wi-Fi pool setting, and whether a ring-depth change improves performance. The 800–940 Mbps goal and thresholds above are targets/acceptance rules only.

## Task 8 integration requirements

Task 8 should integrate only a candidate that has a local isolated commit, source and firmware compatibility evidence, passing targeted build/ABI/symbol/vermagic/dependency checks where code changes, and a hardware A/B result meeting this plan. Keep the accepted OFF image and baseline immutable. Cherry-pick only the independently justified change; preserve 512/512 unless a separate ring candidate meets its gate. Re-run the collector/reporter schema-v2 compatibility tests, focused negative controls, full host suite, artifact and safety gates, and final report reconciliation. Integrate no candidate on the basis of peaks, unaligned aggregate counters or a single run. Keep rollback steps and exact image/source hashes in the integration record. Task 8 must not silently combine pbuf, ring, switch, CPU steering or memory changes.

## Inputs

- `AX23-DEC15-R1-EVIDENCE-ANALYSIS.md`
- `AX23-DEC15-ROOT-CAUSE-REGISTER.md`
- `AX23-DEC15-PBUF-CORRECTNESS.md`
- `AX23-DEC15-DATAPATH-INVESTIGATION.md` and `AX23-DEC15-DATAPATH-RUNBOOK.md`
- `AX23-DEC15-RING-MEMORY-TRADEOFFS.md`
- Issue #10 comments [7718303879](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7718303879) and [7719828203](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7719828203)

No firmware, accepted image, hardware configuration or upstream publication was changed for this plan.
