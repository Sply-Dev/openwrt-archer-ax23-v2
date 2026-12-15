# AX23 Dec 15 R1 hardware evidence analysis

## Scope and method

This analysis uses the 24 existing E snapshots in `outputs/dec15-r1-reporter/snapshots/`: six OFF and six ON matched before/after pairs (three 2.4 GHz and three 5 GHz per condition). It does not repeat collection or reporter validation. `tools/validation/analyze_r1_snapshots.py` re-parses the original text; the per-pair results are in `outputs/dec15-r1-analysis/per-run.csv` and `.json`.

These are legacy E captures. Their raw `wifili` debugfs block is truncated before the attached QCN6122 PDEV and lacks the v2 `ethtool -S` output. However, the separately captured NSS status summary contains cumulative indexed per-radio TX-sent, RX-REO and RX-delivered counters, and includes the GMAC NSS port and DSA WAN/LAN1 packet summaries. Thus those summaries support per-run deltas and a packet-count discrepancy calculation; they do not supply byte counts, pause MIBs or per-flow attribution.

## Measured and derived results

### CPU and softirq

CPU percentages are derived from Linux `/proc/stat` counter deltas divided by each pair's measured uptime interval. Softirq percentage uses the `softirq` tick delta over total CPU ticks; NET_RX event deltas are separately available in the raw snapshots. OFF 5 GHz CPU0 utilization was **38.67%, 45.57%, 47.48%**, agreeing with Sply's corrected 38.7–47.5% interval. ON 5 GHz CPU0 was **5.57%, 4.40%, 7.95%**; CPU0 softirq was **2.38%, 0.02%, 3.04%**. This supports a marked reduction in host CPU load in these runs; it does not establish a sustained throughput rate.

### Per-radio packet deltas

Recovered from the NSS status table (cumulative since boot), not the truncated debugfs lines. Values below are TX sent / RX REO / RX delivered:

| Condition | Run | IPQ5018/0 | QCN6122/0 |
|---|---:|---:|---:|
| ON 2.4 GHz | 1 | 191,770 / 455,689 / 231,450 | 101 / 0 / 0 |
| ON 2.4 GHz | 2 | 234,173 / 378,716 / 193,205 | 2 / 0 / 0 |
| ON 2.4 GHz | 3 | 211,266 / 435,555 / 221,439 | 0 / 0 / 0 |
| ON 5 GHz | 1 | 5 / 0 / 0 | 667,801 / 1,236,660 / 629,253 |
| ON 5 GHz | 2 | 0 / 0 / 0 | 682,505 / 1,405,046 / 709,839 |
| ON 5 GHz | 3 | 1 / 0 / 0 | 705,871 / 1,277,287 / 647,367 |

The band isolation is clear in these counter deltas. OFF snapshots do not print the indexed radio summary, so OFF per-radio deltas are unavailable. No per-radio byte counters are present in these captures.

### GMAC, WAN and LAN1 discrepancy

For ON 5 GHz, compute **GMAC RX excess = delta(eth0 NSS RX offloaded) + delta(eth0 NSS RX to-host) − delta(DSA WAN RX packets)**, then divide by delta(DSA LAN1 TX packets). This uses available packet counters and includes host exceptions, as in Sply's revised calculation:

| Run | GMAC RX excess | LAN1 TX packets | Ratio |
|---:|---:|---:|---:|
| 1 | 584,422 | 329,128 | 1.77567 |
| 2 | 1,802,379 | 1,014,874 | 1.77596 |
| 3 | 1,511,779 | 850,403 | 1.77772 |

These reproduce Sply's reported values. The discrepancy is measured; its mechanism is not. Legacy captures contain no `ethtool -S` switch CPU-port counters or pause-frame counters, so 802.3x PAUSE cannot be confirmed or ruled out. Ratios outside the three ON 5 GHz runs are not interpreted as this reported phenomenon. WAN/GMAC values count different observation points and are not themselves a packet-loss measurement.

### OCM and DDR pbuf pools

The OCM payload allocation-failure deltas are **72,776 / 70,578 / 43,073** for ON 5 GHz runs 1–3, and **0 / 2,888 / 1,474** for ON 2.4 GHz runs 1–3. OCM no-payload failure deltas are **51 / 67 / 69** on 5 GHz and **0 / 4 / 2** on 2.4 GHz. DDR (`def`) payload and no-payload allocation-failure deltas are zero in all six ON pairs. The DDR pool reports 14,884 total entries and remains with roughly 13.3k free in the 5 GHz captures. OFF failure deltas are zero in the six pairs.

This confirms OCM allocation failures under ON load and no observed DDR allocation-failure increment. It does **not** make OCM allocation failure equivalent to packet loss: the snapshots show no corresponding increase in the captured NSS queue/drop counters, and the DDR pool did not exhaust. OCM fallback/spillover behavior is a supported interpretation, not direct proof of which individual allocation was satisfied from DDR.

### Memory, fragmentation, drops and recovery

MemAvailable across all pair endpoints is 30,856–58,560 kB. For ON 5 GHz, before/after pairs are 53,816→53,956; 54,544→53,316; and 52,832→55,528 kB. Slab grows by 276, 200 and 88 kB respectively; SUnreclaim and SReclaimable are retained in the JSON source records. No paired sample indicates low memory headroom comparable to the documented 16 MiB stop threshold. Buddyinfo snapshots retain order counts, but cannot establish a trend in contiguous-block availability during the brief load intervals; the ON 5 GHz after captures show nine order-10 blocks free.

Captured `fw_recovery_events`, `completion_errors`, and `alloc_failures` deltas are zero across all pairs. NSS `n2h_queue_drops`, `ipv4_by_rule_drops`, and raw WIFILI drop/error counters show no positive deltas in the available summaries. The legacy WIFILI truncation means attached-radio debugfs drop/descriptor/TCL counters remain unavailable; the NSS status per-radio table is not a substitute for them.

### Throughput and instability

Sply reports 5 GHz peaks above 900 Mbps falling toward about 400 Mbps and 2.4 GHz peaks around 240 Mbps with dips. These are tester-reported peaks/observations, not sustained rates calculable from the snapshot pair intervals. E snapshots lack an exact traffic start/stop timestamp and no valid throughput samples are included; packet counters divided by whole snapshot uptime would be misleading. The ratio anomaly occurs only in the three 5 GHz ON runs, while 2.4 GHz ON runs also show dips and OCM allocation failures without a comparable LAN1 counter spike. Therefore the GMAC/LAN1 anomaly does not by itself explain all observed instability.

## Evidence classification and limitations

**Confirmed from captures:** CPU/softirq deltas, per-radio packet deltas where NSS summary rows exist, DSA WAN/LAN1 packet deltas, eth0 NSS port counters, OCM/DDR failure deltas, memory/slab readings, and zero recorded recovery/completion/allocation error deltas.

**Supported hypothesis:** OCM capacity pressure leads to fallback/spillover while the DDR pool remains available. This is consistent with the counters, but allocation-level tracing is absent.

**Unresolved:** cause of 5 GHz GMAC RX/LAN1 TX discrepancy and its relationship to rate dips; switch/GMAC PAUSE behavior; dropped packets outside captured counters; per-radio error/drop counters on attached QCN6122; sustained throughput/rates; and ring/descriptor pressure during each run.

Sply's hardware report and corrected ratios are recorded in [Issue #10 comments 7718303879 and 7719828203](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7718303879) and [the later Dec 15 result](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7719828203). Later public Issue #10 material includes the corrected CPU comparison and counter-ratio arithmetic; conclusions above are limited to what these downloaded captures support.
