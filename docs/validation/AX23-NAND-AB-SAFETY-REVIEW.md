# AX23 v2 NAND A/B sysupgrade safety review (Dec 15)

**Scope:** `platform_do_upgrade` for `tplink,archer-ax23-v2` (shared with `mercusys,mr80x-v2`) and the generic `nand.sh` tar writer.

**Source:** the exact scripts installed in the accepted ON-3b FIT, which are OpenWrt `98b1185` + `patches/0021`. They are vendored as `tests/fixtures/sysupgrade` with `SHA256SUMS`. `git apply -R 0021` succeeds on the vendored `platform.sh`, and its blob is `72e263d`, 0021's post-image.

**Evidence levels:** SOURCE VERIFIED and HOST TESTED only. Nothing here ran on a device.

## Findings

| # | Reported (Sply 7739189626) | Result | Impact |
|---|---|---|---|
| 1 | `platform.sh:237` looks up `"0:bootconfig"` | **SOURCE VERIFIED.** The DTS label is `0:BOOTCONFIG`, and `find_mtd_index` greps `/proc/mtd` case-sensitively, so the primaryboot check never runs. | Lost safety check (warning only); no write |
| 2 | `:246-249` falls back to slot 0 when `fw_printenv` fails | **SOURCE VERIFIED, HOST TESTED.** With slot 1 running and the environment unreadable, the unpatched script writes `rootfs_1`, the **running slot** (`test_missing_environment_on_slot1_never_writes_slot1`). | Destructive |
| 3 | Fallback overwrites the active slot | As #2. A missing or garbled `tp_boot_idx` value (`""`, `2`, `x`, …) does the same. | Destructive |
| 4 | `nand.sh:356-377` ignores `ubiupdatevol` status | **SOURCE VERIFIED, HOST TESTED.** `nand_upgrade_tar` returns 0 after a failed kernel or rootfs write, and the slot is then selected. The same applies to `nandwrite`, `mtd write` and `flash_erase`. | New slot boots a broken image |
| 5 | `:264` sets `tp_boot_idx` before `nand_do_restore_config` | **SOURCE VERIFIED, HOST TESTED.** A failed settings restore still leaves the new slot selected. | New slot boots without the kept settings |
| 6 | (new) `nand_do_flash_file` resets `CI_UBIPART=rootfs` when the target MTD is missing | **SOURCE VERIFIED, HOST TESTED** (`test_missing_target_mtd`). The write is redirected to `rootfs`, which can be the running slot. | Destructive |
| 7 | (new) `UPGRADE_OPT_USE_CURR_PART` writes the running slot on purpose | **SOURCE VERIFIED.** It is now refused for this board. | Destructive by option |

Items 1–3 and 7 sit in the pinned OpenWrt `mercusys,mr80x-v2` branch that 0021 reuses. Item 4 is generic `nand.sh` code.

## Corrections

- **`patches/0029`** (platform branch only):
  - **Active slot from agreeing evidence.** `tplink_ab_slots` requires all three:
    - `tp_boot_idx` reads back exactly `0` or `1`.
    - Exactly that slot's MTD (`rootfs` / `rootfs_1`), and only that one, is attached to UBI.
    - When `/proc/cmdline` names `root=/dev/ubiblockN_…`, ubiN is that slot's UBI device.
    - Anything else aborts **before any write**. The attached slot is the kernel's own record of what it booted. TP-Link loaders put `ubi.mtd=<slot>` on the command line, as the AX55 branch of the same file relies on. The RAM-boot logs on hand carry no `ubi.mtd`, so the attach state is the check, not the command line.
  - **Target and refusals.** The target is the other slot and is validated through `find_mtd_index`. `UPGRADE_OPT_USE_CURR_PART` is refused.
  - **Bootconfig.** Each board is looked up by its real name: `0:BOOTCONFIG` on AX23 v2 (fixed DTS labels), `0:bootconfig` on MR80X v2 (`qcom,smem-part`; the kernel parser lower-cases names). A valid bootconfig with `primaryboot=1` aborts. An invalid or unreadable bootconfig only warns, as before, because the stock AX23 bootconfig layout is not verified.
  - **Order:**
    1. Write the target.
    2. Save the kept settings into the target's `rootfs_data`.
    3. `sync`.
    4. `fw_setenv tp_boot_idx`, then read it back.
    5. Reboot.
    - Any failure calls `nand_do_upgrade_failed` and reboots with the selector unchanged.
- **`patches/0030`** (`nand.sh`): `nand_upgrade_tar` returns 1 when `ubiupdatevol`, `nandwrite`, `mtd write` or `flash_erase` fails. A pipeline's status is the writer's, and `ubiupdatevol -s` fails on short input, so truncated streams are caught.

## Flash safety state machine

```
IDENTIFY --(3 indicators agree; bootconfig not primaryboot=1; target MTD present)--> PREPARE
IDENTIFY --(anything else)-------------------------------------------------------> ABORT (no write)
PREPARE  remove OEM volumes on target only --> WRITE kernel+rootfs volumes on target
WRITE    --(any writer non-zero / short input)--> FAIL (selector unchanged; running slot intact)
WRITE    --ok--> SAVE-SETTINGS (target rootfs_data) --fail--> FAIL
SAVE     --ok--> sync --> SELECT (fw_setenv tp_boot_idx) --fail or readback differs--> FAIL
SELECT   --ok--> REBOOT into target
FAIL / ABORT --> reboot into the unchanged running slot
```

## What this does not guarantee

- **Not atomic.** A power loss during WRITE or SAVE leaves a half-written inactive slot, with the selector still on the running slot. That is safe.
- **The `fw_setenv` write is the single critical moment.** Whether a torn environment write leaves U-Boot with a usable `tp_boot_idx` depends on the AX23 `fw_env.config` (one copy, no redundancy, per patch 0017) and on U-Boot's default environment. That is **not verified**.
- **No boot counter.** Stock U-Boot falls back only when loading fails (`RFC.md`). A new slot that boots and then fails needs the userspace rollback watchdog.

## Tests (HOST TESTED)

- `tests/host/test_ax23_ab_sysupgrade.py`: 25 tests (29 cases with subtests), run under BusyBox ash against a simulated `/proc/mtd`, `/sys/class/ubi`, U-Boot environment and `0:BOOTCONFIG`. Every device command is a mock, so nothing touches a real device.
- **Coverage:** running slot 0 and running slot 1; missing environment; absent or malformed variable; environment vs attached-slot conflict; both or no slots attached; `root=` on another UBI device; missing target MTD; `USE_CURR_PART`; `primaryboot` 0 and 1; rootfs and kernel write failures; truncated image; image without a board directory; settings-restore failure; selector write failure and readback mismatch; another board unaffected.
- **Invariant checked in every test:** no write, volume removal, format or mount on the running slot.
- **Negative controls:**
  - Unpatched scripts: 21 of the 29 cases fail.
  - Without 0029: 19 fail.
  - With the earlier 0029 (`438074f`, upper case for both boards): 1 fails, the MR80X `primaryboot=1` case.
  - Without 0030: 2 fail, the write-failure tests.
  - The normal-operation cases pass in every configuration.

## Release blockers (before any flashable v0.8.1)

1. **Patches not built yet.** 0029 and 0030 are not in any image. Build them, then rerun this suite against the image's own `/lib/upgrade` files.
2. **Unverified on hardware:**
   - The `/proc/cmdline` contents and UBI attach state on a **NAND** boot, for both slots, on AX23 v2 (family C, RTL8367S) and separately on AX21 v5 (family D).
   - That the stock `0:BOOTCONFIG` layout matches `bootconfig.sh`, or the decision to keep it advisory.
   - How U-Boot behaves after a torn `fw_setenv` on `0:APPSBLENV`.
3. **Attended LuCI and CLI sysupgrade on hardware**, slot 0→1 and 1→0, with *Keep settings*. Include one forced failure (for example, a truncated image) to confirm the running slot boots unchanged.
4. **Factory install and TP-Link HTTP recovery** are outside this code path (recovery writes slot 0 and sets `tp_boot_idx=0`). Re-confirm them unchanged after the build.
