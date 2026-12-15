# AX23 R1 telemetry capture schema (version 2)

This document describes the read-only evidence added to `ax23-validate.sh E`
and `ax23-memtrace.sh detail`. It does not change firmware settings or infer
which datapath owns a flow. Raw counters are cumulative unless the source
explicitly says otherwise; compare timestamped before/after captures and account
for resets/restarts before interpreting deltas.

## Capture envelope

`ax23-validate.sh E LABEL` emits `capture_schema_version=2`, a UTC
`capture_started_utc` and `capture_finished_utc`, the operator label, board/model,
firmware revision, boot ID, uptime, root filesystem and module parameters.
`ax23-memtrace.sh detail LABEL` emits the same schema version and UTC capture
timestamps plus uptime. The memory sampler CSV schema is intentionally unchanged.
During BusyBox-shell validation, the sampler's buddy-order conversion was also
made independent of awk's optional math extension: page-order scaling now uses
bounded doubling, preserving free-page buckets on BusyBox builds without
exponentiation support.

Each unavailable input is represented by an explicit `UNAVAILABLE:` record.
An unavailable counter is not zero and is not evidence that the feature is
inactive. Full command output is retained for NSS and ath11k telemetry; output is
not cut to a fixed number of lines before the radio/PDEV blocks.

## Datapath records

The E snapshot reads complete available files under
`/sys/kernel/debug/qca-nss-drv/stats/`: `drv`, `n2h`, `ipv4`, `ipv6`, and
`wifili`. In particular, `wifili` retains its SoC, ATTACH and PDEV identities
and every counter actually exported by the running firmware/driver. This
preserves internal IPQ5018 and attached QCN6122 radio blocks. It includes packet,
byte, error, drop, exception, queue, descriptor, TCL, WBM, REO and completion
statistics when those counters are present in that raw file. Names are not
fabricated or synthesized by the collector.

The capture also reads the actual `n2hcfg` sysctl values when available:
`n2h_empty_pool_buf_core0`, `n2h_low_water_core0`,
`n2h_high_water_core0`, `n2h_wifi_pool_buf`, and `extra_pbuf_core0`. A readback is
only a reported value; it does not prove that firmware accepted or applied the
configuration.

For every ath11k debugfs device directory, the E snapshot and memory detail
capture include complete `soc_dp_stats` and `tx_resource_stats` files. These
are raw per-device records and may be absent on builds that do not provide the
corresponding debugfs support.

## Ethernet counters

E runs read-only `ethtool -S` for `eth0`, `wan`, and `lan1`. This retains all
statistics actually exported by each interface. On tested RTL8365MB layouts,
the eth0 switch CPU-port counters may appear with names such as
`s00_p06_dot3OutPauseFrames`; common GMAC counters include
`mmc_rx_pause_frames`, `dot3OutPauseFrames`, `ifOutMulticastPkts`, and
`ifOutOctets`. These names are examples, not required fields: drivers and switch
variants expose different sets. Missing devices, unsupported statistics, or an
unavailable `ethtool` are marked unavailable rather than replaced with zero.

## Memory detail

`ax23-memtrace.sh detail` retains the full NSS `drv` and `n2h` files, all five
available `n2hcfg` readbacks, and full ath11k `soc_dp_stats` and
`tx_resource_stats` for every debugfs device. Existing bounded outputs remain
for unrelated summaries such as the top 15 slab caches and selected zone/PCP
fields. Full pagetypeinfo and the selected zoneinfo/PCP fields are also retained
without line caps. The slab table remains an intentional top-15 summary. The
sampler's CSV columns and time-series semantics are unchanged.

## Validation fixtures

The host fixture contains synthetic IPQ5018 internal and QCN6122 attached-radio
sections, per-PDEV identities, representative resource/exception counters,
N2H OCM/DDR pbuf counters, ath11k SoC datapath counters, and ethtool interface
statistics. Values are test data, not hardware measurements. A negative control
reapplies the former case-insensitive grep followed by `head -40` and verifies
that it loses the QCN6122 block; the positive collector must retain that block.
WIFILI counter labels in the fixture use names present in the public Qualcomm
[`nss_wifili_strings.c`](https://nest-open-source.googlesource.com/manifest_repos/sdk/+/refs/heads/main/qca-nss-drv/nss_wifili_strings.c)
and matching interface definitions. That public mirror is a counter-name
cross-check, not proof it is byte-for-byte identical to the project's pinned
firmware source; collection itself is intentionally unfiltered so the running
AX23 emits the authoritative names.

## Reporter integration contract

The separate reporter task should parse namespaced raw sections while retaining
the SoC/PDEV identity; it must not expect only flat `wifili.rx_pkts` and
`wifili.tx_pkts` lines. Report per-radio counters and deltas where reliably
identifiable, and show unavailable/reset states distinctly. Keep N2H OCM and DDR
pbuf pool totals/free/failure counters separate. Include exported Ethernet MIBs
such as pause frames and octets when present. Aggregate NSS activity, ECM
counts, or a single Ethernet interface ratio alone cannot prove flow ownership,
packet loss, PAUSE causality, or successful Wi-Fi acceleration.
