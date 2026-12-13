# Release-candidate readiness matrix

**Status values:**

| Value | Meaning |
|---|---|
| **AX21-RAM** | passed on AX21 v5 family D in a RAM boot |
| **SRC** | verified in source or host tests only |
| **OPEN** | not yet tested |
| **BLOCKED-AX23** | needs AX23 family-C hardware |

A v1.0 claim needs every row PASS on **both** families in the persistent part. The AX21 RAM-test rows alone certify nothing.

## Part 1: RAM-only (no flash writes; UART + TFTP)

| Area | Check | AX21 v5 (D) | AX23 v2 (C) | Tool / runbook |
|---|---|---|---|---|
| Safety | 16 MTDs read-only, UBI `ro_mode=1`, RAM root | AX21-RAM (MTD); `ro_mode` OPEN (old checker) | BLOCKED-AX23 | ramboot-check early, stage A |
| Boot | No reset within 5 min idle, no NSS or Wi-Fi | AX21-RAM | **BLOCKED-AX23** (bootloop) | family-C test 1 |
| Ethernet | Wired NSS takeover, DSA VLAN nodes, ECM | AX21-RAM | BLOCKED-AX23 | profile A |
| Ethernet perf | LAN↔WAN accelerated (ECM delta > 0), ≥3 reps | OPEN (Run #3 had 0 flows) | BLOCKED-AX23 | bench + offload |
| Radios | Q6 up, QMI layout, BDF and calibration per radio, 2 PHYs | AX21-RAM | BLOCKED-AX23 | profile B, `qmi` |
| AP | 2.4 GHz, 5 GHz, both; association, auth, DHCP, DNS, IPv4 | OPEN | BLOCKED-AX23 | AP-only runbook |
| IPv6 | client SLAAC/DHCPv6 | N/A on ramtest-2 (no odhcpd) | — | persistent part |
| Client reconnect | disconnect/reconnect timing | OPEN | BLOCKED-AX23 | AP-only §4.5 |
| Wi-Fi NSS | registration plus matched flow-rule traffic deltas per band | OPEN (needs ramtest-3) | BLOCKED-AX23 | A/B runbook |
| NSS-off fallback | `wifi_offload=0` gives host Wi-Fi with wired NSS | AX21-RAM (Run #3 state) | BLOCKED-AX23 | profile B/C |
| Memory | M1 ≥ 37 MiB, M2 ≥ 16 MiB (diagnostic) | AX21-RAM (85,952 / 56,084) | BLOCKED-AX23 | profiles A/B |
| Memory | 2 h soak, no SUSPECT-LEAK | OPEN | BLOCKED-AX23 | soak + `memory` |
| Firewall | `flow_offloading=0`, no flowtable while ECM owns flows; fw4 guard | SRC (fw4 12/12) | — | stage C, `flow-check` |
| Logs | per-radio verdict, no OOM, oops or WARN | AX21-RAM | BLOCKED-AX23 | profile B |
| Thermal | zones below limit under the mixed load | OPEN | BLOCKED-AX23 | snapshots |

## Part 2: persistent installation (only on a separately approved, recoverable device)

**Preconditions:**
- written owner approval;
- a tested recovery path for **that** unit: UART plus TFTP recovery, or stock HTTP recovery verified beforehand;
- a full backup of `0:ART` and the factory partitions taken read-only;
- Part 1 PASS on that family.

| Area | Check | Status |
|---|---|---|
| Cold boots | ≥10 power cycles, all services up, no reset | OPEN |
| Config persistence | UCI survives reboot; Stage 4a defaults absent | OPEN |
| Settings-preserving upgrade | sysupgrade with Keep settings from the previous release, **APs enabled** (the bootloop condition) | OPEN; after AX23 family-C isolation only |
| A/B rollback | boot the other slot or the stock firmware; documented and tested | OPEN |
| NAT and firewall isolation | WAN inbound blocked, LAN↔guest isolation if configured | OPEN |
| VLANs | DSA VLAN config survives reload; tagged ingress works | OPEN |
| IPv4/IPv6, DNS, DHCP | full router function including odhcpd | OPEN |
| Firewall reload | `fw4 reload` during traffic, ECM stays sole owner | OPEN |
| Link recovery | WAN unplug/replug, LAN port flaps | OPEN |
| Long-term stability | 48–72 h mixed load, soak verdict | OPEN |
| Performance | OFF/ON medians with ranges, no claims beyond the measured link rate | OPEN |
| Security | no root password warning in release defaults, dropbear config, no debug masks, no debugfs exposure | OPEN |
| Recovery documentation | step-by-step per family, tested by someone else | OPEN |

## v1.0 blockers today

1. The AX23 family-C reset cause (no UART tester).
2. No AP, traffic or wired-acceleration data under load, on any unit.
3. Wi-Fi NSS is unexercised; ramtest-3 activation needs Sply's R1/R2 choice.
4. No persistent-install testing on either family.
