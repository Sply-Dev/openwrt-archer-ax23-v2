# Wi-Fi NSS OFF/ON experiment: runbook for a future ramtest-3

**Status:** procedure only. ramtest-3 is Sply's image; it is not built here. Run it only after the AP-only runbook passes on the same unit.

## 1. Preconditions

- The same unit has passed profiles A, B and C on ramtest-2, with redacted evidence.
- ramtest-3 contains:
  - Sply's root-PD notifier fix (his `999-999-06`), so `debug_mask` can stay 0x60 or include 0x01 only if Sply confirms it;
  - the activation guard and stage-diagnostics branches, or Sply's integration of them;
  - the corrected checker (`b8cf58e`).
- A Stage 4a gate record for this unit, with values copied from the measured M1 and M2:

  ```text
  # /etc/nss/wifi-stage4a-gates
  result=PASS
  board=tplink,archer-ax23-v2      # the AX21 v5 also reports this board name on this image
  artifact_sha256=<64 hex: ramtest-2 FIT>
  m1_kib=<measured M1>
  m2_kib=<measured M2>
  ```

## 2. Activation on a RAM boot (finding C1 in the readiness audit)

`nss-wifi-experiment prepare` arms the **next** boot by writing `/etc/config/nss`. On an initramfs those files do not survive the reboot. A live switch after `ath11k_ahb` has probed is refused by design. Sply must choose one of these:

| Option | How | Keeps "probe once, never reload" | Notes |
|---|---|---|---|
| **R1: image arms itself** (recommended for the ON boot) | ramtest-3 carries a uci-defaults overlay setting `wifi_offload=1`, `wifi_activation=experimental`, `manual_activation=0`, `wifi_autoload=1`, and a gate record. `nss-dwmac.init` and `nss-dwmac-up` then run the armed path at boot. | yes | Needs **two FITs**, OFF and ON, identical except the overlay; record both SHA-256s. The boot runs unattended to the radio probe, so the UART must be attached from power-on. |
| **R2: in-session arm before the first ath11k load** | Boot ramtest-3 in Stage 4a manual mode, then before any `modprobe ath11k`: write the gate record, `uci set` the four keys (uncommitted), re-enable the radios in the volatile wireless delta, then `/etc/init.d/nss start` and `/etc/init.d/network restart`. `nss-dwmac-up` runs preflight, `nss_offload=1`, pbuf, then `ath11k_ahb`. | yes, because ath11k has never been loaded in this boot | One FIT for OFF and ON. The OFF boot uses the ramtest-2 steps (`modprobe` with `nss_offload=0`). This is a new operator path, so Sply should review it before Veraxis runs it. |

Not allowed:
- live `wifi_offload` changes after `ath11k_ahb` has probed;
- `rmmod` or reload;
- step 5 of `RAMBOOT-VALIDATION-DESIGN.md` ("reload Wi-Fi"), which this runbook supersedes;
- step 6 (`simulate_fw_crash`). Crash recovery is a separately approved test, never part of A/B.

## 3. Matched conditions

| Held constant | Value recorded in both conditions |
|---|---|
| Image | the same FIT (R2), or two FITs differing only in the arm overlay (R1); SHA-256 of each |
| Unit, family, switch | same unit; `ax23-validate.sh` identity block |
| Client | same device, driver and firmware, position, distance and orientation |
| Radio | channel, width, regulatory country, tx power setting, SSID and security |
| Steering | `network.@globals[0].packet_steering` and the effective RPS masks (`ax23-snapshot.sh`) |
| Wired | link speeds (`ethtool`), cabling, endpoints, iperf3 versions |
| Test | durations, streams, UDP rates, order (interleaved reps), warm-up |
| Firewall | flow offload 0/0, no flowtable, same zones |

Only the offload condition differs between OFF and ON. Use separate boots, power-cycling between them.

## 4. ON-boot verification (all must hold before traffic)

1. `sh ax23-validate.sh D on-armed` returns PASS: `nss_offload=1`, `extra_pbuf_core0=800000`, ECM guard armed, two PHYs, per-radio verdict, M2 ≥ 16 MiB.
2. `nss-wifi-experiment verify` reports `initialized_waiting_for_traffic`, and `nss-wifi-experiment status` reports `ecm_flow_ownership_at_check=clear`.
3. Re-check the QMI segments with `ax23_report.py qmi on.log refb-candidate.dts`. Any new type or size is a stop-and-review item.
4. NSS Wi-Fi registration: the wifili stats file exists, and the per-radio vdev/radio entries appear in `nss-status -j`.

## 5. Datapath proof for each identified flow

For each Wi-Fi to WAN flow (5 GHz first, then 2.4 GHz):

```sh
sh ax23-validate.sh E on-5g-wan-r1-before > before.txt
# client: python3 ax23-ab-client.py --server <WAN endpoint> --variant on --path 5g-to-wan --run r1 ...
sh ax23-validate.sh E on-5g-wan-r1-after  > after.txt
python3 ax23_report.py offload before.txt after.txt
```

- The `offload` verdict is always **`INCONCLUSIVE`** (exit 2): two snapshots of aggregate counters cannot attribute a flow. Its class says what the counters showed:
  - `WIFILI-ACTIVITY`: the paired wifili packet counters advanced. To attribute the flow, record the traffic direction, the radio interface, and the specific ECM rule with its byte deltas during the controlled flow. A flat `accelerated_count` can include existing accelerated flows, and host and NSS statistics can count the same packets.
  - `NO-WIFILI-ACTIVITY`: wifili stayed flat. The flow probably stayed on the host path; confirm it from the flow's ECM state.
  - `COUNTERS-MISSING` or `COUNTER-RESET`: repeat the capture.
- `OFFLOAD ACTIVE`, `nss_offload=1` or cumulative non-zero counters on their own are **never** accepted.

Run the same capture on the OFF boot. There, wifili must be absent or flat. If it moves, the OFF condition is contaminated.

## 6. Measurements and stops

- Run the bench conditions from [AX23-FINAL-VALIDATION-SUITE.md](AX23-FINAL-VALIDATION-SUITE.md) with ≥3 interleaved reps each, OFF and ON, and summarize with `ax23_report.py bench`. Report the median, range and outliers.
- No target figures are set in advance. Compare only against measured OFF values and the wired link rate.
- Record CPU (per core and softirq), temperature, and memory before and after each set, then soak for 2 h normal load per condition.
- **Stop** on:
  - any gate FAIL;
  - `STOP:` from the soak;
  - firmware recovery;
  - M2 < 16 MiB;
  - loss of management;
  - an oops or WARN.

  Recovery is a power cycle to NAND.
