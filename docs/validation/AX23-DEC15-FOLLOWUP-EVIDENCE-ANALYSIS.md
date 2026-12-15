# AX23 v2 NSS: Dec 15 follow-up evidence analysis (REfgZqHG)

Date 2026-12-15. Offline analysis only: no device was touched.

## Sources

| Source | Identity |
|---|---|
| Sply review | issue #10 comment 7739189626 (after our 7732700727 and Sply's 7719828203); nothing newer at analysis time |
| Capture | https://pastebin.com/REfgZqHG, 4,450 lines, sha256 `505f317b4f644476efa5b2bff3e1117ea7fa3fb690736916fdc497c2513356fe` |
| Image | unchanged ON-3b initramfs, `r0+37094-98b1185d03`, kernel 6.18.55, NSS.FW.12.2-156 (line 1202), WLAN.HK.2.7.0.1-01744 |
| Device | evidence identity `board=tplink,archer-ax23-v2`, `switch=RTL8367S-VB`; `hardware_family` and `fit_sha256` were not supplied by the operator. Sply describes the unit as AX21 v5 hardware (MAINTAINER REPORTED). Family D only. |

Parser: `outputs/dec15-followup/analysis/refg.py` (it reads the paste and prints every non-zero wifili counter per SoC/pdev, plus uptime, ethtool PAUSE and multicast, `ip -s -s link`, station dumps and `cpu_load_ubi`).

## Timeline of the capture

| Point | Line | Uptime | Traffic before it |
|---|---|---|---|
| V | 655–1105 | 209.8 s | none (`ax23-validate.sh D`) |
| S1 | 2134–3064 | 320.6 s | Run 1 |
| M | 3065–3519 | – | Run 2, download phase (5 GHz client receives) |
| S2 | 3520–4450 | 414.4 s | Run 2, upload phase |

Point M has `cpu_load_ubi`, wifili and a station dump, but **no `ethtool -S`**. The switch counters therefore cannot be split between the download and upload phases of Run 2 (see A4).

## A1. QCN6122 TX descriptor pool (ATTACH 0, `wifili[0]`)

| Counter | S1 | M | S2 | S1→M | M→S2 | Class |
|---|---:|---:|---:|---:|---:|---|
| tx_desc_alloc_fail | 182,283 | 736,703 | 736,703 | **+554,420** | 0 | HARDWARE VERIFIED (counter read) |
| tx_enqueue_drop | 486 | 1,687 | 1,687 | **+1,201** | 0 | HARDWARE VERIFIED |
| tx_enqueue | 678,018 | 1,435,051 | 1,531,683 | +757,033 | +96,632 | HARDWARE VERIFIED |
| tx_desc_in_use | 0 | 1,833 | 0 | | | HARDWARE VERIFIED (instantaneous) |
| tcl_ring_full, tcl_no_hw_desc, tx_hw_enqueue_fail | 0 | 0 | 0 | | | HARDWARE VERIFIED |
| tx_desc_no_pb, tx_desc_queuelimit_drop | 0 | 0 | 0 | | | HARDWARE VERIFIED |

The IPQ5018 (INTERNAL, 2.4 GHz) carried 113–191 TX frames in total, so it is idle throughout.

Reading:
- **Allocation failures are attempts, not drops.** In the S1→M window, 554,420 failed allocations went with 1,201 enqueue drops, against 757,033 frames enqueued: 0.16 % dropped. The firmware retries an allocation until it either gets a descriptor or drops the frame, so `tx_desc_alloc_fail` counts retries. Treating the attempt count as a loss count overstates loss by roughly 460×. (The ratio is HARDWARE VERIFIED. The retry semantics are a HYPOTHESIS: the NSS firmware is closed, but the drop counter is far smaller than the failure counter.)
- **The pool runs out during the download phase only.** Both counters stop growing in M→S2, the upload phase.
- **The rings and the hardware are not the limit:** TCL ring full, no HW descriptor and HW enqueue fail all stay 0. That rules out a TCL ring bump (NO-GO, agreed by Sply). HARDWARE VERIFIED.
- **The pool size is 4096 descriptors per radio** (ath11k log, `NSS 256 MiB: active ... tx_desc=4096 tx_comp=4096`). SOURCE VERIFIED via 999-992 / `ATH11K_NSS_256M_TX_DESC_LIMIT`. `tx_desc_in_use` = 1,833 was sampled once, so it does not show the peak. How a 4096-entry pool fails with 1,833 sampled in use is not explained (bursts between samples; a per-radio RADIO_BUF_CFG limit; or firmware sub-pools): HYPOTHESIS. The candidate in AX23-QCN6122-DESCRIPTOR-OPTIMIZATION.md tests only the first explanation.

## A2. DDR and OCM pbufs, NSS CPU

| Counter | V | S1 | S2 | Class |
|---|---:|---:|---:|---|
| n2h_pbuf_def_alloc_fail_payload | 19 | 19 | 19 | HARDWARE VERIFIED: no new DDR pbuf failure |
| n2h_pbuf_def_free_count (of 14,884) | 13,316 | 13,304 | 13,302 | HARDWARE VERIFIED |
| n2h_pbuf_ocm_alloc_fail_payload | 0 | 67,193 | 129,704 | HARDWARE VERIFIED, **not in Sply's review** |

- **OCM pbuf allocation failures grow in both runs** (+67,193, then +62,511). OCM is the small on-chip pool. These failures are probably fallbacks to the DDR pool, which shows no failures and keeps over 13,300 of 14,884 buffers free. That is a HYPOTHESIS: the firmware fallback is not visible from the host. They should be collected and reported, not treated as drops.
- **NSS UBI core during the download (M):** Min 1 %, Avg 9 %, Max 30 %, averaged over 1 s. HARDWARE VERIFIED. The UBI core is not saturated at that sample.

## A3. Radio side (5 GHz client, `phy1-ap0`)

| | S1 | M | S2 |
|---|---|---|---|
| signal / avg | −40 / −38 dBm | −31 / −34 dBm | −58 / −57 dBm |
| tx bitrate | 1080.6 HE-MCS10 2SS 80 MHz | 1080.6 HE-MCS10 | 1200.9 HE-MCS11 |
| rx bitrate | 1200.9 HE-MCS11 | 216.1 HE-MCS2 (last frame, download phase) | 1200.9 HE-MCS11 |
| tx retries / failed | 174 / 181 | 174 / 185 | 174 / 187 |

- Sply's −31 to −40 dBm range covers S1 and M only. **S2 is −58 dBm**, so the client moved or turned between the runs. This is HARDWARE VERIFIED, and it means the upload run was not measured at the same signal level as the download.
- TX retries stay at 174 across all three points, and TX failed grows by 6 while about 850k frames are sent. The radio link is not the source of the descriptor exhaustion. HARDWARE VERIFIED.
- `rx bitrate` at M is the rate of the last received frame during a download (ACKs or management frames), not a link capability. It carries no weight.

## A4. Switch PAUSE (RTL8367S-VB, family D)

| Counter | V/before Run 1 | S1 | S2 | Run 2 Δ |
|---|---:|---:|---:|---:|
| p06 (CPU port) dot3OutPauseFrames = eth0 mmc_rx_pause_frames | 0 | 791,004 | 1,372,960 | +581,956 |
| lan1 dot3OutPauseFrames | 0 | 445,260 | 772,468 | +327,208 |
| lan1 ifOutMulticastPkts | 53 | 445,316 | 772,529 | +327,213 |
| wan dot3OutPauseFrames | 0 | 4,097 | 7,603 | +3,506 |
| every dot3InPauseFrames, eth0 mmc_tx_pause_frame, mac_tx_in_pause | 0 | 0 | 0 | |
| lan1 ifOutUcastPkts | 246 | 246 | 246 | 0 |

All HARDWARE VERIFIED. What follows from them:
- **No device ever sends PAUSE to the switch.** Every PAUSE frame is generated by the switch: towards the SoC on p06, towards the idle lan1 host, and a few towards wan.
- **"lan1 multicast tracks PAUSE" is the MIB counting PAUSE as multicast.** lan1 multicast minus lan1 PAUSE is 61 at S2, and lan1 carried no unicast at all. lan1 `ifOutOctets` 49,522,449 ≈ 772,468 × 64 B. No multicast traffic was flowing. HARDWARE VERIFIED.
- **Traffic path.** The test traffic is WAN ↔ 5 GHz Wi-Fi: wan ifIn grows 0.93 → 2.13 GB and ifOut 0.91 → 1.66 GB. The CPU link is 2500base-x and wan is 1 Gb/s (kernel log lines 461, 501, 584).
  - p06 out-PAUSE throttles the SoC's transmit into the switch, which is the upload direction (Wi-Fi → wan).
  - Download traffic enters on wan and would pause the WAN host, and wan out-PAUSE is small (+3,506).
  - **So the PAUSE storm belongs to upload**: the 2.5 G → 1 G rate step overruns the switch buffer, which then applies flow control on every flow-control-enabled port, lan1 included. SOURCE VERIFIED by direction; MAINTAINER REPORTED by Sply. It is a HYPOTHESIS for the timing within Run 2, because M has no ethtool sample.
- **Download descriptor exhaustion (A1) and upload flow control (A4) are separate effects.** They differ in direction, in the counters that move, and in the run phase where each appears. Neither explains the other.
- **Family scope.** All of this is on RTL8367S-VB (family D). Family C (RTL8367S, switch ID `0x6367`) has its own MIB, buffer and flow-control defaults, and has not been measured. Nothing here applies to family C (BLOCKED: no family C capture).

## Root-cause register (Dec 15 update)

| ID | Finding | Class | Next |
|---|---|---|---|
| R-15-1 | QCN6122 NSS SW TX descriptor pool exhausts under 5 GHz download (4096/radio, 256M profile) | HARDWARE VERIFIED (counters), mechanism HYPOTHESIS | isolated 8192 candidate, same-unit A/B |
| R-15-2 | TCL ring / HW descriptors are not the limit | HARDWARE VERIFIED | none (NO-GO on TCL bump stands) |
| R-15-3 | Upload PAUSE storm from the 2.5G→1G CPU-to-wan step on RTL8367S-VB | HARDWARE VERIFIED counters, direction SOURCE VERIFIED, timing HYPOTHESIS | collect ethtool at each phase (collector, Workstream I) |
| R-15-4 | PAUSE counted inside ifOutMulticastPkts by the Realtek MIB | HARDWARE VERIFIED | reporter must not treat multicast as traffic on these ports |
| R-15-5 | OCM pbuf allocation failures grow (+129,704) with DDR pool healthy | HARDWARE VERIFIED, impact HYPOTHESIS | collect and report; not a drop counter |
| R-15-6 | RADIO_BUF_CFG declared 8 of 12 bytes, response dropped | SOURCE VERIFIED | 999-999-10 (TARGET COMPILE pending) |
| R-15-7 | Upload run measured at −58 dBm vs download at −31…−40 dBm | HARDWARE VERIFIED | synchronized baseline must fix client position |
| R-15-8 | NSS UBI core 9 % avg / 30 % max during download | HARDWARE VERIFIED (one 1 s sample) | sample repeatedly |

## Not claimed

No sustained-rate figure was measured in this capture: no iperf output is included. Nothing here shows 900 Mb/s, a fixed throughput dip, or production readiness. The only conclusions are which counters move and in which phase.
