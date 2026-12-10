# Archer AX23 v2 public v0.6 vs. standalone

> [!NOTE]
> Historical comparison snapshot from PR #4 (v0.6 era, authored by @john35413). For current hardware-validated baselines on `main` and the `nss` branch, see [`README.md`](../README.md) and [`docs/TESTING.md`](../docs/TESTING.md).

## Baselines and evidence

Sply's public `main` and `v0.6-test` both resolve to `d9edf31c56781230c7852895f6c2a3e552e5402b`. PR #3 merged PR #2's selected logic and credited the contributors. The standalone comparison uses `dev` at `ed48a543af56d2495575983d1f14d6606550b4c3`. The source manifest records the other refs, kernel, backports and available release assets. The upstream inventory documents original authors and testing claims. [PR #2](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/pull/2) · [PR #3](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/pull/3) · [Contribution inventory](../docs/CONTRIBUTION-INVENTORY.md) · [Build inputs](AX23-V07-SOURCE-MANIFEST.md)

The maintainer's November 28 report describes persistent mtd11/Slot 0 NAND boot with factory fallback retained, both bands active, 5 GHz HE80, factory MACs, a 26 dBm software-reported TX setting, LuCI and SSH with about 30–34 MiB MemAvailable, and three reloads with no observed leak. It reports roughly 250 Mbps before tuning and 480/230 Mbps download/upload after, with about 10/20 ms unloaded/loaded latency. The exact firmware, observed interrupt action list, individual affinity assignments, packet-steering mode, nftables ruleset, client topology, load protocol, repeatability and RF measurement are unavailable. The public November 24 release is a different evidence point. [Release notes and assets](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/releases/tag/v0.6-test)

## Patch-by-patch comparison

The identifiers in the first column are the standalone `patches/openwrt/` series. The second column refers to Sply's `patches/`. The normalized inner additions/removals for the six ath11k DP patches match across the two trees. Local tests use the prepared source. The published port also supplies the board DTS, device Makefile snippet, preinit read-only TP-Data mount, LAN/WAN and label MAC defaults, and 777-01–10 DSA switch support.

| Standalone | Sply | Source difference and disposition |
|---|---|---|
| 0001 | 0014 | Same caldata helper guard. A missing argument now resolves to the active firmware output path. AX23 bypasses the regdomain clearing call separately. |
| 0002 | 0007 | Same firmware memory mode 2 reduced RX ring profile. Other memory modes keep the upstream sizes. |
| 0003 | 0015 | Same local package and image selection; installs both board files or a missing-data marker. Packaging supplies the files the driver requests before radio start. |
| 0004 | DTS | Standalone swaps two fixed trigger guesses. Sply retained its original guesses. Pinned ath11k has no throughput trigger registration, so v0.7 binds a live interface per radio with the kernel netdev trigger. |
| 0005 | — | Standalone refuses board sysupgrade for its RAM-only lineage. Public release recovery assumptions and exact November installation source differ or are unavailable. |
| 0006 | — | PSGMII mode-select fix for different PCS resources. |
| 0007 | — | USXGMII rate-change fix is for a different PHY/trunk mode. |
| 0008 | — | PCS macro/callback cleanup. Outside validated AX23 switch and Wi-Fi scope. |
| 0009 | 0006 | Both preconfigure UNIPHY at GMAC probe before link open. Sply's variant delays the PCS conversion until after its argument check. Keep the reported-working v0.5 configuration. |
| 0010 | 0016 | Same hostapd ucode guard against a second wiphy's world `00` report overriding an explicit country. The local lawful country selection and hardware limits still apply. |
| 0011 | 0017 | Same `0:APPSBLENV` mapping. Useful for read-only inspection; environment-write tools are outside validation scope. |
| 0012 | 0008 | Same TX completion size 2048 in mode 2 with runtime wrap and `size - 2` IDR bound. |
| 0013 | — | General ath11k/ath12k capability-stride backport; independent of the missing BDF. |
| 0014 | — | 27 newer mac80211/cfg80211/ath11k fixes. Deferred as a separate backport and regression set. |
| 0015 | — | Standalone read-only partition flags were designed for its preboot test. Preserve Sply's partition table. |
| 0016 | — | Inline-coredump change is in `qcom_q6v5_wcss_sec.c`; this device uses the MPD driver. |
| 0017 | — | Single/dual/sequential radio debug boot profiles were unnecessary for the dual-band integration. |
| 0018 | 0009 | Same reference mode 2 values, including 1024 RXDMA buffers and corresponding error destination size. |
| 0019 | 0010 | Same error-path cleanup for the requested descriptor bank rather than a different bank. |
| 0020 | — | Standalone suppresses implicit UBI attach. Excluded from the Sply source to avoid changing its existing boot path. |
| 0021 | — | Reporting companion to the standalone diagnostic profile in 0017. |
| 0022 | 0011 | Same unwind of idle ring and TX-status FIFOs when DP initialization fails mid-way. |
| 0023 | 0001 | Sply folded the preservation directly into its ART caldata cases. The offsets and factory-derived MAC handling are retained; those cases bypass regdomain rewriting. |
| 0024 | — | Separate CMN clock workaround. Leave the working switch/clock path in its pinned state. |
| 0025 | — | Longer RTL8367 chip/SerDes waits. Preserve Sply's reset/timing on the exact hardware. |
| 0026 | 0012 | Same recovery architecture with a material reference-ownership fix and S9 described below. |
| 0027 | 0013 | Same exact coherent ring byte size and explicit alignment guard, avoiding padded allocations that can jump a page order. |

## What resolved Wi-Fi

The rootfs lacked both `board-2.bin` files. Sply's 0015 selects the package in `DEVICE_PACKAGES`. The package populates `ath11k/IPQ5018/hw1.0/` and `ath11k/QCN6122/hw1.0/` only when the corresponding local files are supplied. The loader in Linux 6.18.55 can return `-ENOMEM` when the sysfs request completes without paged file data. The QMI message therefore could appear with adequate RAM. This is the diagnosed failure path for the old images, supported by the missing rootfs entries and the maintainer's successful run after supplying the files. A new `-12` still requires inspection of its own execution path. [Baseline build and board-file requirements](../docs/BUILD.md) · [Linux firmware fallback](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/tree/drivers/base/firmware_loader/fallback.c?h=v6.18.55)

Prepared backports 7.2 `core.c` formats the AHB selectors in decimal. The chip-ID-0 strings are `bus=ahb,qmi-chip-id=0,qmi-board-id=36,variant=TP-Link-Archer-AX23-v2` for IPQ5018 and the same form with `96` for QCN6122, with a separate `255` selector per device where QMI falls back to `0xff`. Core also tries fallback forms before API-1 `board.bin`. The API-2 file starts with NUL-terminated `QCA-ATH11K-BOARD` aligned to four bytes. Each selector gets its own outer BOARD TLV with nested NAME and DATA. The lengths in the little-endian TLV headers describe the unpadded data and the parser advances over four-byte-aligned spans. NAME must equal `strlen(boardname)`; counting padding or a NUL in NAME breaks the match. The exact IDs correspond to OEM `b24` and `b60` and the pinned QMI formatting path. The present work inspected source and did not process the owner's per-device blobs or independently match the reported runtime image. [Sply's test record](../docs/TESTING.md) · [Sply's BDF extraction record](../docs/FIRMWARE-EXTRACTION-METHOD.md)

Sply's 0001 extracts the unit's `0:ART` slices at `0x1000` and `0x26800`; factory values are kept apart from the existing runtime label-MAC patch and MAC flag. Sply documented that candidate fields previously rewritten were not regulatory fields for the inspected hardware. Keep board data and calibration private and use the target unit's own inputs. The required board package and firmware mode 2 solve different issues. Reduced rings, exact DMA sizes and failure-path cleanup mitigate pressure and leaks after required firmware inputs are available.

## Q6 reference ownership

Standalone 0026 cleared `rpd_held` before calling `rproc_shutdown()`. If shutdown failed while retaining the power reference, a later load could acquire a second reference. Sply's 0012 clears the flag only after success and gates new acquisition on the root not being in `RPROC_CRASHED`. In the pinned Linux 6.18.55 core, `rproc_boot()` increments power and returns success early if the result exceeds one. The early return cannot establish that hardware restarted.

There is a source discrepancy in the imported explanatory comment and inherited model. Linux 6.18.55 explicitly admits `RPROC_CRASHED` in `rproc_shutdown()`. It drops a reference when another holder remains, and restores power if final stop fails. Lock acquisition may also fail before the decrement. S9 still covers the rejected shutdown and retained-reference path. Added host scenario S10 covers decrement of a crashed shared root, refusal to reacquire before recovery, then recovery and balanced final release. The runtime Q6 patch is unchanged. Which branch ran on the reported NAND image and whether all recovery orderings succeed under real firmware timing remain hardware questions. [Linux 6.18.55 remoteproc core](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/tree/drivers/remoteproc/remoteproc_core.c?h=v6.18.55) · [Host model](../tests/host/check_mpd_recovery.py)
