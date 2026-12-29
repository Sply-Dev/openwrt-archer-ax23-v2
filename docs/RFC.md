# RFC: Safe Persistent NAND Flashing, A/B Boot Slots, Watchdog, and Recovery (TP-Link Archer AX23 v2 / AX21 v5)

Status: Validated on physical hardware (`v0.6` through `v0.7-4`, OpenWrt Linux `6.18.55`)

Target hardware: TP-Link Archer AX23 v2 (Qualcomm IPQ5018 + QCN6122, 256 MiB RAM, 128 MiB SPI-NAND, Realtek `RTL8367S` family C `0x6367` or `RTL8367S-VB` family D `0x6642` over 2.5G HSGMII).

Sibling models under FCC ID `2BH7FAX53` (such as the Archer AX21 v5) share the same PCB and radio platform, but you must verify your own MTD partition table by name (`cat /proc/mtd`) before writing anything to NAND. Never assume partition numbers (`mtd7`, `mtd11`, `mtd12`) match blindly.

## 1. NAND partition map: safe targets vs. untouchable partitions

### Safe targets used by this procedure
- `rootfs` (`mtd11` on AX23 v2, Slot 0, 428 eraseblocks / ~53.5 MiB): first A/B firmware slot.
- `rootfs_1` (`mtd12` on AX23 v2, Slot 1, 428 eraseblocks / ~53.5 MiB): second A/B firmware slot.
- `0:APPSBLENV` (`mtd7` on AX23 v2, size `0x40000`, erase size `0x20000`): U-Boot environment partition, modified only through `fw_setenv tp_boot_idx <0|1>` (never with raw `dd` or `ubiformat`).

### Untouchable partitions (permanent brick or calibration loss risk)
Never erase or write to any partition outside `rootfs` and `rootfs_1`:
- Bootloader chain (`0:SBL1`, `0:MIBIB`, `0:QSEE`, `0:DEVCFG`, `0:CDT`, `0:APPSBL`): corrupting `0:APPSBL` (U-Boot) or earlier stages destroys U-Boot and the HTTP recovery server, bricking the router.
- Factory RF calibration (`0:ART`): stores calibration data for both radios (IPQ5018 at `0x1000`, QCN6122 at `0x26800`). Erasing this without a backup breaks Wi-Fi permanently.
- Product data (`tp_data`, `mtd13`, UBIFS): stores the factory MAC address (`/tmp/tp_data/default-mac`) and unit data.

The safety boundary is simple:
- Writing only to `rootfs` (`mtd11`) or `rootfs_1` (`mtd12`) and switching `tp_boot_idx` with `fw_setenv` carries zero risk of losing the router, because U-Boot and its HTTP recovery server live in separate partitions that are never touched.
- Writing to any partition outside `rootfs` and `rootfs_1` risks a real brick or irreversible calibration loss.

## 2. Hardware-validated findings

### 2.1 Stock `ubiformat` SIGFPE bug
Confirmed by ARM disassembly of TP-Link's stock `ubiformat` binary (reporting `version 1.5.1`, MD5 `0486cf93982ef7d0476415275a2d52e5`) and reproduced on hardware (`mtd10`): the vendor build computes `img_ebs = args.image_sz / mtd->eb_size` without falling back to `stat()` when `-S` is omitted. Running it without `-S` divides by zero and crashes with `SIGFPE`.

- If you run stock `ubiformat`, you must pass `-S <exact_size_in_bytes>`.
- OpenWrt's upstream `ubiformat` (inside `initramfs-uImage.itb`) does not have this bug, though passing `-S` still works cleanly.

### 2.2 Secure Boot / QFPROM
Three independent checks (`sbl1.bin` signed with a generic test key, `appsbl.bin` MBN header with `sig_size = 0` and `cert_size = 0`, and `do_bootipq` `SCM_SVC_FUSE` disassembly) pointed to Secure Boot being disabled, and physical hardware testing closed this completely: U-Boot boots unsigned OpenWrt FIT images directly from NAND (`mtd11` and `mtd12`), checking only CRC32 and SHA1 hashes.

### 2.3 A/B slot switching (`tp_boot_idx`) and U-Boot fallback limits
U-Boot selects the boot slot using `tp_boot_idx` (`0` = `rootfs`, `1` = `rootfs_1`) stored in `0:APPSBLENV`.

Confirmed by disassembling `do_bootipq` in the router's `appsbl.bin`: if the active slot fails pre-boot validation (bad UBI magic, corrupted FIT header, or hash mismatch), `do_bootipq` flips to the opposite slot in RAM for that power cycle only. There is no `saveenv()` or flash write in the fallback path, and it cannot catch a Linux kernel panic or a userspace network hang after U-Boot jumps to the kernel.

### 2.4 Real `ath11k` RAM footprint on 256 MiB
`ath11k_ahb` allocates DMA rings and pre-posts RX SKBs during kernel probe, even when Wi-Fi is `disabled='1'` in UCI. With our low-memory patches (`fw_mem_mode=2`, `DP_TX_COMP_RING_SIZE_LOWMEM=4096`), `+7 MiB` safe reserved-memory reclaim, and `vm.min_free_kbytes=8192`, physical hardware stays at 62-65 MiB available RAM in steady state with both Wi-Fi 6 radios, LuCI, and SSH active (verified in a 19.5-hour burn-in with 0 OOM kills and 0 leaks).

> Note: For up-to-date side-by-side RAM figures across `v0.7-4` + PR #7 (Mixed-Control, ~65-70 MiB), the wired-only `v0.8-beta` NSS pre-release (~40 MiB), and stock TP-Link `v1.1.2` (~70 MiB on QSDK 11.4), see the [tested versions comparison table in `README.md`](../README.md#tested-versions-ram-and-throughput-comparison).

## 3. Boot watchdog (included since `v0.6`)

All dev pre-releases from `v0.6` onward already include and enable the userspace boot watchdog by default. No manual setup is required.

How it works:
- Files: `/etc/init.d/ax23-boot-watchdog` (`START=15`), `/usr/libexec/ax23-boot-watchdog` (protected from OOM with `oom_score_adj=-1000`), and `/usr/sbin/ax23-confirm-boot`.
- Hybrid confirmation flow:
  1. On any unconfirmed boot (when `/etc/ax23-boot-confirmed` does not exist), the watchdog waits through `GRACE_PERIOD=60s` inside a total `TIMEOUT=300s` (5 minutes) window.
  2. It checks four live health conditions: `br-lan` up (`ubus`/`jsonfilter`), `dropbear` listening on port 22 (`/proc/net/tcp{,6}`), `uhttpd`/LuCI answering on `http://127.0.0.1/` (`uclient-fetch`), and `MemAvailable >= 25600 kB` (25 MiB).
  3. If all four stay healthy for `STABLE_REQUIRED=30s` continuously (or if you run `ax23-confirm-boot` manually over SSH), it writes `/etc/ax23-boot-confirmed` to the overlay and disarms itself for future boots. On hardware, auto-confirmation completes in about 85 seconds.
  4. If the checks do not pass before 300 seconds, it flips `tp_boot_idx` back to the previous slot via `fw_setenv` (guarded with `trap '' TERM HUP INT`) and reboots into the working firmware.
- Known limit: because it runs in userspace, it cannot run if the kernel panics before `/init`. HTTP recovery and UART cover that case.

Useful commands once booted into OpenWrt:
```sh
# Check watchdog status
ax23-confirm-boot --status

# Confirm manually without waiting ~85s (optional)
ax23-confirm-boot

# Re-arm the watchdog before testing a risky config change
ax23-confirm-boot --reset
```

## 4. Recovery plan (three hardware-validated layers)

1. Boot watchdog rollback (userspace): automatically flips `tp_boot_idx` back after 5 minutes if network, SSH, LuCI, or RAM fails.
2. U-Boot A/B fallback (pre-boot): tries the opposite slot on that boot if the active slot has a bad UBI/FIT header or hash.
3. TP-Link HTTP recovery (final safety net, no UART needed):
   - The HTTP recovery server (`uip` + `nm_fwup.c`) lives inside U-Boot (`0:APPSBL`) and is triggered by `check_fw_gpio()` when holding Reset at power-on, before U-Boot checks `tp_boot_idx`, `mtd11`, or `mtd12`.
   - Even if both `mtd11` and `mtd12` are corrupted or panic on boot, HTTP recovery still works as long as `0:APPSBL` and the earlier boot partitions were never touched.
   - No anti-rollback in recovery: `nm_fwup.c` validates only TP-Link's RSA signature and the product string, not the firmware version, so HTTP recovery will flash an older officially-signed stock build over a newer one. `[VERIFIED]` on an India AX23 v2.8 unit (2026-12-29): a unit on stock `1.2.1` was downgraded to stock `1.1.2` through HTTP recovery (the page returned "Successful Upgrade" and it booted `1.1.2 Build 20250814 Rel.14122`). Any version refusal users hit is in the web UI firmware-upgrade page only, not in U-Boot recovery.
   - Hardware-validated steps (tested directly from OpenWrt back to stock `1.1.2`):
     1. Power off the router.
     2. Hold the Reset button (not WPS) and power the router back on while keeping it pressed until all front LEDs turn off and only the WAN LED stays lit in amber/orange.
     3. Release Reset.
     4. Set a static IP on your PC connected to a LAN port in `192.168.0.x` (for example `192.168.0.10/24`). There is no DHCP server in recovery mode.
     5. Open `http://192.168.0.1/` and upload an official TP-Link signed `.bin` firmware image (HTTP recovery verifies TP-Link's RSA signature in software, so it only accepts official stock `.bin` files).
4. UART / TFTP: lets you boot `initramfs-uImage.itb` in RAM without touching NAND and inspect boot logs live.

## 5. Step-by-step installation

Choose one of the two installation paths below depending on how you access the router:
- **Section 5A (UART + TFTP):** recommended if you have serial access, because it boots `initramfs-uImage.itb` in RAM first with upstream OpenWrt tools and live boot logs.
- **Section 5B (Existing stock root shell, no UART):** for installing directly from a root shell on stock firmware `1.1.2` over SSH/LAN.

### 5A. Installation via UART + TFTP (recommended with serial access)

Do not flash NAND manually from the U-Boot prompt with `nand erase` / `nand write`. A single hex offset typo in U-Boot can wipe `0:ART` or `0:APPSBL`, and raw `nand write` does not manage UBI erase counters like `ubiformat`. Booting `initramfs-uImage.itb` in RAM first is faster, safer, and gives you upstream `ubiformat`, `fw_setenv`, `sha256sum`, and SSH (`dropbear`) on `192.168.1.1`.

#### Step 1: Boot `initramfs-uImage.itb` in RAM via TFTP
Download the official TP-Link stock `.bin` to your PC first as your HTTP recovery safety net. Then boot `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb` into RAM over TFTP from U-Boot.

Once OpenWrt reaches the UART root console (`root@OpenWrt:~#`), inspect the hardware, MTD layout, and current active slot:
```sh
# 1. Check partition names and sizes (mandatory on AX21 v5 and sibling units)
cat /proc/mtd

# 2. Verify /etc/fw_env.config points to 0:APPSBLENV (mtd7 on AX23 v2)
cat /etc/fw_env.config
# If missing, create it using your 0:APPSBLENV index:
# echo "/dev/mtd7 0x0 0x40000 0x20000" > /etc/fw_env.config

# 3. Check which slot is currently active (0 = rootfs, 1 = rootfs_1)
fw_printenv tp_boot_idx

# 4. Sanity-check switch, Wi-Fi, and RAM in initramfs
free -m
dmesg | grep -E "rtl8365mb|ath11k|eth0"
```

#### Step 2: Back up critical partitions to your PC
Plug an Ethernet cable from your PC into any LAN port (`192.168.1.1`, DHCP active, `dropbear` SSH already running on port 22 with user `root` and no initial password).

Because `/tmp` lives in RAM (`tmpfs`) on a 256 MiB device, do not pile all dumps and the ~14 MiB `.ubi` image into `/tmp` at the same time. Either stream each partition directly to your PC over SSH (zero `/tmp` usage):
```sh
# Run on your PC (adjust mtd7, mtd9, mtd13 if your cat /proc/mtd differs)
ssh root@192.168.1.1 "cat /dev/mtd7" > backup-appsblenv.bin
ssh root@192.168.1.1 "cat /dev/mtd9" > backup-art.bin
ssh root@192.168.1.1 "cat /dev/mtd13" > backup-tp_data.bin
```

Or dump one partition at a time to `/tmp`, pull it with `scp -O`, and delete it before moving to the next:
```sh
# Router UART console -> PC -> Router UART console (repeat for mtd9 and mtd13)
dd if=/dev/mtd7 of=/tmp/backup-appsblenv.bin
# On PC: scp -O root@192.168.1.1:/tmp/backup-appsblenv.bin .
rm -f /tmp/backup-appsblenv.bin
```
The `-O` flag forces legacy SCP because OpenWrt's `dropbear` does not include an SFTP server. On older Windows systems without `scp`, use WinSCP (select protocol **SCP**, not SFTP) or PuTTY's `pscp -scp`.

#### Step 3: Copy `squashfs-factory.ubi` to `/tmp/` on the router
Do not transfer a ~14 MiB image over the 115200 baud serial line (it would take 20+ minutes). Transfer it over LAN instead:

Option 1 (SCP from your PC, fastest):
```sh
scp -O openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi root@192.168.1.1:/tmp/
```

Option 2 (no SSH needed, directly from the UART console):
On your PC, run `python3 -m http.server 8000` inside the folder containing the `.ubi` file, then on the router UART console run:
```sh
uclient-fetch -O /tmp/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi \
  http://<PC_LAN_IP>:8000/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi
```

#### Step 4: Flash the inactive slot with `ubiformat`
Always flash the **inactive** slot so the stock firmware stays intact in the other slot:
- If `fw_printenv tp_boot_idx` returned `1`, the inactive slot is `rootfs` (`mtd11` on AX23 v2) and `NEXT_SLOT="0"`.
- If `fw_printenv tp_boot_idx` returned `0`, the inactive slot is `rootfs_1` (`mtd12` on AX23 v2) and `NEXT_SLOT="1"`.

On the router UART console:
```sh
IMG="/tmp/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi"

# Verify image SHA-256 against the release notes
sha256sum "$IMG"

# Set target to your INACTIVE slot from YOUR cat /proc/mtd output (do not copy mtd11 blindly!)
MTD_TARGET="/dev/mtd11"   # AX23 v2 example only (rootfs when tp_boot_idx=1)
NEXT_SLOT="0"             # 0 for rootfs, 1 for rootfs_1
IMG_SIZE=$(wc -c < "$IMG")

echo "Flashing $IMG ($IMG_SIZE bytes) to $MTD_TARGET (next slot: $NEXT_SLOT)"
ubiformat "$MTD_TARGET" -y -f "$IMG" -S "$IMG_SIZE"
```

Optional readback verification before switching slots (delete the `.ubi` in `/tmp` first to free RAM, or stream straight to your PC):
```sh
rm -f "$IMG"
dd if="$MTD_TARGET" of=/tmp/readback.ubi bs=131072 count=110
```
Copy `/tmp/readback.ubi` to your PC (`scp -O root@192.168.1.1:/tmp/readback.ubi .`), delete `/tmp/readback.ubi`, and compare the SHA-256 of `vol-kernel.ubifs` and `vol-rootfs.ubifs` extracted via `ubireader_extract_images` against the original `.ubi`. Raw `dd` hashes will differ because of UBI EC/VID headers, which is expected.

#### Step 5: Switch `tp_boot_idx` and reboot
```sh
fw_setenv tp_boot_idx "$NEXT_SLOT"
fw_printenv tp_boot_idx   # double-check before rebooting
reboot
```
Watch the first NAND boot on UART. After ~85 seconds, verify the watchdog auto-confirmed the boot:
```sh
ax23-confirm-boot --status
```
Expected output: `Status: CONFIRMED (auto-confirmed at ... (elapsed=85s))`.

### 5B. Installation from an existing stock root shell (no UART)

This path installs OpenWrt directly from a root shell running on stock firmware `1.1.2` (for example, an SSH session on port `2222`).

`[VERIFIED]` This path was validated end to end with no UART on an India AX23 v2.8 unit (2026-12-29): stock `1.2.1` downgraded to `1.1.2` through HTTP recovery (Section 4), then the steps below entirely over SSH/LAN (`ubiformat` the inactive slot, `fw_setenv tp_boot_idx`, reboot into OpenWrt). Two notes for this path:

- **Tool PATH on stock `1.1.2`:** if you run the commands below over a non-interactive SSH (`ssh host 'command'`) rather than an interactive login shell, the `PATH` is only `/usr/bin:/bin`, while the flash tools (`fw_printenv`, `fw_setenv`, `ubiformat`, `ubidetach`/`ubiattach`) live in `/usr/sbin` (also `/rom/usr/sbin`), so they read as "not found". Call them by full path or run `export PATH=/usr/sbin:/sbin:$PATH` first.
- **`fw_env.config`:** present and correct on stock `1.1.2` out of the box (a 2-copy redundant env on `0:APPSBLENV`), so `fw_setenv tp_boot_idx` works with no manual setup.

#### Prerequisites (prepare everything on your PC first)

1. **Active root shell on stock firmware:** you must already have root shell access on the router (the examples below assume SSH on port `2222` at `192.168.0.1` using `~/.ssh/id_ecdsa_ax23`; adjust port, key path, and IP if yours differ).
2. **OpenWrt factory `.ubi` image:** download `openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi` directly from the repository's GitHub Pre-releases page, and keep its published SHA-256 checksum handy.
3. **`ssh` and `scp` on your PC (Linux, macOS, or Windows):** check whether OpenSSH is installed by running `ssh -h` in a terminal or PowerShell (if it prints usage help, `ssh` and `scp` are ready). If it is missing:
   - **Windows:** OpenSSH Client is included on most Windows 10/11 installs; if missing, install it with `winget install Microsoft.OpenSSH.Client` (or enable *OpenSSH Client* under Windows Optional Features).
   - **Linux:** install your distribution's OpenSSH client package (for example `openssh-client` on Debian/Ubuntu, `openssh-clients` on Fedora, or `openssh` on Arch).
   - **macOS:** `ssh` and `scp` come pre-installed.
4. **Official TP-Link stock `1.1.2` `.bin` backup:** download the official TP-Link stock `1.1.2` firmware `.bin` directly from TP-Link to your PC before flashing anything, so you have it ready for TP-Link HTTP recovery (Section 4) if anything goes wrong.
5. **Ethernet cable:** required to connect your PC to a LAN port on the router. Even if you run the stock-shell steps over Wi-Fi, OpenWrt boots with Wi-Fi disabled by default (wired LAN only on `192.168.1.1`), and TP-Link HTTP recovery also requires a wired LAN connection.

#### Step 1: Connect over SSH and inspect the flash layout and active slot

Connect to the router's stock root shell from your PC:
```sh
ssh -p 2222 -i ~/.ssh/id_ecdsa_ax23 root@192.168.0.1
```

Inside the router shell, verify the partition table, U-Boot environment config, and current active slot:
```sh
# 1. Check partition names and sizes (never assume partition numbers blindly)
cat /proc/mtd

# 2. Verify /etc/fw_env.config points to 0:APPSBLENV (mtd7 on AX23 v2)
cat /etc/fw_env.config
# If missing, create it using your 0:APPSBLENV index:
# echo "/dev/mtd7 0x0 0x40000 0x20000" > /etc/fw_env.config

# 3. Check which slot is currently active (0 = rootfs, 1 = rootfs_1)
fw_printenv tp_boot_idx
```

#### Step 2: Back up critical partitions to your PC

Back up `0:APPSBLENV`, `0:ART`, and `tp_data` before writing anything to NAND. Because `/tmp` lives in RAM (`tmpfs`) on a 256 MiB device, do not pile all dumps and the ~14 MiB `.ubi` image into `/tmp` at the same time.

On **Linux or macOS**, you can stream each partition directly to your PC over SSH (zero `/tmp` usage):
```sh
# Run on your PC (adjust mtd7, mtd9, mtd13 if your cat /proc/mtd differs)
ssh -p 2222 -i ~/.ssh/id_ecdsa_ax23 root@192.168.0.1 "cat /dev/mtd7" > backup-appsblenv.bin
ssh -p 2222 -i ~/.ssh/id_ecdsa_ax23 root@192.168.0.1 "cat /dev/mtd9" > backup-art.bin
ssh -p 2222 -i ~/.ssh/id_ecdsa_ax23 root@192.168.0.1 "cat /dev/mtd13" > backup-tp_data.bin
```

On **Windows** (or if you prefer `scp` on any OS), dump one partition at a time to `/tmp`, pull it with `scp -O`, and delete it before moving to the next. Do not use `>` redirection in Windows PowerShell 5.1 for binary SSH streams, as it can corrupt the output encoding:
```sh
# On the router (repeat one by one for mtd7, mtd9, and mtd13)
dd if=/dev/mtd7 of=/tmp/backup-appsblenv.bin
```
```sh
# On your PC (note uppercase -P for scp port, and -O for legacy SCP with Dropbear)
scp -O -P 2222 -i ~/.ssh/id_ecdsa_ax23 root@192.168.0.1:/tmp/backup-appsblenv.bin .
```
```sh
# Back on the router, free /tmp before dumping the next partition
rm -f /tmp/backup-appsblenv.bin
```

#### Step 3: Copy `squashfs-factory.ubi` to `/tmp/` on the router

Option 1 (`scp` from your PC, fastest):
```sh
scp -O -P 2222 -i ~/.ssh/id_ecdsa_ax23 \
  openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi \
  root@192.168.0.1:/tmp/
```

Option 2 (local HTTP server on your PC, using `wget` or `curl` on stock `1.1.2`, which does not include `uclient-fetch`):
On your PC, run `python3 -m http.server 8000` inside the folder containing the `.ubi` file, then on the router run:
```sh
wget -O /tmp/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi \
  http://<PC_LAN_IP>:8000/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi
```

#### Step 4: Verify SHA-256 and flash the inactive slot with `ubiformat`

Always flash the **inactive** slot so the stock firmware stays intact in the other slot:
- If `fw_printenv tp_boot_idx` returned `0`, the inactive slot is `rootfs_1` (`mtd12` on AX23 v2) and `NEXT_SLOT="1"`.
- If `fw_printenv tp_boot_idx` returned `1`, the inactive slot is `rootfs` (`mtd11` on AX23 v2) and `NEXT_SLOT="0"`.

On the router:
```sh
IMG="/tmp/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-factory.ubi"

# Verify image SHA-256 against the release notes before writing
sha256sum "$IMG"

# Set target to your INACTIVE slot from YOUR cat /proc/mtd output (do not copy blindly!)
MTD_TARGET="/dev/mtd12"   # AX23 v2 example when tp_boot_idx=0 (inactive = rootfs_1)
NEXT_SLOT="1"             # 1 for rootfs_1, 0 for rootfs
IMG_SIZE=$(wc -c < "$IMG")

echo "Flashing $IMG ($IMG_SIZE bytes) to $MTD_TARGET (next slot: $NEXT_SLOT)"
ubiformat "$MTD_TARGET" -y -f "$IMG" -S "$IMG_SIZE"
```

`-S "$IMG_SIZE"` is **strictly mandatory** on stock `ubiformat` (omitting it triggers the vendor `SIGFPE` bug documented in Section 2.1).

If you want to do an optional readback verification before switching slots, follow the same `dd` readback procedure shown in Section 5A Step 4 (deleting `"$IMG"` first to free `/tmp` and copying `/tmp/readback.ubi` with `scp -O -P 2222 -i ~/.ssh/id_ecdsa_ax23`).

#### Step 5: Switch `tp_boot_idx`, reboot, and verify OpenWrt

```sh
fw_setenv tp_boot_idx "$NEXT_SLOT"
fw_printenv tp_boot_idx   # double-check before rebooting
reboot
```

Connect your PC to any LAN port on the router with an Ethernet cable (OpenWrt serves DHCP on `192.168.1.0/24` with Wi-Fi disabled by default). After about 85 seconds, connect over SSH to OpenWrt (`root@192.168.1.1`, port `22`, no initial password) and verify the boot watchdog auto-confirmed the boot:
```sh
ssh root@192.168.1.1
ax23-confirm-boot --status
```

Expected output: `Status: CONFIRMED (auto-confirmed at ... (elapsed=85s))`. Then run the post-install checks in Section 7.

## 6. Future upgrades (native A/B `sysupgrade`, `v0.7` and newer)

The boot watchdog has been included since `v0.6`, but native A/B `sysupgrade` support (`/lib/upgrade/platform.sh`, following `mercusys,mr80x-v2`) was added in **`v0.7`**.

- If you are running `v0.6`, do not run `sysupgrade`. Upgrade to `v0.7+` by flashing the inactive slot with `ubiformat`.
- From `v0.7` onward, `sysupgrade` works natively (validated on hardware across `v0.7` -> `v0.7-1` -> `v0.7-2` -> `v0.7-3` -> `v0.7-4` with `Keep settings`). It writes to the inactive slot, preserves the current slot as fallback, and only updates `tp_boot_idx` after flashing succeeds.

Via LuCI (`System -> Backup / Flash Firmware`) or CLI:
```sh
sha256sum /tmp/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin
sysupgrade /tmp/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin
```

## 7. Post-install verification checklist

Run these commands after your first persistent NAND boot to confirm everything is healthy:
```sh
ubus call system board
ax23-confirm-boot --status
fw_printenv tp_boot_idx
free -m
dmesg | grep -E "rtl8365mb|ath11k|eth0|ledtrig"
```

Also check the five front-panel LEDs visually: Power, WAN (3 states: off without cable, amber without IP, green when WAN is up), LAN (`ledtrig-network`, on only when a LAN port has link), 2.4 GHz, and 5 GHz.
