#!/usr/bin/env python3
"""Fail if an experimental kernel component slips into the host control."""
import argparse
from pathlib import Path
import re

parser = argparse.ArgumentParser()
parser.add_argument("--txq", action="store_true", help="expect the isolated TXQ candidate")
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
patches = root / "patches"
required = {
    "0008", "0019", "0021", "0022", "0023", "0024", "0025", "0026", "0027"
}
found = {}
for path in patches.glob("[0-9][0-9][0-9][0-9]-*.patch"):
    number = path.name[:4]
    assert number not in found, (number, path, found.get(number))
    found[number] = path
assert required <= found.keys(), required - found.keys()
assert ("0028" in found) == args.txq
assert "0029" not in found
assert not (root / "gate2").exists()
assert len(list((root / "target/linux/generic/pending-6.18").glob("777-*.patch"))) == 10
assert "DP_TX_COMP_RING_SIZE_LOWMEM" in found["0008"].read_text()
assert re.search(r"4096", found["0008"].read_text())
assert "flow_offloading" in found["0019"].read_text()
assert "packet_steering" in found["0019"].read_text()
assert "PAUSE" in found["0024"].read_text()
assert "platform_do_upgrade" in found["0021"].read_text()
dts = (root / "target/linux/qualcommax/dts/ipq5018-archer-ax23-v2.dts").read_text()
assert "qcom,nss" not in dts.lower()
assert "rtl8365mb-8021q" not in dts
print("PASS", "Mixed-TXQ" if args.txq else "Mixed-Control", "patch selection and non-NSS DT")
