# Dec 12 AP-only results: DHCP, memory, NET_RX and ramtest-3 R1 comparability

**Status: offline analysis and host-tested read-only tools.** Nothing here ran on a router. No firmware, carveout, descriptor limit, watchdog or production default changes.

Every statement below carries one of four labels:

| label | meaning |
|---|---|
| **HW** | measured on hardware by a tester and reported in issue #10 |
| **SRC** | read in pinned source or in the released R1 rootfs (file hash given) |
| **OFFLINE** | produced by host tests or offline artifact checks in this repository |
| **HYPOTHESIS** | consistent with the evidence, not confirmed |

No new firmware defect is confirmed here. The only defects fixed in this branch are in the diagnostic tooling itself (section 6).

**Inputs:**
- Sply's issue #10 comments 7657443447 (AP-only results), 7660043493 (R1 release) and 7661460256 (alpha1 boot-loop analysis).
- The ramtest-2 AP-only UART log Djqp6iyE.
- The released `v0.8.1-refb-ramtest-3` pair. Release SHA-256 values were matched locally; the binaries are not redistributed.
- Rootfs files below were extracted from both released FITs. Each is byte-identical between OFF and ON (sha256 prefix in brackets):
  - `/etc/init.d/dnsmasq` [07d5d4758f78c45c], identical to OpenWrt `98b1185`
  - `/etc/config/dhcp` [a62a6d2bc3170e75]
  - `/usr/sbin/nss-dwmac-up` [4ada0ace7293e9ec]
  - `/usr/sbin/nss-irq-affinity` [3d37f0f740258d04]
  - `/etc/init.d/nss` [b6eb70fb5bb88042]
  - `/etc/init.d/qca-nss-pbuf` [1187ff6d87dd37a0]
- Driver: qca-nss-drv `705629dab29e` as built in the validated tree.

## 1. DHCP timeout on lan1 and Wi-Fi (HW: intermittent over 4–5 hard boots, not reproduced since)

**What the working boot shows (HW, Djqp6iyE):**
- lan1 flaps up → down (1 s) → up after every link-up.
- Operator `nss start` and `network restart` at about 72 s; NSS armed at 79 s; WAN link up at 294 s.
- DISCOVER/OFFER/REQUEST/ACK on br-lan for both clients.
- No capture exists from a failing boot.

**Pinned mechanism (SRC, `/etc/init.d/dnsmasq` [07d5d4758f78c45c]):**
- **L1237/L1243:** at `boot` (`BOOT=1`, L1361) dnsmasq skips `dhcp_add`. The lan range is first written by the interface trigger reload (L1352).
  - L1321 forces the trigger for an interface without a device even when its DHCP section has `ignore 1`, so `wan` reloads dnsmasq too.
- **L562–567:** `/etc/config/dhcp` [a62a6d2bc3170e75] has no `force` for `lan`, so every `dhcp_add` for lan calls `dhcp_check br-lan`. A non-zero result logs `found already running DHCP-server on interface 'br-lan' refusing to start` and writes **no** lan `dhcp-range`.
- **L108–125 `dhcp_check`:**
  - L113: a non-empty stamp `/var/run/dnsmasq.<cfg>.br-lan.dhcp` is returned as is.
  - L118: if `devstatus br-lan` says `up=false`, it returns 1 **without** writing a stamp. That also logs the "refusing" line and skips the range, but the next trigger probes again.
  - L121: otherwise `udhcpc -n -q -s /bin/true -t 1 -i br-lan`. Any answer means 1 (refuse); it is written to the stamp and reused by every later reload.
- **L1312:** only `dnsmasq_stop` deletes the stamps. `reload_service` (L1409) does not. `/etc/init.d/network restart` and `nss start` therefore keep a cached refusal.
- BusyBox in the R1 FITs provides `udhcpc`.

**Candidates:**

| id | mechanism | fits "lan1 + Wi-Fi, whole boot, intermittent" | decisive evidence on a failing boot |
|---|---|---|---|
| H1 (**HYPOTHESIS**) | dnsmasq's one-shot probe got an answer; the refusal is cached for the boot | Yes: bridge-wide, sticky, depends on what answers during a short probe window. **Requires a DHCP server reachable on the LAN segment at that moment; never observed.** | stamp `=1`, "refusing" log line, no lan `dhcp-range`, no UDP :67 socket. Recovers on `/etc/init.d/dnsmasq restart`, not on reload. |
| H1b | probe while br-lan is down (L118) | Only transient: the next trigger re-probes | "refusing" log line, **no** stamp, range appears later |
| H2 | config generated without a lan range for another reason | Partly; self-heals on the next lan/wan event | `NO_DHCP_RANGE`, stamp ≠ 1, lan up with address |
| H3 | dnsmasq not running | Yes, but DNS fails too | `DNSMASQ_NOT_RUNNING` |
| H4/H5 | DISCOVER does not reach the host, or replies are lost | Only if the fault is common to the DSA/NSS and ath11k paths (the bridge) | DISCOVER count and br-lan rx flat while the client retries; DISCOVER without REQUEST |
| H6 | firewall input drop | Unlikely: lan zone accepts input | fw4 `input_lan`, UDP NoPorts/InErrors |
| H7 | NSS takeover window | No: transient, and the host Wi-Fi path does not cross the NSS data plane | failure confined to the minutes around the arm |

No fix is proposed: the probe-and-cache is upstream behaviour, and `option force 1` would only hide a second DHCP server.

**Tool: `tools/validation/ax23-dhcp-diag.sh` (read-only, BusyBox sh).**
- `snapshot`: dnsmasq/procd state, dhcp_check stamps, generated DHCP lines, netifd lan/wan, links, routes, bridge port states, the UDP :67 socket and drops, SNMP UDP, fw4 input listing, log transaction counts and link events. It prints a `signals=` line. Client hostnames are masked at source.
- `watch I N [DIR]`: CSV plus up to 6 captures when the signal set changes.
- `events S`: ubus events with uptime.
- `pcap S [N]`: BOOTP header summary; tcpdump only.

**Operator use on every ramtest-3 boot:**
1. Copy the script to `/tmp`.
2. Start it before the first client connects:
   ```
   sh /tmp/ax23-dhcp-diag.sh watch 5 720 /tmp/ax23-dhcp &
   ```
3. On a timeout, before touching anything:
   ```
   sh /tmp/ax23-dhcp-diag.sh snapshot fail1
   ```
4. Then replug the client while `events 60` runs.
5. Only after that, optionally run `/etc/init.d/dnsmasq restart` and note whether DHCP recovers.

## 2. Memory: MemAvailable −15,044 kB after traffic and the ON-image pool settings

**HW (Djqp6iyE, `ax23_report.py memdelta`):**
- MemFree −15,160 kB, MemAvailable −15,044 kB from dual-AP idle to post-traffic.
- Slab +600 kB; Anon, Shmem, KernelStack and Vmalloc together −4 kB (+152/+28/−88/−96).
- The unclassified remainder (MemTotal minus every meminfo class) grows by **+14,560 kB, 96 % of the MemFree drop**.
- Order-10 free blocks fall from 11 to 3 (fragmentation). Buddy totals still equal MemFree.

**How the NSS empty-buffer pool works (SRC, `nss_core.c`):**
- **Allocation (L2109–2131):** each firmware empty buffer whose payload fits a page gets one `alloc_page(GFP_ATOMIC | __GFP_NOWARN)` plus `build_skb`. These pages belong to no meminfo class, so they land in the unclassified remainder.
- **Refill trigger (L2251–2290):** the host refills only when the firmware asks, through the empty-buffer SOS/queue interrupt. Each refill fills only the free slots of the H2N empty-buffer descriptor ring: `count = (nss_index − hlos_index − 1) mod size`.
- **`nss_skb_count` (L2191 inc, decrements at every return path):** buffers currently handed to the firmware.
- **On allocation failure (L2162–2168):** `nbuf_alloc_errors` increments, an `nss_warning` is issued and the refill stops. The firmware asks again later. Atomic allocations never invoke the OOM killer: the visible symptom is buffer starvation and drops, not an OOM line.
- **Watermarks (`nss_n2h.c` L575–640):** `n2h_low/high_water_core0` are firmware pool watermarks sent with `SET_WATER_MARK`. When unset, reading the sysctl returns the firmware default.

**Capacity vs. incremental vs. existing vs. actual (SRC + HW):**

| quantity | value | status |
|---|---|---|
| ON high-water mark | `n2h_high_water_core0=16336`, `extra_pbuf_core0=800000`, `n2h_wifi_pool_buf=0` (`qca-nss-pbuf` L237, IPQ5018 256 MB branch) | SRC |
| Capacity ceiling if the firmware ever held 16336 page-backed buffers | 16336 × 4 KiB = **63.8 MiB** | arithmetic upper bound, **not** an allocation the driver makes at once |
| OFF high-water mark | firmware default: `qca-nss-pbuf` exits at L133 when `nss_offload≠1`, so OFF never writes a watermark | SRC; value not captured |
| Incremental requirement ON − OFF | (16336 − OFF default) × 4 KiB, plus about 196 descriptor pages for `extra_pbuf_core0` (script comment L228; allocator not re-verified here) | unknown until the OFF default is read |
| Existing buffers on Dec 12 | not captured (`nss_skb_count` not logged) | — |
| Unclassified growth on Dec 12 | +14,560 kB ≈ 3,640 pages | HW; attribution to the pool is a **HYPOTHESIS** |
| Actual behaviour | demand-driven refill, bounded per event by free ring slots; failures counted, never OOM-killed | SRC |

**Risk before ramtest-3 ON (HYPOTHESIS):**
- After traffic on the OFF-equivalent run, 31 MiB was available. If ON firmware demand drives its pool well past the OFF level, atomic page allocations can fail.
- The result would be `nbuf_alloc_errors` growth and Wi-Fi/wired drops rather than an OOM message.
- The 16 MiB M2 gate is checked at idle and does not cover this.
- Do not change the values. Measure them:
  - `ax23-memtrace.sh sample 5 400` logs `nss_skb_count`, `nss_pool_kB`, `nbuf_alloc_errors`, pcp pages and the unclassified remainder per phase.
  - `detail` reads the active watermarks on both boots.
- A rising `nbuf_alloc_errors` on ON is a stop condition for the comparison.

**Second asymmetry (SRC):** the same ON-only path calls `set_pcp_high_fraction` (L241), setting `vm.percpu_pagelist_high_fraction=100`. OFF keeps the kernel default. Pages on the per-CPU lists count in neither MemFree nor MemAvailable, so the OFF and ON memory figures are not measured under the same page-list policy. memtrace records `pcp_pages`.

**Load/recovery procedure (both boots, same clients):**
1. `echo idle0 > /tmp/ax23-mem.phase`, start `sample 5 400 > /tmp/mem.csv &`, wait 5 min.
2. Three cycles of `burstN` (the runbook's 120 s iperf3) and `idleN` (5 min).
3. Run `detail` after idle0, idle1 and idle3.
4. Analyse with `python3 ax23_report.py memtrace mem.csv`. Verdicts:
   - **RETAINED-POOL:** one step down, then flat within ±1 MiB.
   - **LEAK-SUSPECT:** a step down after every cycle.
   - **RECOVERED**, or **MIXED** otherwise.

## 3. NET_RX imbalance and IRQ initialization order

**HW (Djqp6iyE, traffic window):**
- NET_RX: CPU0 +782,933 vs CPU1 +27,004.
- Every ath11k copy-engine, ring and DP_EXT interrupt that fired was on CPU0, as were nss_queue0 and the empty-buffer interrupts.
- CPU1 took nss_queue1 and function-call IPIs.

**Source references (SRC, released R1 rootfs):**
- `nss-irq-affinity` L35–37: the ath11k ring interrupts stay on CPU0 by design ("under wifili carry monitor/PPDU housekeeping only"). In host mode (`nss_offload=0`) those rings carry all Wi-Fi data.
- `nss-irq-affinity` L90–97: the copy engines ce1–ce3 move to CPU1 only if they appear within `poll_until 5`. Otherwise it logs "no Wi-Fi copy engines to place".
- `nss-dwmac-up` L531–532: `nss-irq-affinity` runs once, at the end of the arm.
- **ON:** `nss-dwmac-up` L347 `wifi_load_now 1` probes ath11k **before** L531, so the copy engines exist and go to CPU1.
- **OFF:**
  - `nss-dwmac-up` L137 returns early from `wifi_load_now` when `wifi_offload=0`.
  - `/etc/init.d/nss` L65–71 suppresses host-mode autoload under the OFF overlay's `wifi_autoload=0`.
  - The release's OFF steps then run `modprobe ath11k_ahb` by hand after `nss start`, i.e. **after** `nss-irq-affinity` gave up, so the copy engines stay on CPU0. Dec 12 shows exactly this placement.

**Why an unmatched OFF/ON comparison can be invalid:** OFF and ON would differ in interrupt placement as well as in NSS ownership. CPU time, NET_RX distribution, softirq latency and possibly throughput deltas would mix both effects. Nothing here claims that moving interrupts raises throughput; the steering candidates exist to measure that separately (section 5).

**Recorded R1 initialization differences** (SRC, from the released rootfs and release text):

| item | OFF | ON | authorized? |
|---|---|---|---|
| `wifi_offload`, `wifi_activation`, gate file | 0 / – / absent | 1 / experimental / present | **yes**: the experiment |
| ath11k load point | by hand, after `nss start` | `nss-dwmac-up` L347, before L531 | consequence of R1 (no live reload on IPQ5018) |
| copy-engine IRQs | CPU0 | CPU1 | **no**: normalize |
| `vm.percpu_pagelist_high_fraction` | kernel default | 100 | **no**: record or normalize |
| ath11k `debug_mask` | `0x61` set by hand (AHB/BOOT/QMI; no DATA/DP bits) | module default | **no**: record; bring-up categories only |
| NSS pool watermarks | firmware default | 16336 / 800000 / 0 | yes: part of Wi-Fi NSS activation |

**Recommendation for the OFF boot (no rebuild needed):**
1. After `modprobe ath11k_ahb` and before the APs and traffic, run `/usr/sbin/nss-irq-affinity` once. This is the same production script ON already ran, and it is idempotent for this board.
2. Capture `grep -E 'ce[0-9]|nss_' /proc/interrupts` and every `/proc/irq/*/smp_affinity_list` on both boots.
3. Record or match `vm.percpu_pagelist_high_fraction` and `debug_mask`. Sply decides whether to match or record them.

## 4. R1 artifact comparability (OFFLINE)

`compare_ramtest_fits.py` on the released pair:
- FIT trees match except data, hashes, timestamp and description.
- `fdt-1` is byte-identical (sha256 `10901614…`), with the RAM-test marker and 16/16 MTD read-only.
- Same kernel banner.
- The initramfs differs in exactly 4 entries: `zz-stage4a-manual` removed; `zz-ramtest3-on-arm`, `etc/nss` and `etc/nss/wifi-stage4a-gates` added. This matches `rootfs-off-vs-on.diff`.
- The tool still says **NOT EQUIVALENT**: 38 bytes of the decompressed Image differ before the embedded initramfs.
  - 20 of them are the GNU build-ID note.
  - The other 18 sit in four small clusters at Image offsets 0xb07b1c–0xb07b29, 0xc32d9d–0xc32d9e, 0xc48fb1–0xc48fb6 and 0xc49021–0xc4902a. One plausible cause is address references shifted by the different-sized embedded initramfs (**HYPOTHESIS**: not mapped against the release `vmlinux` or link map).
- **Open:** a byte-identical kernel cannot be claimed until those offsets are mapped.

## 5. Steering experiments stay out of R1

The hwirq-resolved host-path candidates C1–C4 live on the separate branch `research/dec12-steering-ramtest` (`research/steering-ab/plans/dec12-ramtest-host-wifi.tmpl`, `tools/ax23-steer-plan.sh`). They run only through `ax23-steer-ab.sh`, which restores every value after each phase and refuses `nss_*` interrupts.

**Do not run them on either R1 boot.** The only interrupt action recommended for R1 is the one-time production `nss-irq-affinity` call on OFF (section 3), which reproduces ON's placement instead of testing a new one.

## 6. Tooling in this branch (OFFLINE)

| tool | purpose |
|---|---|
| `tools/validation/ax23-dhcp-diag.sh` | DHCP capture (section 1) |
| `tools/validation/ax23-memtrace.sh` | memory series (section 2), ≤ 7200 rows; the OOM stop counts only new kernel-log lines |
| `ax23_report.py memtrace`, `memdelta` | analysis of memtrace and meminfo dumps |
| `ax23_report.py r1compare OFFDIR ONDIR` | goodput/p95 with ≥ 3 valid runs, memory, CPU, stability. Snapshot offload output is labelled counter activity, never acceleration |
| `tools/ramtest/compare_ramtest_fits.py` | the FIT check in section 4 |

`ax23_report.py redact` masks compressed, scoped and IPv4-mapped IPv6 (`9692ea6`).

**Tool defects fixed before publication:**
- the DHCP tool read the system log seven times per sample
- client hostnames were not masked
- memtrace accepted 100,000 rows (about 30 MB of tmpfs)
- memtrace stopped on an OOM line older than the run
- `r1compare` could have repeated the snapshot `ACCELERATED` verdict

## 7. Recommendations and open questions

**For Sply:**
- Prefer the read-only `0:QSEE` hash comparison between the AX23 v2 and Veraxis's AX21 v5, plus Veraxis's R1 results (both FITs carry `999-999-06`), over deliberately reproducing the 0x61 oops by flashing the UART-less AX23 v2.
- Apply the OFF normalization in section 3, or record the asymmetries next to the results.

**For Veraxis:**
- Run `ax23-dhcp-diag.sh watch` and `ax23-memtrace.sh sample` on both boots.
- Keep 3 or more interleaved iperf3 repetitions per condition.
- Redact with the current `ax23_report.py` (the release attachment predates `9692ea6`).

**Open questions about the failing DHCP boots:**
1. Was WAN cabled at power-on?
2. Could the upstream DHCP server be reached from a LAN port?
3. Did the client recover without a reboot?
