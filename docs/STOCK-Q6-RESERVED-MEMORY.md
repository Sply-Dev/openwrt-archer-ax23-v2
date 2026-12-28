# Stock Q6 reserved-memory and multi-PD map (OEM device tree)

Ground-truth Q6 / Wi-Fi memory and process-domain layout, read from the **OEM
device tree** so the OpenWrt port and the Wi-Fi NSS work have a reference to
translate against (see [`DEVICE-TREE.md`](DEVICE-TREE.md) on `boot-args`, and the
Wi-Fi NSS reference-stack translation discussed in issue #10).

Evidence tags as used elsewhere in this repo:

| Tag | Meaning |
|---|---|
| `[SOURCE]` | Read directly from a vendor-supplied file (here, the OEM kernel FIT device tree). |

## Source

`[SOURCE]` OEM firmware `ax23v2-up-all-ver1-1-2-P1[20250814-rel14122]` (stock
`1.1.2`), decrypted and unpacked per
[`FIRMWARE-EXTRACTION-METHOD.md`](FIRMWARE-EXTRACTION-METHOD.md). The `kernel`
UBI volume is a U-Boot FIT image carrying the QSDK device trees; the variant
whose CDT matches this board (`AP-MP02.1_128M16_DDR3_LM256`, 256 MB) is
`fdt@mp02.1`, model `Qualcomm Technologies, Inc. IPQ5018/AP-MP02.1`.

The stock FIT kernel is **32-bit ARM** (`arch = arm`, LZMA) — the vendor QSDK
build, not arm64 like OpenWrt `qualcommax`. The addresses and bindings below are
architecture-independent hardware facts; they are the stock QSDK memory map, to
be translated to the mainline reserved-memory layout rather than copied verbatim.

## Reserved-memory regions (`/reserved-memory`)

`[SOURCE]`

| Node | Base | Size | Role |
|---|---|---|---|
| `nss@40000000` | `0x40000000` | `0x800000` | NSS |
| `smem@4ab00000` | `0x4ab00000` | `0x100000` | SMEM |
| `tz@4ac00000` | `0x4ac00000` | `0x400000` | TrustZone |
| `tzapp@4a400000` | `0x4a400000` | *(no `reg`)* | TZ app |
| `bt@7000000` | `0x07000000` | `0x58000` | Bluetooth |
| `q6_mem_regions@4B000000` | `0x4b000000` | `0x2a00000` | Q6 **root PD** (whole span) |
| `q6_code_data@4B000000` | `0x4b000000` | `0x40000` | Q6 code/data |
| `q6_ipq5018_data@4c000000` | `0x4c000000` | `0xb00000` | **userPD1** (internal 2.4 GHz) data |
| `m3_dump@4CB00000` | `0x4cb00000` | `0x100000` | userPD1 M3 dump |
| `q6_etr_dump@4CB00000` | `0x4cb00000` | `0xe0000` | userPD1 ETR |
| `q6_qcn6122_data1@4CC00000` | `0x4cc00000` | `0xd00000` | **userPD2** (QCN6122 5 GHz) data |
| `m3_dump_qcn6122_1@4D900000` | `0x4d900000` | `0x100000` | userPD2 M3 dump |
| `q6_qcn6122_etr_1@4D900000` | `0x4d900000` | `0xe0000` | userPD2 ETR |

The M3-dump and ETR nodes of each PD share a base (dump vs ETR views of the same
region), by design.

## Q6 multi-PD architecture

`[SOURCE]` Root PD `qcom_q6v5_wcss@CD00000`:

- `compatible = "qcom,ipq5018-wcss-pil"`, `qcom,q6v6`, `qcom,multipd_arch`,
  `qcom,wcss-aon-reset-seq`
- `qcom,share_bootargs`, `qcom,bootargs_smem = <0x1FB>` (SMEM item 507)
- `firmware = "IPQ5018/q6_fw.mdt"`, `m3_firmware = "IPQ5018/m3_fw.mdt"`
- `memory-region = <&q6_mem_regions>`
- `reg` (`qdsp6`,`rmb`,`mpm`,`tcsr-msip`,`tcsr-q6-boot-trig`):
  `<0xCD00000 0x4040  0x4AB000 0x20  0x4A1000 0x10  0x1938000 0x8  0x193D204 0x4>`
- `qcom,halt-regs = <&syscon_1945000 0xA000 0xD000 0x0>` (`syscon@1945000`,
  `reg = <0x1945000 0xE000>`)
- `interrupt-names = "wdog","fatal","ready","handover","stop-ack"`

User PDs and their region mapping:

| PD | `qca,asid` | flags | `m3_firmware` | `memory-region` |
|---|---|---|---|---|
| `q6v5_wcss_userpd1` (internal 2.4 GHz) | `1` | `qca,int_radio` | `IPQ5018/m3_fw.mdt` | `<&q6_ipq5018_data &m3_dump &q6_etr_dump>` |
| `q6v5_wcss_userpd2` (QCN6122 5 GHz) | `2` | — | `qcn6122/m3_fw.mdt` | `<&q6_qcn6122_data1 &m3_dump_qcn6122_1 &q6_qcn6122_etr_1>` |

Both user PDs set `qca,auto-restart` and
`smem-state-names = "shutdown","stop","spawn"`.

## `boot-args`

`[SOURCE]` Stock root PD:

```
boot-args = <0x1 0x4 0x3 0xF 0x0 0x0   0x2 0x4 0x2 0x1B 0x0 0x0>;
```

Two 6-word groups, one per spawned user PD. Word 0 is the ASID
(`0x1` = internal / userPD1, `0x2` = QCN6122 / userPD2):

| word | group 1 (userPD1, internal) | group 2 (userPD2, QCN6122) |
|---|---|---|
| 0 | `0x1` | `0x2` |
| 1 | `0x4` | `0x4` |
| 2 | `0x3` | `0x2` |
| 3 | `0xF` | `0x1B` |
| 4 | `0x0` | `0x0` |
| 5 | `0x0` | `0x0` |

The port's current DTS (`ipq5018-archer-ax23-v2.dts`) intentionally sets only the
group-2 (`UPD2`/QCN6122) form on mainline `qualcommax`, per
[`DEVICE-TREE.md`](DEVICE-TREE.md). The full stock pair is recorded here as the
reference for the Wi-Fi NSS reference-stack translation (per-PD `boot-args` +
`memory-region`), where the internal radio's group-1 values and the region
phandles above are the missing half.

## CNSS / Wi-Fi nodes

`[SOURCE]`

| Node | `compatible` | `board_id` | `tgt-mem-mode` | `bdf-addr` (stock) | user PD |
|---|---|---|---|---|---|
| `wifi@c000000` | `qcom,cnss-qca5018`, `qcom,ipq5018-wifi` | `0x24` (36) | `0x2` | `0x4C000000` | `q6v5_wcss_userpd1` |
| `wifi1@c000000` | `qcom,cnss-qcn6122`, `qcom,qcn6122-wifi` | `0x60` (96) | `0x2` | `0x4CC00000` | `q6v5_wcss_userpd2` |
| `wifi2@c000000` | `qcom,cnss-qcn6122`, `qcom,cnss-qcn9100` | — | — | — | *(disabled)* |

- Stock runs **both radios at `tgt-mem-mode = 2`** (the 256 MB memory profile).
- `caldb-addr`/`caldb-size` are all-zero in stock (no persistent caldb region).
- `qcom,board_id` `0x24` / `0x60` are the `board-2.bin` BDF selectors
  (`qmi-board-id` 36 / 96), matching the containers documented in
  [`KNOWN-ISSUES.md`](KNOWN-ISSUES.md) §2.
- The stock `bdf-addr` values follow the QSDK reserved-memory map above and so
  differ from the mainline-aligned addresses in the port DTS; they are included
  as the QSDK reference, not as replacements.
