# AX21/AX23 final validation suite

The suite is a small set of tools on top of the existing staged tools; it replaces none of them.

| Tool | Runs on | Purpose |
|---|---|---|
| `tools/ramtest/ax23-ramboot-check.sh` | router | Safety gates: RAM root, MTD, UBI `ro_mode`, plus the per-radio ath11k verdict. `logcheck FILE` replays a saved log. |
| `tools/ramtest/ax23-stage-capture.sh` | router | Stages A–J of the Stage 4a procedure (unchanged). |
| `tools/validation/ax23-validate.sh` | router | Profiles A–G, evidence snapshot, soak sampler, printed operator steps |
| `tools/ax23-snapshot.sh` | router | Existing low-volume sample (steering A/B) |
| `tools/ax23-ab-client.py` | Linux client | One iperf3 + ping measurement (existing) |
| `tools/validation/ax23-bench.py` | Linux client | Condition matrix, ≥3 interleaved reps, traffic only with `--confirm-traffic` |
| `tools/validation/ax23_report.py` | operator PC | UART, QMI layout, memory trend, bench statistics, OFF/ON offload verdict, report, redaction |

Copy `tools/ramtest/*.sh` and `tools/validation/ax23-validate.sh` to `/tmp` on the router, keeping the directory layout, or set `AX23_TOOLS=/tmp`. Run everything from the UART console and save the console output on the PC. Nothing is stored on the router.

## Safety model

- **Read-only by default.** `ax23-validate.sh` never loads or unloads modules, starts or stops services, runs `uci set/commit`, `wifi`, `nft`, `sysctl -w`, MTD/UBI/NAND commands, `fw_setenv` or `reboot`, writes debugfs, or generates traffic. A static test enforces this (`test_static_read_only`).
- **Operator actions are explicit.** `ax23-validate.sh steps X` prints the commands for a step; the operator types them.
- **Traffic is explicit.** `ax23-bench.py run` refuses to start without `--confirm-traffic`.
- **No crash injection.** No `simulate_fw_crash`, no watchdog changes, no driver reloads.
- **Gates stop the run.** Exit 1 (FAIL) or 2 (UNKNOWN) means stop. Do not start the next profile.
- **Missing data is never invented.** An absent kernel interface prints `UNAVAILABLE: …`. Operator-only values (FIT SHA-256, hardware family) print `OPERATOR-SUPPLIED-MISSING` unless they are set in `AX23_TEST_IMAGE_SHA256` and `AX23_HARDWARE_REVISION`.
- **Redact before sharing.** Snapshots can contain addresses. Run `ax23_report.py redact FILE` (MACs, IPv4/IPv6, SSIDs and keys) or `report DIR`.

## Profiles

| Profile | State | Gate (FAIL/UNKNOWN stops) | Prerequisite |
|---|---|---|---|
| **A** wired NSS baseline | ramtest-2, Stage 4a manual start done, no ath11k | RAM root; 16 read-only MTDs; stage-capture B (NSS 12.2, heartbeat, ECM, DSA nodes, `extra_pbuf_core0=0`), C (flow offload 0, no flowtable) and D (M1 ≥ 37 MiB); no OOM or oops | Stage A of stage-capture passed |
| **B** radios loaded, APs off, Wi-Fi NSS off | after `modprobe ath11k`, debug 0x60, `modprobe ath11k_ahb` | debug_mask 96 (bit 0x01 fails); 2 PHYs + `ath11k_ahb`; `nss_offload=0` and `wifi_offload=0`; no wireless netdev; per-radio verdict PASS; M2 ≥ 16 MiB | A PASS |
| **C** AP-only, Wi-Fi NSS off | as B plus operator-started AP(s) | as B but a wireless netdev must exist | B PASS |
| **D** Wi-Fi NSS on | **separate guarded RAM boot (ramtest-3)** | 2 PHYs, per-radio verdict, M2, `nss_offload=1`, `wifi_activation=experimental`, `extra_pbuf_core0=800000`, ECM flow guard armed. Prints that this is not datapath proof. | Sply's ramtest-3 and B/C PASS on the same unit |
| **E** OFF/ON comparison | snapshot before and after each identified flow | 2 PHYs, no OOM or oops. Verdict comes from `ax23_report.py offload BEFORE AFTER`. | B/C (OFF) or D (ON) PASS |
| **F** AX23 family-C boot | any boot that stays up long enough | read-only MTD, switch variant, QSEE/SCM/Q6/DSA/reset lines | full UART from U-Boot is the real evidence |
| **G** release candidate | installed image only | refuses a RAM root; 2 PHYs, per-radio verdict, M2, no OOM or oops | separately approved persistent install |

## Evidence collected per snapshot

| Group | Items |
|---|---|
| Identity | UTC, label, board, model, `DISTRIB_REVISION`, FIT SHA-256 (operator), hardware family (operator), kernel, switch variant, rootfs type, uptime |
| Firmware | NSS firmware, ath11k `fw_build_id`, Q6 image (from the kernel log) |
| Parameters | ath11k `nss_offload`/`debug_mask`/`frame_mode`; n2hcfg `extra_pbuf_core0`/`n2h_high_water_core0`/`n2h_wifi_pool_buf`; relevant modules |
| Flash | every MTD name and flags; every UBI device `mtd_num` and `ro_mode` |
| UCI | NSS keys, pbuf profile, flow offload, packet steering, radio0/1 disabled/country/channel/htmode/band (never SSID or key) |
| Memory | MemTotal/Free/Available, Cached, Shmem, Slab, SReclaimable, SUnreclaim, KernelStack, PageTables, VmallocUsed, AnonPages, Percpu, buddyinfo |
| CPU | per-core `/proc/stat`, softirqs (NET_RX/TX, TASKLET, TIMER, RCU), filtered `/proc/interrupts` |
| Thermal | every thermal zone |
| NSS/ECM | `nss-status` (first 60 lines), glue status, ECM IPv4/IPv6 `accelerated_count`, connection count, filtered wifili/n2h/ipv4/ipv6 stats |
| Flow and routing | flowtable count, IPv4/IPv6 routes, bridge VLANs, link list |
| ath11k | `tx_resource_stats`, remoteproc state, counts of firmware recovery, completion errors and allocation failures |
| Kernel log | filtered last 60 lines |

The cost is one pass of `cat`/`grep`/`awk` over procfs, sysfs and debugfs. Take snapshots only **before and after** a measurement window, never during one.

## Memory soak

`sh ax23-validate.sh soak INTERVAL COUNT [FLOOR_KIB]` prints a CSV line per sample. It stops itself when any of these happen:

- MemAvailable stays below the floor (default 16,384 kB) for 3 consecutive samples;
- an OOM or allocation failure appears;
- there are ≥2 new firmware-recovery events;
- any thermal zone reaches `AX23_TEMP_STOP_MC` (default 95,000 m°C).

It cannot stop traffic; the operator stops the load when it prints `STOP:`. Analyse the CSV with `ax23_report.py memory CSV`. The tool reports the slope of each counter and classifies it:

- **CACHE:** reclaimable growth;
- **SUSPECT-LEAK:** SUnreclaim > 256 kB/h over ≥ 2 h;
- **SHMEM-GROWTH:** tmpfs files are growing;
- **FRAGMENTATION:** free order-10 blocks are declining;
- **SHORT:** under 2 h; the trend is indicative only.

| Soak stage | Duration | Load | Interval |
|---|---|---|---|
| Smoke | 15 min | idle plus one client association cycle | 60 s |
| Sustained normal | 2 h | one TCP stream per band at ~50% of the measured TCP median | 120 s |
| Mixed stress | 2 h | bench conditions `wired+5g` and `2g+5g`, repeated | 120 s |
| Extended | 24–72 h | normal plus periodic client reconnects | 300 s |

Never deliberately exhaust memory on the tester's router. The production watchdog policy is not touched. The 37 and 16 MiB gates are diagnostic floors, not stability guarantees.

## Report generation

```sh
python3 tools/validation/ax23_report.py uart  run3.log                 # stages, meminfo, QMI, PHYs
python3 tools/validation/ax23_report.py qmi   run3.log refb-candidate.dts
python3 tools/validation/ax23_report.py bench results/                 # >=3 runs per condition
python3 tools/validation/ax23_report.py offload before.txt after.txt   # always INCONCLUSIVE (exit 2); flow attribution needs the ECM rule
python3 tools/validation/ax23_report.py report evidence-dir/ > REPORT.md  # redacted
```

## Tests

| Suite | Cases | Shells |
|---|---|---|
| `research/wifi-nss-ref-b/tests/ramboot-logcheck.test.py` | 24 log cases + 2 input cases + 9 static guards | dash, BusyBox ash |
| `tests/host/test_ax23_validation.py` | 32: profiles, negative controls, missing interfaces, usage, soak stops, static read-only, QMI negatives, redaction, memory, bench, offload verdicts | dash, BusyBox ash |

Results are in `outputs/dec12-final-validation/` (local).
