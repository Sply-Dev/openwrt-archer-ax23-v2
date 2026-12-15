# R1 diagnostic runbook

## Ranked explanations and decision criteria

Ranked by value of the next measurement. No mechanism is confirmed.

|Rank|Candidate and support|Counterevidence and decisive observation|
|---|---|---|
|1|Mixed accounting or control traffic. LAN1 exceeds total conduit TX twice. Status loses source identity and samples switch stats asynchronously.|A stable large ratio across three runs is difficult to attribute solely to read skew. Compare drained direct MIBs to sysfs, peer hardware and a wire tap. Growth in sysfs alone points to accounting. A peer matching frame and byte growth confirms physical emission.|
|2|Backpressure. A burst from the faster trunk toward 1G WAN may elicit switch PAUSE toward GMAC. It can throttle upload and delay TCP ACKs during download.|LAN1 TX omits explicit PAUSE. Require CPU OutPause tracking MMC RX pause, then subtract that count from excess only if included in RX totals. Check LAN1 multicast independently for control-frame overlap. PAUSE counts alone give no duration. A tap decoding quanta and timing is needed for causal attribution.|
|3|Multicast, broadcast or unknown-unicast flooding. Shared bridge VID allows replication.|WAN has a separate VID. Single-copy replication falls short in two windows. Match LAN1 class, octets and peer destinations. Unknown unicast should follow missing or moving FDB entries and abate after learning. Ordinary discovery at idle provides a control.|
|4|Wrong NSS rule, DSA VID or switch membership. A mistag can divert traffic to the bridge.|Observed nodes are plausible and WAN/radio deltas close. Require a matching flow rule with wrong endpoint/tag, or tagged wire evidence and wrong egress. Check patch 784 CPU membership, 786 bridge transitions and D-family LUT/PVID before blaming family C EFID.|
|5|Duplicate delivery or a loop. Could generate extra copies without host involvement.|LAN1 RX is flat. Compare direction, tuple, payload sequence, IP ID and time across WAN and LAN1 taps. Repeated TCP sequences alone may be retransmissions. Separate switch replication from repeat ingress.|
|6|Host exceptions, radio pressure or workload variance.|Host RX adds only 415–1,045 packets. Radio errors were truncated. Compare exception, WBM, TCL, RXDMA, queue drops and receiver retransmission intervals. Dips on 2.4 without a large LAN1 burst need a separate explanation.|

## Minimal attended measurement

Use the same approved RAM configuration, gates, cabling, peer and power conditions. Record switch detection, link rates, flow control, station band, channel, direction and time. Use UART for control to keep management traffic off LAN1. Keep a quiet peer connected there. Use a dedicated wired WAN-side iperf3 server on an isolated test network, with no ISP bottleneck. Retain the existing stop rules for failed gates, low memory, recovery, allocation failures and connectivity loss. Preserve originals privately.

On the workstation export the collector and reporter from their respective branches. Use an existing authorized transfer method to place only the collector beside the available helpers in RAM as /tmp/ax23-v2.sh.

```sh
git show 83baf0d:tools/validation/ax23-validate.sh > ax23-v2.sh
git show 333932d:tools/validation/ax23_report.py > ax23_report.py
```

On the router capture over UART to a host log. Split each E block into before.txt and after.txt. Substitute a unique run ID. If an optional command is absent record UNAVAILABLE. Keep each workload outside the snapshots.

```sh
id=on-5g-up-1
snapshot() {
  cat /proc/uptime
  for dev in eth0 wan lan1; do ethtool -a "$dev" || echo UNAVAILABLE; done
  bridge vlan show || echo UNAVAILABLE
  bridge fdb show || echo UNAVAILABLE
  cat /sys/kernel/debug/qca-dsa-nss/status || echo UNAVAILABLE
  AX23_TOOLS=/tmp sh /tmp/ax23-v2.sh E "$id-$1"
}
snapshot before
```

On the WAN server run `iperf3 -s`. On the Wi-Fi client use the actual WAN server address in SERVER. Start with one 30 s idle window, then each direction separately. Use the same stream count for controls. Repeat each three times on 5 GHz ON, 2.4 ON and 5 GHz OFF. Run only one client command per pair.

```sh
iperf3 -c "$SERVER" -P 1 -t 30 -i 1 -J --get-server-output > up.json
iperf3 -c "$SERVER" -P 1 -t 30 -i 1 -R -J --get-server-output > down.json
```

After traffic stops run `sleep 6` then `snapshot after` to let MIB caches settle. Repeat a read if still advancing. On the workstation run `python3 ax23_report.py r1telemetry before.txt after.txt` and `python3 ax23_report.py offload before.txt after.txt`. Exit 2 is expected for INCONCLUSIVE. Inspect raw [ethtool -S DEVICE] blocks directly because the reporter does not reliably namespace that header. Never turn a missing interface, class or radio into zero.

For a reproducible spike, repeat with the following separate UART sampling pass launched just before traffic. Keep the uninstrumented control to detect polling effects. Save uptime at both boundaries. Reject any interval spanning a reset, unknown wrap or excessive sampling delay. Compare one-second receiver intervals against a common start marker and report clock uncertainty.

```sh
for i in $(seq 1 36); do
  cat /proc/uptime
  for dev in eth0 wan lan1; do
    echo "$dev"
    ethtool -S "$dev" | grep -Ei 'pause|octet|framecount|[umb]cast|multicast|broadcast|discard|drop|overflow|crc|error|queue.*fail'
  done
  cat /proc/uptime
  sleep 1
done
```

On an authorized Linux LAN1 peer record `ip -s link show dev "$IFACE"` and `ethtool -S "$IFACE"` at both ends. For header classification use `timeout 45 tcpdump -p -ni "$IFACE" -s 96 -w lan1.pcap`. Nonpromiscuous capture may miss flooded frames, and NICs may consume PAUSE. Use an independent passive tap if counters disagree. Router tcpdump misses fast-path frames. Obtain per-flow ECM rule, directional byte deltas and VID observations if exported.

## Reconcile each interval

- Compute after minus before on identical sources. Compare eth0 mmc_rx_framecount_gb to s00_p06_ifOutUcastPkts + ifOutMulticastPkts + ifOutBroadcastPkts (each with the same prefix), then test the residual against s00_p06_dot3OutPauseFrames and mmc_rx_pause_frames. Check reverse CPU IN versus GMAC TX and both pause directions. Compare errors separately.
- Compare LAN1 TX against its three classes and peer RX. Compute delta ifOutOctets divided by class packets only after checking control inclusion. Check WAN in/out octets, CPU port and GMAC octets over short intervals. Normalize a single added VLAN tag by four bytes per tagged frame where confirmed. Check FCS conventions using isolated unicast. Account separately for local traffic, padding, discards and replicated egress.
- Use receiver bytes × 8 / actual receiver seconds for bit rate. Look for an increase in PAUSE occupancy, queue errors or unwanted egress preceding the dip across repeats. Compare equal offered loads and idle controls. If present, repeat with a lower client pacing rate using `iperf3 -c "$SERVER" -b 300M -t 30 -i 1 -J`. Reduced pressure and disappearance of both effects would strengthen a common bottleneck explanation. Persistent dips without the spike weaken it. No change to switch settings is required.
