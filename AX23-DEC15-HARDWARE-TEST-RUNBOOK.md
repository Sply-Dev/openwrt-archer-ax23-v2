# AX23 NSS stability hardware runbook

**Purpose:** obtain one reproducible ON-3b throughput baseline, resolve the GMAC/LAN1 accounting anomaly, validate pbuf correctness, and determine whether any measured ring/resource pressure warrants a later isolated candidate. This runbook is diagnostic. Do not change switch flow control, firmware settings, pbuf sizes, ring sizes, steering or accepted images during steps 1–4.

## Before the session

- Use only the attended UART/TFTP RAM boot and already-approved recovery path. Never write NAND/flash. Keep the known-good OFF image untouched.
- Use the accepted ON-3b image for baseline and diagnostic comparisons. Record its SHA, boot ID, board and switch IDs/revisions, NSS/firmware version, profile, two radio identities, gate output, M1/M2, client model/driver, channel/width, antenna position, temperature and link rates.
- Test on a quiet dedicated wired server and one fixed Wi-Fi client. Keep management on UART. Remove other traffic. Save original logs and client/server iperf JSON on the workstation. If a counter/tool is absent, mark it `UNAVAILABLE`.
- Install the already validated collector 83baf0d and reporter 333932d in RAM using the project's existing handoff. Do not recreate or edit either tool. Use schema-v2 E captures and keep the raw output. Confirm the reporter labels the aggregate offload verdict `INCONCLUSIVE`; it cannot establish flow ownership by itself.
- Verify the practical wired ceiling `C` in each direction on the same server/cabling. Do not use an Internet speed test.

## Run order

### 1. Accepted baseline, unchanged ON-3b

Confirm the normal validation gates pass. Do not proceed to traffic if M1 is below 37 MiB, the expected PHYs/owner state are absent, or any activation/pbuf/readback gate fails. M2 below 16 MiB is an immediate stop.

For 5 GHz, run three interleaved repetitions each of TCP P1 upload/download and TCP P4 upload/download, 60 seconds each, one-second receiver JSON. Then UDP upload/download at 70% and 90% of `C`, three repetitions per rate, 60 seconds each. Save idle and loaded RTT. Keep station, channel, width, location and endpoints fixed. Record actual receiver rate, not sender peak. Bracket every workload with uptime and schema-v2 snapshots. Let Ethernet MIBs settle for six seconds after traffic; reread if still advancing.

Use the 2.4 GHz ON and unchanged OFF image as diagnostic controls with the same single-stream TCP directions and three repetitions. Do not rebuild or alter the OFF image. If time is constrained, finish the 5 GHz ON set first and state explicitly which controls were not run.

### 2. GMAC/LAN1 discrepancy, same configuration

Follow the existing [Task 5 datapath runbook](AX23-DEC15-DATAPATH-RUNBOOK.md); do not duplicate its sampling or reconciliation logic. For each of three 5 GHz ON upload and download repetitions, capture before/after and, for a repeatable dip, a separate one-second sampled pass:

- `ethtool -S` for `eth0`, `wan`, `lan1`; link pause settings with `ethtool -a`.
- CPU-port `s00_p06_*`, GMAC MMC, `mmc_rx_pause_frames`, `dot3OutPauseFrames`, unicast/multicast/broadcast packets and octets, discards/errors.
- LAN1 peer counters; passive tap/short header capture if peer counters do not reconcile. Keep Ethernet frames, PAUSE and ordinary packets distinct.
- WAN/GMAC directions, WIFILI radio counters, client/server receiver time series and exact traffic start/end.

Repeat only the minimum control needed to tell whether a signal is 5 GHz specific: one 2.4 GHz ON and one OFF pair in the same direction/workload. Do not turn flow control off to test the PAUSE hypothesis. Compare refreshed MIB totals and peer/tap evidence. The ratio alone is not a cause, and LAN1 TX excludes `dot3OutPauseFrames`.

### 3. Pbuf correctness, independent candidate boot

This is not a throughput-tuning test. Use a separate, authorized ON-only RAM-test candidate that contains only the Task 4 pbuf correctness change. Keep the accepted baseline unchanged and do not request Wi-Fi pool value 32. The correction must avoid the rejected zero write; it does not establish the firmware's effective default pool size.

Repeat activation gates before traffic. Save current invocation exit/output, kernel diagnostics, exact readbacks, owner state, M1/M2 and OCM/DDR counters. Confirm `extra_pbuf_core0=802816`, high-water `16336`, cached Wi-Fi value `0` and successful current init invocation as required by the correction. Treat that cache as policy/readback evidence, not a firmware ACK. Run the same three 5 GHz single-stream upload/download repetitions and the same 30-minute representative load/10-minute idle recovery as the baseline. Compare allocation/error/drop/recovery deltas and memory. Stop for any existing stop condition. Do not claim a throughput gain or known effective pool size.

### 4. Resource-pressure diagnosis, unchanged 512/512

Use the same approved baseline and workload; no parameter changes. Once a dip is reproducible, capture the complete attached QCN6122 WIFILI block and INTERNAL/ATTACH/PDEV identities at one-second cadence for one diagnostic pass. Keep a second uninstrumented run to check sampling overhead. Include:

- `tcl_ring_full`, `tcl_ring_sent`, `tcl_no_hw_desc`, `tx_desc_no_pb`, descriptor allocation failures/in-use/queue-limit drops and `tx_desc_free_reaped`;
- RXDMA, WBM, REO and delivery/drop counters; complete per-radio `soc_dp_stats` and `tx_resource_stats`;
- NSS `drv`, `n2h`, IPv4/IPv6, OCM and DDR current/free/failure counters; `nbuf_alloc_errors` and host allocation failures;
- per-core CPU, softirq/IRQ, MemAvailable, slab/SUnreclaim and buddy orders;
- the Task 5 Ethernet/pause counters and receiver time series.

Sample gauges each second and retain event counters as cumulative deltas. Establish which TCL SRNG ID/direction/count is actually allocated and passed to firmware; HAL config is one TCL/WBM pair per radio although the NSS message advertises three slots. Do not infer firmware consumption of unused slots. A historical endpoint counter delta can detect occurrence only; it cannot prove the event preceded a throughput dip.

### 4a. Directional OCM attribution (Wi-Fi NSS ON, no parameter changes)

`n2h_pbuf_ocm_alloc_fail_payload` went 0 -> 67193 -> 129704 across two captures while DDR stayed healthy. Nothing was sampled mid-transfer, so the direction that causes it is unknown. Run this on each image under test, before any pbuf change.

Start the sampler on the router from the UART shell. It only reads, and keeps compressed output in RAM:

```sh
echo idle > /tmp/phase
while :; do
  {
    echo "### uptime=$(cut -d' ' -f1 /proc/uptime) phase=$(cat /tmp/phase)"
    for f in /sys/kernel/debug/qca-nss-drv/stats/n2h /sys/kernel/debug/qca-nss-drv/stats/wifili \
             /sys/kernel/debug/qca-nss-drv/stats/cpu_load_ubi \
             /sys/kernel/debug/ath11k/*/tx_resource_stats /sys/kernel/debug/ath11k/*/soc_dp_stats; do
      echo "== $f"; cat "$f"
    done
    grep -E '^(MemAvailable|MemFree|Slab|SUnreclaim):' /proc/meminfo
    grep '^cpu' /proc/stat
    for i in eth0 wan lan1; do echo "== ethtool $i"; ethtool -S "$i"; done
  } 2>&1 | gzip >> /tmp/ocm-phases.gz
  sleep 5
done &
```

On the workstation, log a timestamped ping to the wired server for the whole run, and note the router uptime at one known UTC time. Then run the phases in this order, writing the phase name on the router (`echo down > /tmp/phase`) just before each:

| Phase | Duration | Traffic (from the Wi-Fi client) |
|---|---|---|
| `idle` | 60 s | none |
| `down` | 120 s | `iperf3 -c "$SERVER" -R -t 120 -i 1 -J --get-server-output` |
| `down-recovery` | 120 s | none |
| `up` | 120 s | `iperf3 -c "$SERVER" -t 120 -i 1 -J --get-server-output` |
| `up-recovery` | 120 s | none |
| `bidir` | 120 s | `iperf3 -c "$SERVER" --bidir -t 120 -i 1 -J --get-server-output` |

Take an `ax23-validate.sh E` snapshot before `idle` and after `bidir`. Repeat the whole sequence three times, one of them with `up` before `down`, so direction is not confused with accumulated state. Stop the sampler with `kill $!`, copy `/tmp/ocm-phases.gz` off, and keep the existing memory stop gates.

For each phase report the last-minus-first delta of: `n2h_pbuf_ocm_alloc_fail_payload`; DDR allocation failures; per-radio TX descriptor allocation failures and TX enqueue drops; TCL and completion-ring counters; switch and GMAC PAUSE counters. Report as gauges (min/median/max): DDR available buffers, TX descriptors in use, host CPU, NSS CPU, MemAvailable. Add receiver-side throughput, ping median and p95, and TCP retransmits. A decreasing counter means a reset: mark that phase invalid. A counter that rises in one direction's phase is correlation, not proof of cause, and `bidir` alone attributes nothing.

### 5. Conditional QCN6122 TCL 1024 A/B

**Do not start unless all conditions hold:** active QCN6122 TCL-full events recur at or immediately before measured 5 GHz download dips; descriptor/completion, RX, wired, RF, endpoint and memory signals do not better explain them; actual ring mapping and firmware support for 1024 are confirmed; and the slot-count/message discrepancy is resolved. A rise in OCM misses alone is not this evidence.

First prepare a local isolated candidate that changes only QCN6122 TCL depth from 512 to 1024. Verify exact DMA allocation (additional 16 KiB coherent for QCN6122), target ARM64 compile, symbols/dependencies, ABI and vermagic, allocation alignment/unwind and firmware message contents. Preserve IPQ5018 at 512, TX descriptor/completion counts, pbuf policy, ownership and every other setting. Boot only as a separate attended RAM test. Compare A-B-A with three paired repetitions and the full 5 GHz single/multistream and direction set, plus 30-minute load and 10-minute recovery. Keep 2048 out of this round.

## Per-run capture checklist

Use a unique run ID (for example `on3b-5g-down-p1-r1`). For every run:

1. Record run ID, UTC and uptime, boot ID, interface/radio IDs, RF/peer details, link rates and temperature.
2. Save idle RTT and before snapshot; confirm no counter reset. Start one client test only. Save client and server output with one-second intervals.
3. During load save one-second receiver goodput and latency. Only the dedicated resource-diagnosis pass polls full hardware counters each second.
4. Stop the test, wait six seconds, save after snapshot, reread MIBs if advancing, and save kernel log tail.
5. On the workstation run reporter 333932d on the before/after pair. Keep missing data unavailable and decreases/reset intervals invalid. Reconcile results with raw per-interface headers; do not assume reporter namespaces all `ethtool -S` records.

Suggested client invocations (use the same endpoint, duration and stream count throughout):

```sh
iperf3 -c "$SERVER" -P 1 -t 60 -i 1 -J --get-server-output > tcp-up-p1.json
iperf3 -c "$SERVER" -P 1 -t 60 -i 1 -R -J --get-server-output > tcp-down-p1.json
iperf3 -c "$SERVER" -P 4 -t 60 -i 1 -J --get-server-output > tcp-up-p4.json
iperf3 -c "$SERVER" -P 4 -t 60 -i 1 -R -J --get-server-output > tcp-down-p4.json
iperf3 -c "$SERVER" -u -b "${RATE}" -t 60 -i 1 -J --get-server-output > udp.json
```

Use a wired ping target for RTT and save its one-second samples. Compute throughput from receiver bytes/duration. Do not combine upload/download counters or infer rate from cumulative packet deltas over boot uptime.

## Report and decisions

For each condition publish locally to the test record: all repetitions, median and p10 one-second goodput, mean, seconds below 80% of `C`, longest dip, UDP jitter/loss, TCP retransmits, idle/loaded RTT median and p95, CPU/softirq, minimum memory, slab/buddy, OCM/DDR, per-radio/ring/descriptors, Ethernet class/octet/pause deltas, and recovery. Mark unsupported metrics unavailable.

Apply the exact GO thresholds, memory/stop gates and candidate criteria in [the optimization plan](AX23-DEC15-OPTIMIZATION-PLAN.md). A performance candidate needs consistent improvement across all three paired runs, no >5% median regression, bounded loaded-latency regression, resource safety and successful extended recovery. Ring 1024 is NO-GO without direct mapped active-ring pressure and firmware compatibility proof. No candidate proceeds to Task 8 on peaks or aggregate counters alone.

## Return package for Sply and Veraxis

Return every before/after schema-v2 snapshot for each measured workload, client and server JSON, per-second receiver/latency series, UART boot/run log, complete `ethtool -S` output, switch/radio identity, image SHA, test matrix and a short table of PASS/FAIL/UNAVAILABLE metrics. If interrupted, retain completed pairs and identify the unrun cells; never imply an incomplete matrix is complete. Preserve private originals; redact MAC/IP/SSID from any shareable copy. Do not publish a firmware or image from this diagnostic plan.
