"""Reconcile Task 3 endpoint records. Run from repository root with Python 3."""
import csv
import json
from pathlib import Path
import sys

ROOT = Path("outputs/dec15-r1-analysis")
RADIO = {"5g": "QCN6122/0", "2p4": "IPQ5018/0"}


def delta(start, end):
    return end - start if None not in (start, end) and end >= start else None


def residual(left, right):
    return None if None in (left, right) else left - right


def reconcile(pair):
    r, b, a = (pair[k] for k in ("run", "before", "after"))
    seconds = a["uptime_s"] - b["uptime_s"]
    if seconds <= 0 or any(b["meta"].get(k) != a["meta"].get(k)
                           for k in ("board", "kernel", "source_revision", "firmware_build_ids")):
        raise ValueError(r["before"])
    out = dict(side=r["side"], band=r["band"], run=r["run"], seconds=round(seconds, 2))
    for i, direction in enumerate(("tx", "rx")):
        for port in ("wan", "lan1", "lan2", "lan3", "lan4"):
            out[port+"_"+direction] = delta(*(s["dsa"].get(port, [None]*2)[i] for s in (b, a)))
        prefix = "eth0_nss_" + direction
        host = out["host_"+direction] = delta(*(s["eth"].get(prefix+"_host") for s in (b, a)))
        off = [s["eth"].get(prefix+"_offloaded") for s in (b, a)]
        out["off_"+direction] = delta(*off)
        # A printed zero can hide a clamped negative difference.
        total = out["eth_"+direction] = (host + off[1] - off[0]
            if host is not None and all(off) and off[1] >= off[0] else None)
        out["excess_"+direction] = residual(total, out["wan_"+direction])
        ports = [out[p+"_"+direction] for p in ("wan","lan1","lan2","lan3","lan4")]
        out["gap_"+direction] = residual(total, sum(ports)) if None not in ports else None
    x, y = out["excess_rx"], out["lan1_tx"]
    out["ratio"] = round(x/y, 7) if y and x is not None else None
    for i, name in ((0,"radio_tx"), (2,"radio_delivered")):
        out[name] = delta(*(s["radios"].get(RADIO[r["band"]], [None]*3)[i] for s in (b,a)))
    out["wan_rx_minus_radio_tx"] = residual(out["wan_rx"], out["radio_tx"])
    out["wan_tx_minus_delivered"] = residual(out["wan_tx"], out["radio_delivered"])
    for key in ("wan_rx", "lan1_tx", "excess_rx"):
        out[key+"_window_pps"] = round(out[key]/seconds, 2) if out[key] is not None else None
    out["ocm_payload_fail"] = r["ocm_alloc_fail_payload_delta"]
    return out


if __name__ == "__main__":
    rows = [reconcile(p) for p in json.loads((ROOT/"per-run.json").read_text())]
    if len(rows) != 12 or len({(r["side"], r["band"], r["run"]) for r in rows}) != 12:
        raise ValueError("Expected 12 unique windows")
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
