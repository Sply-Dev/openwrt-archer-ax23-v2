# Dec 12 AP-only results: DHCP, memory, NET_RX and ramtest-3 R1 readiness

**Status:** offline analysis plus host-tested tools. Nothing here ran on a router. No firmware, carveout, descriptor limit or watchdog setting is changed. No root cause is claimed for the DHCP timeout.

**Inputs:**
- Sply's issue #10 comment 7657443447 (2026-12-12).
- The AX21 v5 ramtest-2 AP-only UART log Djqp6iyE, from a run where DHCP worked.
- Pinned sources: OpenWrt `98b1185` (dnsmasq 2.93 init, netifd `06d06c8`, procd `6a22d39`); qca-nss-drv `705629d` as built in `dec10-final-integrated-validation4`; this branch's `package/nss/nss-tools`.

## 1. DHCP timeout (both lan1 and Wi-Fi, 4–5 hard boots, later not reproducible)

### What the working boot shows (Djqp6iyE)
| uptime | event |
|---|---|
| 10.9 s | procd init. dnsmasq has START=19 and runs before network (START=20). |
| 21.5–21.8 s | netifd builds br-lan (lan1–4). |
| 23.7 s | lan1 forwarding. Link flaps 1 s later and is back at 27.8 s. The same up → down → up pattern repeats on every client replug (465.9/466.9/469.0 s, 575.1/578.2 s). |
| 71.7–77.6 s | The operator runs `nss start` (all ports down, tagger switch) and then `network restart`. The bridge is rebuilt. |
| 79.1–80.6 s | NSS arms; the vlan nodes and ECM come up. |
| 294 s | WAN link up. dnsmasq re-reads its config about 7 s later. |
| 465–575 s | DISCOVER/OFFER/REQUEST/ACK on br-lan for both clients. |

The UART evidence covers this one good boot only. The failing boots have no capture.

### Source facts (pinned dnsmasq.init line numbers)
- **Boot (L1237/1243, `BOOT=1`):** dnsmasq skips `dhcp_add`, so its first DHCP config comes from the procd interface trigger. The trigger reloads dnsmasq when `lan` comes up (L1340–1357).
  - `add_interface_trigger` (L1315–1324) forces `ignore=0` when the interface has no device yet. So `wan` also gets a reload trigger at boot, although its section has `ignore 1`.
- **`dhcp_check` (L108–125):** before writing a lan `dhcp-range`, `dhcp_add` (L561–567) runs `udhcpc -n -q -t 1 -i br-lan`. If any DHCP server answers on br-lan, it logs `found already running DHCP-server on interface 'br-lan' refusing to start` and writes no range.
  - **The result is cached** in `/var/run/dnsmasq.<cfg>.br-lan.dhcp`. Every later reload reuses it.
  - Only `dnsmasq_stop` removes the cache file (L1312), for example on `/etc/init.d/dnsmasq restart`.
  - A probe while br-lan is down (devstatus `up=false`) refuses without caching. The next trigger probes again, which can be the WAN-up reload.
- **Config changes:** `procd_set_param file $CONFIGFILE` (L1274) restarts dnsmasq whenever the generated config changes. `reload_service` = regenerate config + SIGHUP (L1409–1412).
- **nss-dwmac manual mode** (`nss-dwmac.init` `start_service`): it returns before any tagger or fabric change. The ramtest boot keeps the stock DSA topology until the operator runs `nss start`.

### Candidate mechanisms, what each predicts, and the evidence that decides
| id | mechanism | fits "both lan1 and Wi-Fi, whole boot, intermittent" | decisive evidence in a failing boot |
|---|---|---|---|
| H1 | **dnsmasq's one-shot probe got an answer**, so the refusal is cached for the boot. | Yes: bridge-wide, sticky until a dnsmasq restart, and depends on what answers during a short probe window. It requires a DHCP server reachable on the LAN segment at that moment. | Stamp file `=1`; the `refusing to start` log line; no lan `dhcp-range`; no UDP :67 socket. `/etc/init.d/dnsmasq restart` (after capture) restores DHCP. |
| H2 | **dnsmasq config generated without a lan range** (lan subnet not known at the last reload, no later event). | Partly. Self-heals on the next lan/wan event. | `NO_DHCP_RANGE` with stamp ≠ 1. The lan interface is up with its address. |
| H3 | **dnsmasq not running** (jail/respawn failure). | Yes, but DNS fails too. | `DNSMASQ_NOT_RUNNING`. procd instance state. |
| H4 | **DISCOVER never reaches the host** (L2 path). | Only if the fault is common to the DSA/NSS and ath11k paths, i.e. the bridge itself. | DHCPDISCOVER count flat while the client retries; br-lan rx_packets and UDP InDatagrams flat; port states. |
| H5 | **Replies lost on egress.** | Same restriction as H4. | DISCOVER and OFFER logged, no REQUEST; client capture. |
| H6 | **Firewall input drop.** | Unlikely: the lan zone accepts input, and fw4 matches by name. | fw4 `input_lan` listing; UDP NoPorts and InErrors. |
| H7 | **NSS takeover window** (`nss start` then `network restart`). | No: transient, and the Wi-Fi path does not cross the NSS data plane. | Failure confined to minutes around the arm. |

H1 is the only mechanism found in source that makes a DHCP outage sticky for the whole boot and covers lan1 and Wi-Fi alike. It is **not** a finding.
- Its precondition (another DHCP server visible on br-lan during the probe) has not been observed.
- No failing-boot data exists.
- The questions in §5 decide it.

No fix is proposed. The probe-and-cache logic is upstream behaviour, and `option force 1` would only hide a second DHCP server on the LAN.

### Tool: `tools/validation/ax23-dhcp-diag.sh` (read-only)
- `snapshot [LABEL]`: captures:
  - dnsmasq pid and procd state
  - the `dhcp_check` cache files
  - the generated DHCP lines
  - netifd lan/wan state
  - links, addresses, routes and bridge port states
  - UDP :67 socket queue and drops, SNMP UDP counters
  - fw4 input chains (list only)
  - DHCP transaction counts in the log, the last 80 related log lines and kernel link events

  It then prints the `signals=` line:
  - DNSMASQ_NOT_RUNNING
  - DHCP_CHECK_REFUSED(_LOG)
  - NO_DHCP_RANGE
  - NO_DHCP_ON_BRIDGE
  - NO_DNSMASQ_CONFIG
  - BRIDGE_MISSING
  - IFACE_DOWN
  - BRIDGE_NO_IPV4
  - NO_FORWARDING_PORT
  - NO_UDP67_SOCKET
  - UDP67_DROPS
  - NO_ADDRESS_RANGE_LOG
  - PACKET_ON_IFACE_WITHOUT_ADDR_LOG
  - OOM

  Exit 1 if any signal is present.
- `watch INTERVAL COUNT [DIR]`: CSV samples. A full snapshot is written to DIR when the signal set changes (at most 6).
- `events SECONDS`: every ubus event with uptime: netifd ifup/ifdown, and `ubus.object.add dnsmasq`, which is the dnsmasq (re)start time.
- `pcap SECONDS [N]`: only if tcpdump and timeout exist. Link and BOOTP header summary, ≤200 packets, ≤600 s, no payload. ramtest-2 has no tcpdump, so `watch` covers this with log and UDP counters.
- Host tests: `tests/host/test_ax23_dhcp_diag.py`, 16 tests under sh, dash and BusyBox ash, including a static check against service, uci, udhcpc and link writes.

**Operator use on every ramtest-3 boot.** At the first prompt, copy the script to `/tmp`, then:
```
sh /tmp/ax23-dhcp-diag.sh watch 2 600 /tmp/ax23-dhcp &
```
If a client times out:
1. `sh /tmp/ax23-dhcp-diag.sh snapshot fail1`
2. Unplug and replug the client while `events 60` runs.
3. Only then, optionally, run `/etc/init.d/dnsmasq restart` and note whether DHCP recovers.

Copy `/tmp/ax23-dhcp` out over UART before any reboot.

## 2. MemAvailable −15,044 kB between dual-AP idle and post-traffic

`python3 tools/validation/ax23_report.py memdelta <uart log>` on Djqp6iyE gives:

| kB | dual-AP idle | post-traffic | Δ |
|---|---|---|---|
| MemAvailable | 46,224 | 31,180 | −15,044 |
| MemFree | 55,732 | 40,572 | −15,160 |
| Slab (SReclaimable / SUnreclaim) | 23,760 (5,552/18,208) | 24,360 (5,784/18,576) | +600 (+232/+368) |
| AnonPages / Shmem / KernelStack / VmallocUsed | 4,292 / 27,828 / 1,828 / 10,716 | 4,444 / 27,856 / 1,740 / 10,620 | +152 / +28 / −88 / −96 |
| **unclassified** = MemTotal − MemFree − Cached − Buffers − Anon − Slab − KernelStack − PageTables − Vmalloc − Percpu | 56,892 | 71,452 | **+14,560 (96 % of the MemFree drop)** |

**What this rules in and out:**
- Page cache, slab (conntrack, ECM, skb heads), user processes and tmpfs together explain about 0.6 MB.
- Cached is all Shmem (the initramfs), so there is nothing reclaimable to win back.
- Buddyinfo shows order-10 free blocks falling from 11 to 3 and small-order blocks rising. Free memory is more fragmented, but MemFree still equals the buddy total, so per-CPU lists hold nothing significant.

**Source-backed candidate for the unclassified pages:**
- `nss_core_alloc_empty_buffer()` in the built qca-nss-drv gives every firmware empty buffer its own page (`alloc_page`, `build_skb`). Pages from `alloc_page` appear in no meminfo category.
- `nss_skb_count` (decremented on every return path in `nss_core.c`) counts the skbs the firmware currently holds.
- During traffic, `nss_empty_buf_queue` took +366,945 interrupts and `nss_empty_buf_sos` +12,737: the firmware was asking for buffers.
- 14,560 kB is about 3,640 pages. That is consistent with a pool the firmware fills under load and keeps, i.e. a retained pool rather than a leak.
- **Not proven:** `nss_skb_count` was not captured. ath11k RX buffers and page_pool pages are also page-backed.

**Hazard for the Wi-Fi NSS ON boot:**
- The ON profile requires `n2h_high_water_core0=16336` (IPQ5018 256M QSDK values, `AX23-WIFI-NSS-ACTIVATION-AUDIT.md`). The driver default pool size is `NSS_N2H_DEFAULT_EMPTY_POOL_BUF_SZ 8192`.
- With a page per buffer, a pool near those values would need 32–64 MiB. The post-traffic OFF boot had 31 MiB available.
- Allocations use `GFP_ATOMIC | __GFP_NOWARN`, so failures appear only in the drv `nbuf_alloc_errors` counter, never as a dmesg allocation failure.
- Do not change those values: measure them.

**Tool: `tools/validation/ax23-memtrace.sh` (read-only).** `sample INTERVAL COUNT [MARKFILE]` writes one CSV row per interval:
- every meminfo class and `untracked_kB`
- `nss_skb_count`, `nss_pool_kB`, `nbuf_alloc_errors`
- conntrack and ECM connection counts
- pcp pages and free kB by order class
- skbuff_head objects, TCP memory, ath11k in-flight TX
- per-CPU NET_RX and busy jiffies

The phase name comes from a file the operator writes. Stop rules: MemAvailable below the floor three times, or OOM/allocation failure in dmesg. `detail` dumps slab top 15, pagetypeinfo, pcp, NSS pool sysctls, sockstat and softnet.

**Analysis:** `ax23_report.py memtrace CSV [TOL]` classifies the idle-to-idle MemAvailable steps:
- **RETAINED-POOL:** one drop after the first burst, flat afterwards.
- **LEAK-SUSPECT:** falls after every cycle.
- **RECOVERED** or **MIXED** otherwise.

It also prints the first- and last-cycle attribution (unclassified, NSS pool, slab, anon, shmem).

**Load/recovery procedure** (same boot, same clients):
1. `echo idle0 > /tmp/ax23-mem.phase`, then `sample 5 2000 &`, then 5 min idle.
2. Three cycles: `burstN` (fixed 120 s iperf3 per the A/B runbook) then `idleN` (5 min).
3. `detail` after idle0, idle1 and idle3.

Accept "pool" only if `nss_pool_kB` explains most of the first step and later steps stay within ±1 MiB. Tests: `tests/host/test_ax23_memtrace.py` (12 tests).

## 3. NET_RX CPU0 990,420 vs CPU1 28,382

Over the traffic window (dual-AP idle → post-traffic):

| | CPU0 | CPU1 |
|---|---|---|
| NET_RX | +782,933 | +27,004 |
| TASKLET | +234,048 | 0 |
| IRQs | ath11k: every copy-engine, IPQ5018 ring and QCN6122 DP_EXT line that fired (e.g. QCN6122 ce1 +159,924, IPQ5018 ppdu-end +52,559, rxdma2host +46,115). nss_queue0 +473,956, nss_empty_buf_queue +366,945. | nss_queue1 +26,094 |
| Function-call IPIs | +5,647 | +78,410 (consistent with RPS from br-lan via `rps_default_mask`; not separately measured) |

**Why the copy engines are on CPU0 in this run:**
- `nss-irq-affinity` runs from `nss-dwmac-up` after the arm. It pins ce1/ce2/ce3 to CPU1 only if they appear within `poll_until 5 have_ce`.
- In ramtest-2 manual mode the operator loads ath11k about 30 s after the arm, so the wait expired and nothing re-ran.
- On the installed v0.8 image (2026-12-06 snapshot) the copy engines were on CPU1.

This is an artifact of the bring-up order, not of the data path.

**Design note:** the script leaves the ath11k ring interrupts on CPU0 on purpose ("under wifili carry monitor/PPDU housekeeping only"). With `wifi_offload=0` (host-path Wi-Fi, the current default), those rings carry all Wi-Fi data. That assumption only holds for the ON configuration.

**Candidates** (branch `research/dec12-steering-ramtest`, plan template `research/steering-ab/plans/dec12-ramtest-host-wifi.tmpl`, resolved on the router by `tools/ax23-steer-plan.sh` from GIC hwirq numbers so a manual-load numbering cannot misdirect a write). Each is a runtime-only change that `ax23-steer-ab.sh` restores after every phase:
- **C1:** copy engines of both radios to CPU1 (the designed placement).
- **C2:** QCN6122 DP_EXT groups to CPU1.
- **C3:** IPQ5018 data rings to CPU1.
- **C4:** wan RPS to CPU1.

Three repetitions, A/B/A. NSS interrupts are refused. Accept only better goodput and p95 latency on every repetition, with no more softnet drops. **Never** run these during the NSS OFF/ON comparison.

## 4. ramtest-3 R1 review (Sply's integration; nothing here builds it)

R1 is two FITs, OFF and ON, identical except a uci-defaults arm overlay (`AX23-WIFI-NSS-AB-RUNBOOK.md` §2). Findings:
1. **IRQ placement would differ between the FITs and confound CPU and throughput.**
   - An ON FIT that arms at boot loads ath11k inside `nss-dwmac-up`, before `nss-irq-affinity`, so the copy engines go to CPU1.
   - An OFF FIT run with the ramtest-2 manual steps leaves every ath11k interrupt on CPU0 (§3).
   - Either make both FITs auto-start the same path (OFF overlay: `manual_activation=0`, `wifi_offload=0`, `wifi_autoload=1`), or capture `/proc/interrupts` plus every `/proc/irq/*/smp_affinity_list` on both boots and resolve C1 on the OFF boot before measuring.
2. **Build both FITs from one tree with one signing key.**
   - `compare_ramtest_fits.py` on the two dec05 RAM-test FITs (control vs txq) reports a different decompressed kernel Image, `ath11k.ko`, `etc/apk/keys/public-key.pem` and the apk database.
   - Separate builds will not be equivalent.
3. **Memory:** the ON boot needs `ax23-memtrace.sh` with the `nbuf_alloc_errors` and `nss_skb_count` columns (§2). The 16 MiB M2 gate is an idle gate; the pool grows under load.
4. **DHCP:** run `ax23-dhcp-diag.sh watch` on both boots (§1). A DHCP failure on either boot invalidates the comparison for that boot.

**Tools:**
- **`tools/ramtest/compare_ramtest_fits.py OFF.itb ON.itb [--allow GLOB] [--json F]`** checks:
  - the FIT tree (only timestamp, descriptions and kernel data/hash may differ)
  - a byte-identical fdt-1 with the RAM-test marker
  - kernel compression and banner
  - a decompressed Image identical up to the embedded initramfs
  - a file-level diff of the initramfs (zstd/xz/gzip/plain cpio; path, mode, owner, size, SHA-256)

  Only `etc/uci-defaults/*` may differ by default, and the overlay text is printed. Checked on real artifacts: the same FIT twice gives EQUIVALENT; control vs txq gives NOT EQUIVALENT. 7 synthetic tests.
- **`ax23_report.py r1compare OFFDIR ONDIR`** builds one Markdown report from each side's captures:
  - median goodput and p95 loaded latency per condition, with ≥3 valid runs required
  - minimum MemAvailable and maximum unclassified pages
  - CPU0/CPU1 busy % and NET_RX share over the non-idle phases
  - E-snapshot offload verdicts, which by design cannot prove flow ownership
  - stability counters: oops/BUG, WARNING, firmware crash/recovery, OOM/allocation, NSS errors, TX resource errors

  It marks INCOMPLETE when evidence is missing or ON has more critical events than OFF.

## 5. Questions for the testers (not sent)
1. In the failing boots, was the WAN cable connected at power-on? Was the 172.17.0.0/24 DHCP server on a host that was also cabled to a LAN port, or reachable from the LAN segment?
2. Which steps ran before the client timed out: boot only, or after `nss start` / `network restart` / the AP setup?
3. Did a client that timed out recover without a router reboot (replug, or later)?
