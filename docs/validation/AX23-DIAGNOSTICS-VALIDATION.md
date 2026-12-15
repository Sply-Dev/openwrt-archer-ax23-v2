# AX23 v2 NSS: diagnostics validation (Workstream I)

## I1. Logcheck false PASS (commit `9058ba9`)

The boot log `bootlog-9Wi1RiFi.txt` (`https://pastebin.com/raw/9Wi1RiFi`,
1252 lines, sha256 `4000f1d66b32bc7d73bd4231321f3413f6b72eb4c5e69e7d74433805b5d33df4`)
contains no ath11k load verdict line, yet `ax23-ramboot-check.sh logcheck`
returned 0, because a NOTE line was enough.

Now a missing `PASS: ath11k` or `FAIL: ath11k` verdict prints `UNKNOWN` and
exits 2.

Results (HOST TESTED):
- On that log: UNKNOWN, exit 2. Before the fix it exited 0.
- `ramboot-logcheck.test.py`: 0 failures.

## I2. Reporter (`tools/validation/ax23_report.py`, commit `75bb38b`)

SOURCE VERIFIED defects, found by feeding the real REfgZqHG wifili block to the
reporter:

| Defect | Effect |
|---|---|
| Block header regex matched only the synthetic `<<+ INTERNAL` form, not the driver's `<<<<<< INTERNAL: IPQ5018 >>>>>>` | `r1telemetry` lost every block identity on real captures |
| Counter label regex rejected `wifili[0]_…` | 0 wifili counters parsed from a real capture |
| Both SoCs label PDEV 0 as `wifili[0]_` | In `counters()`, the QCN6122 values overwrote the IPQ5018 values |
| `[ethtool -S wan]` was not a section header | eth0, wan and lan1 PAUSE and MIB counters collided |

Fixes:
- One `BLOCK` pattern accepts both header forms.
- A `SECTION` pattern accepts paths and command labels.
- `counters()` keys carry `internal.` or `attachN.` when a block header is
  present. Legacy captures keep `wifili.pdevN.…`.
- `cpu_load_ubi` Min, Avg and Max are parsed per core.
- Missing data stays absent or UNAVAILABLE and is never 0. The offload
  verdict still returns `COUNTERS-MISSING` when the before capture has no ECM
  gauge.

Results (HOST TESTED):
- `tests/host/test_ax23_report_r1.py`: 9/9 (6 old plus 3 new, which use the
  driver's exact header text).
- Negative control: the `HEAD~` reporter fails the 3 new tests (2 errors, 1
  failure).
- The committed R1 analysis was regenerated (`c396a3f`).
  - `per-run.csv` is byte-identical.
  - `per-run.json` gains `ipv4/ipv6_rx_queue[0..3]_drops`, all 0, which the old
    label pattern dropped.
  - `verify_r1_analysis.py` PASS; all 12 matched pairs still give INCONCLUSIVE.

## I3. Collector (`tools/validation/ax23-validate.sh`, read-only)

Added to the evidence snapshot:
- `qca-nss-drv/stats/cpu_load_ubi`.
- `ip -s -s link show dev` for eth0, wan and lan1 (WAN and LAN error and drop
  counters).
- `iw dev <if> station dump` for each Wi-Fi interface. The header says to
  redact addresses before sharing.
- New helper `dump_cmd`: a failing or missing command prints
  `UNAVAILABLE: <label> (exit N)`, never an empty section. In fixture-root mode,
  a fixture file stands in for the command.

Already collected and confirmed:
- full wifili blocks: every PDEV and both SoCs, including `tx_desc_*`, `tcl_*`,
  `wbm_*` and completion counters;
- n2h, including the OCM and DDR pbuf counters;
- `ethtool -S` for eth0, wan and lan1, including the PAUSE counters.

Results (HOST TESTED):
- `tests/host/test_ax23_validation.py`: 40 tests under dash and BusyBox ash,
  including a new one for the load, link and station sections and the
  UNAVAILABLE path.

## I4. BusyBox `tc` fixture limitation (commits `75bb38b`, `39e078e`)

- A standalone BusyBox ash (Ubuntu's build) runs its own `tc` applet ahead of a
  `PATH` stub. Two `nss-status` SQM groups were therefore skipped under ash.
- A shell function does take precedence over the applet. The test now sources
  `nss-status` with `tc` defined as a function that calls the stub.
- `run` and `run_dw` share this through `run_in`.
- Debian's BusyBox ash isn't standalone, so it honours the `PATH` stub. Only
  the Ubuntu run proves the function path, and it does: 79/79.

Results (HOST TESTED): `nss-status.test.sh` 79/79 under dash and 79/79 under
BusyBox ash, with 0 SKIP. Previously the ash run skipped 2 groups (7 checks).

## Not claimed

The collector has not been run on hardware with these additions. Station dump
fields vary by driver version, so the reporter keeps them as raw text and does
not parse them.
