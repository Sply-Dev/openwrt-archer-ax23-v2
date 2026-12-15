# AX23 256 MiB pbuf correctness · 15 December 2026

## Decision

Leave Wi-Fi reservation policy unchanged on AX23 IPQ5018. The previous request never reached firmware. Sending 32 would introduce a new reservation with no measured benefit. Zero in the cache remains a conservative compatibility condition. The effective firmware default is unknown.

[Issue 10, Sply's correction](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7719828203) was the last comment returned at review. See also [the R1 measurements](AX23-DEC15-R1-EVIDENCE-ANALYSIS.md). The three 5 GHz ON OCM payload failure deltas were 72,776, 70,578 and 43,073 with flat DDR failure counts. These cannot establish a Wi-Fi reservation, individual fallback events or packet loss.

## Source trace

The nss-packages feed at dfbcb50228166ce3d4a4b30ca9716ee48c5f97ab pins qca-nss-drv/Makefile lines 6–17 to 705629dab29e45e1fbfe57c4fcba73f3d58dee24. The local tar.zst SHA-256 matched da91403856431c46c197d2c1137bd6b55ba8a39b39ada2435893b24d4a601c67. Line references below use the archive's nss_n2h.c before feed fixes. Feed patch 0119 adds a core-ready check before allocating pages. This trace covers the host side of the firmware protocol. Firmware internals are unavailable.

| Operation | Driver evidence and interpretation |
|---|---|
| Wi-Fi cache | Lines 31, 46, 792–839 and 990–994. A read replaces the proc variable with the static Wi-Fi cache. The minimum is 32. Zero branches to failure at 830–834 and returns EINVAL at 882 before message construction. |
| Wi-Fi response | Lines 845–882 build NSS_TX_METADATA_TYPE_N2H_WIFI_POOL_BUF_CFG, send and wait. Lines 82–153 dispatch responses through the message callback. At 260–277 only ACK stores the converted payload count. Non-ACK wakes the waiter with failure. The semaphore serializes access. No pending flag, generation or last error is exposed by this read. |
| Extra pool | Lines 1208–1277 and 1352–1378. ADD_BUF_POOL sends page batches. The callback at 188–210 credits acknowledged bytes. Failures can leave partial allocations. A repeated allocation is refused. Require the exact final byte count even after a successful userspace write because NSS status values are not all negative Linux errno values. |
| Watermarks | Lines 217–252, 303–349 and 582–671. SET_WATER_MARK waits for the response. A subsequent read requests default payload information from firmware and can fail with EBUSY. Require successful writes and fresh high-water equality. |

## Staging and failure semantics

The reference mac80211 files/qca-nss-pbuf.init at 13b4ecf (SHA-256 pinned in tools/stage-wifi-nss-ref-b.sh) suppresses write diagnostics at 44–57 and selects the IPQ5018 tuple at 227–231. The new follow-up patch runs after ECM ownership patch 0001. Only AX23 in the 256 MiB branch takes the dedicated path. It bypasses generic apply_sysctl, leaving ECM under nss-dwmac-up. It checks SoC and cache, allocates only from zero, permits exact existing allocation, preserves both high-water writes and checks the resulting value. Procfs writes use a checked cat process so a failed sink propagates. No Wi-Fi write is attempted.

The launcher requires both init exit zero and the exact completion line from that invocation. A skipped or old service, pending invocation, failed write or failed read cannot produce a usable result. The launcher passes its in-memory success flag to pbuf-check, which independently checks board, profile and all three readbacks before the existing M1 and probe gates. A standalone check without that flag fails. The flag is trusted caller context, never a firmware receipt. No persistent success marker is reused.

A rejected zero is distinguishable by driver control flow. A supported Wi-Fi request would need a correlated response to establish ACK. Submission failure, NACK and timeout can converge on EINVAL. Preserve diagnostics and fail closed on required operation errors. A late reply or another writer cannot be identified from cached equality. No additional driver telemetry is necessary for the chosen no-request policy. A future explicit reservation experiment would require request identity, pending state, callback response and timeout tracking before claiming a fresh Wi-Fi ACK.

## Other writes and memory

Reference lines 75–82, 105–107, 138 and 318 suppress queue limits, VM page-list, clock and RPS errors. Lines 250, 273 and 301 also touch stats and CPU policy. They remain outside the pool verdict. In particular nss_n2h.c 1492–1508 restores the old queue value on timeout or negative response and can return success after rollback. Check each supported core separately before claiming queue changes. The alternate nss.init service suppresses init output at 125. The experimental DWMAC gate uses its own invocation. No unrelated tuning values changed.

800000 bytes round to 196 × 4096 = 802816 bytes (784 KiB). High water stays 16336. No additional Wi-Fi payloads are requested. Neither a memory saving nor an effective zero reservation can be inferred. No kernel changes or ARM64 rebuild were required.

## Hardware still needed

On a separately authorized future RAM boot, capture the actual service status and stderr, before/after extra and watermark values, owner state, M1/M2, both radios and schema 2 N2H, WIFILI and ath11k statistics. Confirm no Wi-Fi configuration message from this path. Stop before probe on any mismatch. Compare timed traffic with OCM/DDR counters and drops before considering reservation or ring changes. Accepted images retain their original scripts.

## Host verification

Ubuntu WSL native temporary tree, single continuous final invocation. Set PBUF_INIT_REF to the pinned pristine init and AX23_FW4_SOURCE to the locally verified d9ac8a19fb6247661b5b8bc73e8c73fb91c6b826 fixture.

- research/wifi-nss-ref-b/tests/ax23-pbuf.test.sh applied both patches with zero fuzz and passed 10/10 under dash and 10/10 under BusyBox ash. Controls include rejected and partial allocation, invalid cache, stale size, missing marker, failure after marker, and mocked write errors for NACK and timeout. These model the userspace boundary only.
- research/wifi-nss-ref-b/tests/pbuf-ecm-owner.test.py passed 3/3 with the unpatched negative control detected.
- tests/nss-wifi-experiment.test.sh passed 100/100. package/nss/nss-tools/tests/wifi-experiment.test.py passed 19/19 including missing and invalid current-init status.
- python3 -m unittest discover -s tests/host passed 182/182 with zero failures, errors or skips.
