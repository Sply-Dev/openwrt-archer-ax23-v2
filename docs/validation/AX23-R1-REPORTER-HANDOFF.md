# Reporter handoff for AX23 R1 schema 2

This handoff is for the separate `ax23_report.py` task; the telemetry branch
does not modify that program.

The E snapshot now includes complete raw `wifili`, `n2h`, `drv`, `ipv4`, and
`ipv6` debugfs output. Parse `wifili` as structured namespaced blocks and retain
the identities from `INTERNAL`, `ATTACH`, and `PDEV` headers. The IPQ5018's
internal radio and the attached QCN6122 may have different numbers of PDEV
sections. Do not flatten these into one guessed radio or stop parsing after the
first 40 matching lines.

When comparing captures:

* Require matching board, firmware/build identity, uptime context, and schema;
  show missing values as unavailable and detect counter resets.
* Present available packet, byte, error, drop, exception, queue, descriptor,
  TX-completion, WBM, REO and RXDMA counters per source block. Avoid inventing
  counters absent from a raw dump.
* Keep N2H OCM and DDR pbuf totals, free counts, and allocation failures distinct.
  Do not treat sysctl readback as firmware acknowledgement.
* Compare eth0/wan/lan1 `ethtool -S` fields only when exported by both captures.
  Surface pause, multicast and octet counters, including switch CPU-port MIBs
  such as `s00_p06_*`, without assuming every driver uses the same names.
* Use paired deltas to describe counter activity; never claim an individual flow
  was accelerated based only on aggregate WIFILI or ECM counters.
* Explain that an absent debugfs file, interface stat, PDEV, or firmware counter
  is unavailable, not zero. Distinguish counter reset/reinitialization from a
  negative delta.

Fixtures in `tests/host/test_ax23_validation.py` are synthetic, deliberately
include both SoCs, and prove that the historical 40-line truncation is detected.
They are parser regression data, not hardware results.
