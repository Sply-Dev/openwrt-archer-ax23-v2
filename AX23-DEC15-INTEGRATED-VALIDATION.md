# AX23 Dec 15 integrated validation report

**Branch:** `research/dec15-nss-performance-integration`
**Validated source commit:** `571572c5e55d7371b0ca48be245558f5466ff87f`
**Export SHA-256:** `6be37b5c3176aec2f10b75e089f75ad1c907ab7e3c79ef10028342713c1a81f0`
**Environment:** Ubuntu WSL, clean repository-root `git archive` extraction under `/home/jfits`; one continuous WSL process performed extraction, fixture verification and all tests.

## Exact test results

| Suite or check | PASS | FAIL | ERROR | SKIP | Result |
|---|---:|---:|---:|---:|---|
| Full host unittest discovery | 185 | 0 | 0 | 0 | `Ran 185 tests … OK` |
| NSS Wi-Fi package Python tests | 19 | 0 | 0 | 0 | `Ran 19 tests … OK` |
| Combined Python unittest totals | **204** | **0** | **0** | **0** | PASS |
| `nss-wifi-experiment.test.sh` assertions | 200 | 0 | 0 | n/a | 100/100 dash and 100/100 BusyBox ash |
| `nss-wifi-init-fallback.test.sh` assertions | 12 | 0 | 0 | n/a | 6/6 in each shell |
| pbuf init shell scenarios | 20 | 0 | 0 | n/a | 10/10 in each shell, including negative controls |
| NSS status fixture (`nss-status`) | 216 | 0 | 0 | 2 | 79/79 default shell, 79/79 dash; BusyBox ash 58 PASS and 2 explicit `tc` applet SKIP groups |
| ECM owner cases | 6 | 0 | 0 | n/a | 3/3 in dash and ash; both unpatched negative controls detected |
| Shell syntax checks | 16 | 0 | 0 | n/a | 8 scripts each parsed by dash and BusyBox ash |
| Real snapshot pairs | 12 | 0 | 0 | n/a | All reporter verdicts correctly remain INCONCLUSIVE |
| Snapshot analysis validation | 12 | 0 | 0 | n/a | All CSV/JSON pair calculations recomputed |
| Reproducibility comparisons | 4 | 0 | 0 | n/a | CSV, JSON, datapath and ring-budget outputs byte-identical |

Python compileall passed. The telemetry run consumed all **24** existing snapshot text files. The full and package unittest suites had zero skips. The NSS status fixture explicitly skips two SQM groups under BusyBox ash because its built-in `tc` applet bypasses the PATH stub; both groups pass under dash/default shell. No failures or errors occurred. The WSL launcher’s proxy notice was environmental and did not enter the test logs or affect execution.

## Pinned fixtures and safety

- Exact firewall4 fixture resolved as Git blob `d9ac8a19fb6247661b5b8bc73e8c73fb91c6b826` and was supplied through `AX23_FW4_SOURCE` throughout the run.
- Pbuf init fixture SHA-256: `5e3721c7061876a4f994a5feda07038728078311d2b78a3f1b31ba823d6e2d4e`.
- PPE source Git blob: `df84dd31c6283faa8615db33b8eb3839c47dd174`.
- Changed-path audit from `c965262` found no changed C/header, DTS, kernel driver source, module, image or firmware asset. Accepted OFF and ON-3b artifacts were not modified.
- Assertions preserved `extra_pbuf_core0=802816`, high-water `16336`, firmware-default Wi-Fi pool policy, 512/512 TCL rings, activation gates, ECM ownership/serialization and memory limits.

## Export blocker and corrections

The reporter was present at `tools/validation/ax23_report.py` and `tests/host/test_ax23_report_r1.py`; both match reporter commit `333932d3c5ae9434292e9cd12734bd1a15d0bd22` exactly. The export failure came from the runner applying `--strip-components=1` to an archive whose entries were already repository-root relative. Extraction now preserves that root.

Two shell-fixture portability issues found during integrated validation were corrected without weakening assertions:

- `00c85370391395364b3b83f1006c799cf9287a4f`: BusyBox ash DHCP tests now route `ip` to the fake fixture instead of observing the WSL host.
- `571572c5e55d7371b0ca48be245558f5466ff87f`: BusyBox ash state-write failure test sources the product script with an `mv` function forwarding to the failure-injection stub, because ash resolves its applet before PATH shims.

Both defects were test isolation issues; no product behavior was changed by these two commits.

## Persistent evidence

All runner artifacts are retained under `outputs/dec15-nss-performance-integration/` in the umbrella project directory:

- `integrated-source.tar`, `integrated-export.meta`, `integrated-changed-files.txt`
- `validate-integrated-wsl.sh`
- `wsl-validation.stdout`, `wsl-validation.stderr`, `wsl-validation.exit`
- `full-host-suite.log`, `wifi-experiment-package.log`, `nss-status-shell-fixture.log`
- `nss-status-dash.log`, `nss-status-ash.log`, dash/ash shell, pbuf and ECM logs

Log SHA-256 values:

- stdout: `61aa471612bdff365eebe2e7bd3bc6050d0a60247fd2058555075c8ec69f0e5e`
- stderr: `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
- full host suite: `6cb774a500ef42f2a51d2b44b5f1a841baac2685fdb6bd3bdbb3a996cdb620c8`

## Validation boundary

This establishes host correctness and reproducibility only. Task 8 performed no target compilation, firmware rebuild, image modification, flash or router test. Hardware observations below are inherited from the earlier ON-3b run and reports, not newly verified by this integration run.
