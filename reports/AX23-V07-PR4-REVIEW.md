# v0.7 review build and operation (historical PR #4 snapshot)

> **Historical note:** This document is the pre-hardware review snapshot from PR #4 (`@john35413`), kept here for reference. For current hardware-validated defaults, persistent NAND installation, and test results (`v0.7-4`+), see [`README.md`](../README.md), [`docs/RFC.md`](../docs/RFC.md), and [`docs/TESTING.md`](../docs/TESTING.md).

Apply this branch to a disposable Linux build checkout using the pinned core, validation feed revisions and profile in [the source manifest](AX23-V07-SOURCE-MANIFEST.md). Use the same feed pins and profile for the unmodified port comparison. The profile selects the full default LuCI collection, rpcd, uhttpd and dropbear. Additional services from the November 28 image are unknown.

```sh
port="$(pwd -P)"   # run from the AX23 port checkout on a Linux filesystem
scratch="$(mktemp -d)"
git clone https://github.com/openwrt/openwrt.git "$scratch/openwrt"
git -C "$scratch/openwrt" checkout --detach 98b1185d039344553aaf8270d0661cfad4f0a54d
bash "$port/tools/prepare-openwrt.sh" "$port" "$scratch/openwrt"
cd "$scratch/openwrt"
cp "$port/configs/v07-feeds.conf" feeds.conf
./scripts/feeds update luci
./scripts/feeds install luci
cp "$port/configs/v07-validation.diffconfig" .config
make defconfig
grep -E '^CONFIG_PACKAGE_(ax23-radio|luci|uhttpd|rpcd|dropbear)=y' .config
make -j4 target/linux/compile V=s
make -j4 package/kernel/mac80211/compile V=s
make -j4 package/ax23-radio/compile V=s
```

For baseline validation check out Sply's recorded commit separately and pass that checkout as the first argument to the same preparation script. Run all regression checks below in each prepared tree. The preparation script handles published context whitespace and the malformed empty `.keep` record in upstream patch 0015 without changing functional hunks. The new package is copied before configuration and selected only by the AX23 profile. For manual port integration copy the package directory into OpenWrt's `package/` and apply 0018 after 0015–0017.

```sh
python3 -B -m unittest discover -s "$port/tests/host" -p 'test_*.py'
set -- build_dir/target-aarch64_cortex-a53_musl/linux-qualcommax_ipq50xx
dp="$1/mac80211-regular/backports-7.2/drivers/net/wireless/ath/ath11k/dp.c"
mpd="$1/linux-6.18.55/drivers/remoteproc/qcom_q6v5_mpd.c"
python3 -B "$port/tests/host/check_ath11k_ring_alloc.py" "$dp"
python3 -B "$port/tests/host/check_ath11k_cleanup.py" "$dp"
python3 -B "$port/tests/host/check_mpd_recovery.py" "$mpd"
```

The host tests need Python, a C compiler, BusyBox, hexdump and flock. An authorized tester with both private board-file inputs can place them according to [the upstream build guide](../docs/BUILD.md#supplying-local-board-2bin-files-for-ipq-wifi-tplink_archer-ax23-v2-patch-0015) and build with `make -j4 V=s`. Inspect the rootfs for both expected paths and absence of the missing-data marker, then record its manifest and checksums locally. Only the initramfs ITB is in scope for the approved RAM-only validation. Keep the resulting board-specific images private.

## Defaults and rollback

- Wi-Fi LEDs use the board's OF aliases for the enabled IPQ5018 and QCN6122 nodes and match each wireless interface through its wiphy's parent OF node. Pinned ath11k never creates a throughput trigger, so the service uses the kernel netdev trigger for link, RX and TX. Each LED represents one interface per band. APs take precedence over stations and mesh, and ties use interface name. The service honors explicit system LED entries and global LEDs-off. The power, WAN, LAN, amber and WPS definitions and all pin/active-state settings retain their upstream semantics. No resident worker is required.
- IRQ tuning ships off. Following owner approval and inside a confirmed volatile RAM overlay, set `ax23_radio.tuning.irq_enabled=1` and `ax23_radio.tuning.irq_cpu=1` using UCI. Use `/etc/init.d/ax23-radio reload` to apply. UCI changes in an authorized RAM-only session may be committed to the RAM overlay for service restarts. Use the image's default settings for the reboot control and a private RAM image config override when the enabled reboot case is required. No persistent router writes are part of this plan.
- The allowlist is derived from live QCN6122 flat SPI cells, matched to a GIC sysfs IRQ with exactly one `DP_EXT_IRQ` action. CE, shared action lists, other GIC IDs and IRQs with configured hints or a nondefault requested mask are excluded. CPUs must be online and there must be at least two. Linux retains final authority over managed, nonbalancing and rejected affinity writes. A boot and wiphy/net hotplug pass covers late registration/reprobe without polling. The service saves prior values under `/var/run/ax23-radio/`, removes obsolete identities and avoids restoring over a changed mask. Use `/etc/init.d/ax23-radio stop` for immediate rollback and set `irq_enabled=0` for the next start. Verify requested and effective affinity via procfs. Boot the known-good RAM image to roll back the DTS and package together. The source branch is additive and can also be reverted in Git.
- `ax23-status` reports the existing packet-steering mode, flowtable settings, service enablement, memory/pressure and DP/softirq counters. It issues UCI reads only. The project did not recover Sply's actual later values. On RAM test setups, use OpenWrt's own network and firewall controls. Set `network.@globals[0].packet_steering=1` for default steering and `firewall.@defaults[0].flow_offloading=1` plus `flow_offloading_hw=0` for a software-only trial. Save each prior value, including absent values. Apply from a wired console with `/etc/init.d/packet_steering reload` and `/etc/init.d/firewall reload` after committing in the RAM overlay. Restore the exact original values or delete options previously absent, then repeat the same reloads. Mode 2 includes all CPUs, while mode 1 uses the generic steering policy. Do not co-enable speculative hardware flow offload or lower conntrack limits. Read the queue masks and fw4 flowtable for actual effect. [Hardware matrix](AX23-V07-HARDWARE-TEST-PLAN.md)

## Memory audit

| Surface | Classification and action | Measurement or rollback |
|---|---|---|
| Default LuCI and SSH, package graph, possible add-ons | **SAFE** to use the minimal named build profile for reproducible tests. No optional services are introduced by this profile; full LuCI, uhttpd, rpcd, dropbear and all normal router defaults are selected. Installed add-ons on the reported image are unknown. | Diff expanded config and package manifest against a matched baseline. Keep packages with known dependencies or active users. Return to the upstream profile with its exact feeds when it becomes available. |
| LED/IRQ helper | **SAFE** defaults use BusyBox, shell, flock, the existing iw package and kernel interfaces with no persistent process. IRQ tuning itself is **EXPERIMENTAL**. | Record transient memory and process state before and after event bursts, plus actual CPU split. Stop the service to restore affinity. |
| Core config/modules | **UNSAFE** to drop watchdog, thermal, crypto, MTD/NAND/UBI, Ethernet/DSA, Wi-Fi, MPD, firewall/security or recovery support. The pinned target and module selections are preserved. | Compare kernel config and package list; monitor logs, management, dual-band and switch after boot. |
| ath11k and Q6 | **UNSAFE** to shrink more rings, change mode 2, coherent DMA pools/firmware reservations or alter remoteproc behavior without stress results. | Paired ring/DP counters, alloc failures, DMA/fragmentation logs, reload and recovery. Existing ring/cleanup regression tests stay in place. |
| Slab, vmalloc, reclaim and page reserve | **EXPERIMENTAL** to change VM tunables. OpenWrt's early sysctl selects `vm.min_free_kbytes` by MemTotal. Keep it and the existing DT memory layout. | Measure PSI, free reserve, alloc stalls, slab reclaim, vmalloc and under-load minimum. Record and restore existing knobs in any later approved transient experiment. |
| Network buffers, conntrack, RPS and XPS | **EXPERIMENTAL**. RPS/XPS are managed by OpenWrt packet steering. Leave queue depth, flow-table count, skb settings and conntrack limits unchanged. | Read live counts/masks, workload softirq deltas, RAM and NAT/bridge/PPPoE/SQM behavior. Restore UCI per the section above. |
| Logging and background services | **EXPERIMENTAL**. No RAM change is justified without an installed process inventory; retain kernel and logd rings for bring-up. A smaller logd buffer could save at most the configured size difference at the expense of crash evidence. | Compare `log_size`/buffer size, logd RSS/PSS, log coverage and each disabled service's observable benefit before proposing persistent defaults. |

RAM savings and performance changes are unmeasured on hardware. The sole memory-related implementation decision is to avoid optional additions to the validation profile and use an on-demand diagnostic and a daemon-free event handler. No package has been removed from Sply's baseline.
