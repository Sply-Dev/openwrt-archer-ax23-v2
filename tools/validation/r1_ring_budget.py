"""Print R1 TCL sensitivity as CSV. Optionally check the accepted ON-3b ath11k.ko."""
import csv
import hashlib
import json
from pathlib import Path
import struct
import sys

PAGE = 4096
TCL = 4 + 8 + 5 * 4  # TLV, buffer address, info0..4
WBM = 8 + 4 * 4 + 8  # buffer address, info0..3, rate stats
LIMIT = 4096
CHUNK = 240 * 1024
MODULE = "2ed825524735be8d846c606fd7a4ea6f4f4ef2a6819df3132e591b344cdf07d8"


def check_module(path):
    # Offsets are deliberately valid only for this exact little-endian ELF.
    blob = Path(path).read_bytes()
    if hashlib.sha256(blob).hexdigest() != MODULE:
        raise ValueError("need the uncompressed accepted ON-3b ath11k.ko")
    count = struct.unpack_from("<Q", blob, 0x66570 + 0x7030 + 16)[0]
    sizes = [struct.unpack_from("<I", blob, 0x72488 + off + 44)[0]
             for off in (0x9d0, 0xd30)]
    if count != 1 or sizes != [512, 512]:
        raise ValueError((count, sizes))
    print("ON-3b SHA256 and HAL count/depth fields match", file=sys.stderr)


def chunks(stride):
    size = (LIMIT + 1) * stride
    return [min(CHUNK, size - start) for start in range(0, size, CHUNK)]


def main():
    if len(sys.argv) == 2:
        check_module(sys.argv[1])
    elif len(sys.argv) != 1:
        raise SystemExit("usage: r1_ring_budget.py [ath11k.ko]")
    path = Path(__file__).resolve().parents[2] / "outputs/dec15-r1-analysis/per-run.json"
    runs = [p for p in json.loads(path.read_text()) if p["run"]["side"] == "on"]
    if len(runs) != 6:
        raise ValueError("Expected six ON pairs")
    low = min(p[t]["mem_available_kb"] for p in runs for t in ("before", "after"))
    final = max(runs, key=lambda p: p["after"]["uptime_s"])["after"]["mem_available_kb"]
    parts = chunks(80) + chunks(160)
    pages = sum((n + PAGE - 1) // PAGE for n in parts)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("ipq_entries qcn_entries tcl_bytes_both extra_dma_bytes extra_pages "
                    "largest_tcl_order completion_bytes_both descriptor_bytes_both "
                    "descriptor_pages_both extra_host_metadata_bytes final_proxy_KiB "
                    "min_endpoint_proxy_KiB above_floor_at_min_KiB".split())
    for ipq, qcn in [(512, 512), (512, 1024), (512, 2048), (1024, 1024), (2048, 2048)]:
        total = TCL * (ipq + qcn)
        delta = total - TCL * 2 * 512
        order = ((max(ipq, qcn) * TCL - 1) // PAGE).bit_length()
        cost = delta // 1024
        writer.writerow([ipq, qcn, total, delta, delta // PAGE, order,
                         2 * LIMIT * WBM, 2 * sum(parts), 2 * pages, 0,
                         final - cost, low - cost, low - cost - 16384])


if __name__ == "__main__":
    main()
