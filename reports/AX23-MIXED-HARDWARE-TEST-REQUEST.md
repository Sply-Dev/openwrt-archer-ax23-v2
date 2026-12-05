# AX23 V2 mixed-use hardware test request

## Scope and provenance

The upstream base is Sply `main` `fbb780022edd2ebef592853b3d7bd8451d0c45d7`; public v0.7-4 is `7abc47b1aff3331ccacbe8de941f458c5959f95c`. The target OpenWrt base is `98b1185d039344553aaf8270d0661cfad4f0a54d`, Linux 6.18.55, mac80211 backports 7.2. The only functional public-main change relative to v0.7-4 outside our patches is removal of a redundant LAN LED `family` property. No NSS code is in either mixed branch.

**Mixed-Control** adds TX publication ordering (commit `5c6e150`) and per-radio resource diagnostics (`fe1aded`). Publication accounting now precedes descriptor publication; diagnostics distinguish IDR capacity, other IDR allocation errors, DMA and completion anomalies. It keeps the 4096-entry completion ring and host software flow offload/packet-steering defaults. **Mixed-TXQ** additionally limits TXQ admissions at 384 pending frames and resumes at 288. This scheduling policy is experimental and may affect aggregation, latency and throughput. AQL capability remains disabled.

The publication/diagnostic/TXQ series was already submitted in [PR #5](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/pull/5). The new Control and TXQ branches are intended to split that review: Control first, TXQ only after or alongside a controlled comparison. Do not merge the same patches twice.

## Evidence and limits

- **HOST TESTED:** 38/38 tests per variant; TXQ negative controls and delayed-completion stress were previously exercised. These do not emulate Q6 firmware, RF or DMA timing.
- **TARGET COMPILED:** both variants produced initramfs, factory and sysupgrade outputs on OpenWrt AArch64 GCC 14.4.0. Two consecutive locked builds in each prepared tree produced byte-identical six-file output sets after correcting Git `safe.directory` for feed versioning. This is **same-tree determinism**, not independent clean-environment reproduction.
- **OFFLINE FIT AUDIT:** the read-only RAM-test FIT uses the same kernel and embedded initramfs as the corresponding installable initramfs FIT. Its DTB adds `read-only` to the four formerly writable partitions and a marker; all 16 MTD partitions are read-only. Linux MTD/UBI write paths reject writes. Stock U-Boot and pre-Linux firmware are outside that enforcement.
- **HARDWARE VALIDATION PENDING:** boot, radio calibration/region/TX power, switch variant, throughput, loaded latency, TX errors, recovery and NAND installation. No performance or stability improvement is claimed.

Board data is **not included**. Provide two authorized model-level `board-2.bin` files through the existing `ipq-wifi-tplink-archer-ax23-v2` local package workflow. Verify their hashes privately. Per-unit ART calibration is read from the test router at runtime; ath11k's CALDATA request is conditional on the firmware not selecting EEPROM calibration. Our historical local board files were recorded as extracted from signed TP-Link EU firmware, but the original signed archive was unavailable for an independent RSA replay. Do not substitute another unit's ART.

The wired NSS v0.8-rc0 5 GHz throughput regression remains a **separate, unresolved problem**. The reported 150-to-410 Mbps change altered NSS state, software flow offload and steering together. These non-NSS branches preserve host forwarding; they neither test nor fix NSS/Wi-Fi coexistence. Any later steering experiment must hold NSS state and software flow offload fixed.

## Smallest useful attended test

Use the same AX23 EU V2.0 unit, client, RF channel/width, regulatory domain, position and network topology. Start with public v0.7-4 as reference, then Mixed-Control, then Mixed-TXQ. For a first RAM boot use the generated **read-only** FIT and `tools/ramtest/validate_ramtest_fit.py`; follow the operator gates below. RAM-only throughput is a smoke test because initramfs and read-only UBI change memory/storage behavior. Full performance A/B needs comparable installed images and a separate installation/recovery decision.

1. Reproduce the forwarded multi-stream 5 GHz download that yielded intermittent `-28`. Include 5 GHz upload, 2.4 GHz up/down, wired LAN↔WAN routing, local Wi-Fi↔LAN, and simultaneous wired/dual-radio clients. Use controlled local routed benchmarks as well as ISP tests.
2. Record goodput, idle and loaded RTT p50/p95/p99, jitter, loss, TCP retransmits, CPU/softirq per core, IRQ distribution, available memory and temperature. Repeat runs in alternating order and record effective flow-offload/steering/IRQ settings before each run.
3. Capture `tx_resource_stats`, `soc_dp_stats`, pending occupancy, `-28`, invalid/unmatched completions and TXQ stop/resume counts. Exercise sustained overload, burst/drain, multiple access categories and clients, radio reload/VIF teardown and Q6 recovery. Confirm progress resumes after each burst.
4. Reject a candidate that loses a radio, VLAN/guest isolation, configuration, memory headroom or recovery, or shows repeatable meaningful throughput/latency regressions. Treat approximately 5% throughput change as a starting investigation threshold, not a measured guarantee. Require 48–72 hours of mixed-load stability before a daily-use recommendation.

## RAM-boot safety gates

Use a verified **1.8 V** UART, receive-only first. Confirm exact EU V2.0/PCB and switch variant. At U-Boot record `version`, `printenv`, `bdinfo`, and verify the kernel `0x41000000–0x42556008` and TFTP FIT `0x44000000–0x44b9e19c` ranges do not overlap DRAM reservations or relocation. Never run `saveenv`, NAND/UBI writes, sysupgrade or recovery upload. Stop on any FIT hash/authentication error. At `rdinit=/bin/sh`, verify the RAM-test marker, all **16** MTD partitions without `MTD_WRITEABLE` and every attached UBI device with `ro_mode=1` **before** `exec /init`. Cold-return to stock and compare the saved U-Boot environment. A private read-only ART backup is not a prerequisite to this first protected RAM boot, but is required before any later NAND installation decision. See `tools/ramtest/ax23-ramboot-check.sh` and the full local operator guide supplied with the test artifacts.
