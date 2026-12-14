# AX23 R1 ON guard correction (source only)

## Scope and base

This review branch is based on the published R1 tooling commit
`d907f4492c3091219fe88a99e4b0224662b3ff2b` (`research/dec13-offload-verdict`).
The focused source/test correction is commit
`ba957012bd8c369ed83ef4a5359c984b3cc91d62`.
It changes only the Wi-Fi NSS guard, Profile D validation, host fixtures, and
this handoff. It does not change the OFF baseline, kernel, NSS driver, FIT, or
any firmware artifact. The two ON-stop causes and rootfs paths are confirmed
in [Sply's R1 report](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7708186224).
Sply is expected to rebuild the ON RAM-test FIT.

## Confirmed ON blockers and corrections

1. **Pbuf readback.** The pinned `qca-nss-pbuf.init` requests
   `extra_pbuf_core0=800000` for the IPQ5018 256 MiB profile. In the pinned
   NSS driver (`nss_n2h.c`, `nss_n2h_buf_pool_cfg()` and
   `nss_n2h_buf_cfg_core0_handler()`) computes
   `ALIGN(buf_pool_size, PAGE_SIZE) / PAGE_SIZE`; its sysctl handler then
   reports `nss_ctx->buf_sz_allocated`. At the AX23 4 KiB page size,
   `ALIGN(800000, 4096) = 196 * 4096 = 802816`. The activation guard and
   Profile D therefore accept only `802816`, while continuing to require
   `n2h_high_water_core0=16336` and `n2h_wifi_pool_buf=0`. They reject the
   unrounded value and arbitrary nearby values.

2. **Firewall4 path.** The pinned firewall4 package copies its upstream
   `root/*` installation tree into the package rootfs; its guarded executable
   is `/sbin/fw4` in the R1 image. `flow_guard_available()` now reads that
   location. The existing checks for the exact ECM owner marker,
   `guarded_start_locked()`, and `serialized_restart()` remain mandatory;
   the shared `flock` and active nft-flowtable checks are unchanged.

3. **Profile D at `debug_mask=0`.** With no ath11k device log lines, the
   logcheck cannot give a positive or negative per-radio log verdict. Profile
   D now reports that result as not applicable, without treating it as a
   failure or as proof of initialization. An explicit logcheck failure still
   fails Profile D. Profile D independently requires two registered PHYs,
   `ath11k_ahb`, the configured NSS mode, the exact aligned pbuf readback,
   the armed ECM owner marker, M2, and clean allocation/oops checks. PHY
   registration and these gates still do not prove packet offload; use the
   existing per-flow/counter procedure for that.

4. **Tools copied to `/tmp`.** `ax23-validate.sh` prefers an explicit
   `AX23_TOOLS`. Otherwise it uses the repository's `../ramtest` directory,
   or the script's own directory when the helper scripts are siblings. Thus,
   with all tools copied directly into `/tmp`, the exact invocation is:

   ```sh
   AX23_TOOLS=/tmp sh /tmp/ax23-validate.sh D r1-on
   ```

## ON path spot-check

The published `nss-dwmac-up` order is unchanged: pbuf tuning and its strict
readback check run before the M1/probe preflight and `modprobe ath11k_ahb`;
then the existing VLAN/DSA NSS modules load, `flow-arm` validates and locks
ECM ownership, and ECM starts. Rootfs path checks found no further deterministic
command-location mismatch in this path: `nss-wifi-experiment` is installed
under `/usr/sbin`, the ECM guard is `/sbin/fw4`, and `flock` is provided by
BusyBox at `/usr/bin/flock` (available through PATH). Hardware operation,
firmware compatibility, and packet-path acceleration remain unverified by
this source-only correction.

## Validation performed

On the isolated branch, against the finished source:

- `tests/nss-wifi-experiment.test.sh`: **99 checks passed**, including
  802816 acceptance, 800000/802817 rejection, valid `/sbin/fw4`, refusal of a
  missing guard and incomplete guard markers, and prior flowtable/locking
  negatives.
- `package/nss/nss-tools/tests/wifi-experiment.test.py`: **19/19 passed**.
- `tests/host/test_ax23_validation.py` with `sh`, `dash`, and BusyBox `ash`:
  **37/37 passed**, including intentional debug mask zero with absent logs,
  explicit failure still failing, bad pbuf values, and scripts colocated in a
  temporary `/tmp`-style directory.
- Full `python3 -m unittest discover -s tests/host -p 'test_*.py'`:
  **163 passed, 1 skipped (164 total)**. The skipped test is
  `test_fw4_ecm_flowtable_guard.py`, whose exact pinned firewall4 source input
  was not supplied to the test as `AX23_FW4_SOURCE`; it does not replace the
  added shell and activation fixtures. No zero-test result is counted as a
  pass.
- Dash and BusyBox ash syntax checks passed for the changed shell scripts;
  `git diff --check` passed.

These are source/host checks only. No target build, FIT rebuild, router access,
flash, or hardware result is claimed.
