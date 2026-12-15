#!/usr/bin/env python3
"""Reproducibly summarize the supplied AX23 R1 E snapshot pairs (offline)."""
import csv, importlib.util, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTER = ROOT / "tools/validation/ax23_report.py"
spec = importlib.util.spec_from_file_location("ax23_report", REPORTER)
reporter = importlib.util.module_from_spec(spec); spec.loader.exec_module(reporter)

def parse(path):
    text = path.read_text(errors="replace")
    meta, counters = reporter.r1_snapshot(text)
    def one(pattern, cast=float):
        m = re.search(pattern, text, re.M)
        return cast(m.group(1)) if m else None
    cpu = {}
    for line in text.splitlines():
        m = re.match(r"^(cpu\d+)\s+([\d ]+)$", line)
        if m: cpu[m[1]] = [int(x) for x in m[2].split()]
    softirq = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(NET_RX|NET_TX|TASKLET|HI|TIMER):\s+(\d+)\s+(\d+)", line)
        if m: softirq[m[1]] = [int(m[2]), int(m[3])]
    radios = {}
    in_wifi = False
    for line in text.splitlines():
        if "firmware Wi-Fi data path, packets since boot" in line: in_wifi = True; continue
        if in_wifi:
            m = re.match(r"\s*(IPQ5018|QCN6122)/(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", line)
            if m: radios[f"{m[1]}/{m[2]}"] = [int(m[3]), int(m[4]), int(m[5])]
            elif radios: in_wifi = False
    eth = {}
    # NSS eth0 table values: tx offloaded, via host, rx offloaded, to host.
    m = re.search(r"^\s*eth0\s+\d+\s+\d+\s+(\d+)\s+\([^)]*\)\s+(\d+)\s+(\d+)\s+\([^)]*\)\s+(\d+)", text, re.M)
    if m: eth["eth0_nss_tx_offloaded"], eth["eth0_nss_tx_host"], eth["eth0_nss_rx_offloaded"], eth["eth0_nss_rx_host"] = map(int,m.groups())
    dsa={}
    section=False
    for line in text.splitlines():
        if "DSA ports:" in line: section=True; continue
        if section:
            m=re.match(r"\s*(wan|lan1|lan2|lan3|lan4)\s+\w+\s+(\d+)\s+(\d+)",line)
            if m: dsa[m[1]]=[int(m[2]),int(m[3])]
            elif dsa: section=False
    values={k:v for k,v in counters.items()}
    return {"meta":meta,"cpu":cpu,"softirq":softirq,"radios":radios,"eth":eth,"dsa":dsa,"counters":values,
            "uptime_s":one(r"^uptime_s=([\d.]+)",float),"mem_available_kb":one(r"^MemAvailable:\s+(\d+) kB",int),
            "mem_free_kb":one(r"^MemFree:\s+(\d+) kB",int),"slab_kb":one(r"^Slab:\s+(\d+) kB",int),
            "sreclaimable_kb":one(r"^SReclaimable:\s+(\d+) kB",int),"sunreclaim_kb":one(r"^SUnreclaim:\s+(\d+) kB",int),
            "fw_recovery_events":one(r"^fw_recovery_events=(\d+)",int),"completion_errors":one(r"^completion_errors=(\d+)",int),
            "alloc_failures":one(r"^alloc_failures=(\d+)",int)}

def main(snapshots, outdir):
    outdir.mkdir(parents=True,exist_ok=True); rows=[]; details=[]
    for side in ("off","on"):
        for band in ("2p4","5g"):
            for n in range(1,4):
                stem=(f"{band}" if side=="off" else f"on-{band}-r1")
                if side=="off": b=snapshots/side/f"{band}_before{n}.txt"; a=snapshots/side/f"{band}_after{n}.txt"
                else: b=snapshots/side/f"{stem}-before{n}.txt"; a=snapshots/side/f"{stem}-after{n}.txt"
                before,after=parse(b),parse(a); dt=(after["uptime_s"]-before["uptime_s"]) if before["uptime_s"] is not None and after["uptime_s"] is not None else None
                row={"side":side,"band":band,"run":n,"before":b.name,"after":a.name,"interval_s":dt,
                     "cpu0_util_pct":None,"cpu0_softirq_pct":None,"cpu1_util_pct":None,"cpu1_softirq_pct":None,
                     "memavail_before_kb":before["mem_available_kb"],"memavail_after_kb":after["mem_available_kb"],
                     "slab_before_kb":before["slab_kb"],"slab_after_kb":after["slab_kb"],
                     "fw_recovery_delta":None,"completion_error_delta":None,"alloc_failure_delta":None,
                     "ocm_alloc_fail_payload_delta":None,"ocm_alloc_fail_nopayload_delta":None,
                     "ddr_alloc_fail_payload_delta":None,"ddr_alloc_fail_nopayload_delta":None,
                     "per_radio_deltas":{},"gmac_rx_offloaded_delta":None,"gmac_rx_host_delta":None,"wan_rx_packets_delta":None,
                     "lan1_tx_packets_delta":None,"gmac_excess_rx_packets":None,"gmac_lan1_ratio":None,
                     "throughput":"UNAVAILABLE: no valid timed traffic measurement interval"}
                for core in ("cpu0","cpu1"):
                    x,y=before["cpu"].get(core),after["cpu"].get(core)
                    if x and y and len(x)>=8 and len(y)>=8:
                        ds=[v-u for u,v in zip(x,y)]; total=sum(ds); idle=ds[3]+ds[4]
                        row[f"{core}_util_pct"]=100*(total-idle)/total if total>0 else None
                        row[f"{core}_softirq_pct"]=100*ds[6]/total if total>0 else None
                for key,outkey in [("fw_recovery_events","fw_recovery_delta"),("completion_errors","completion_error_delta"),("alloc_failures","alloc_failure_delta")]:
                    if before[key] is not None and after[key] is not None: row[outkey]=after[key]-before[key]
                for source,outkey in [("n2h_pbuf_ocm_alloc_fail_payload","ocm_alloc_fail_payload_delta"),("n2h_pbuf_ocm_alloc_fail_nopayload","ocm_alloc_fail_nopayload_delta"),("n2h_pbuf_def_alloc_fail_payload","ddr_alloc_fail_payload_delta"),("n2h_pbuf_def_alloc_fail_nopayload","ddr_alloc_fail_nopayload_delta")]:
                    pref="/sys/kernel/debug/qca-nss-drv/stats/n2h|"
                    x=before["counters"].get(pref+source); y=after["counters"].get(pref+source)
                    if x is not None and y is not None: row[outkey]=y-x
                for radio in sorted(set(before["radios"]) & set(after["radios"])):
                    x,y=before["radios"][radio],after["radios"][radio]
                    row["per_radio_deltas"][radio]={"tx_sent":y[0]-x[0],"rx_reo":y[1]-x[1],"rx_delivered":y[2]-x[2]}
                if not row["per_radio_deltas"]: row["per_radio_deltas"]="UNAVAILABLE: no indexed per-radio rows in these captures"
                if before["eth"] and after["eth"] and "eth0_nss_rx_offloaded" in before["eth"] and "eth0_nss_rx_offloaded" in after["eth"]:
                    row["gmac_rx_offloaded_delta"]=after["eth"]["eth0_nss_rx_offloaded"]-before["eth"]["eth0_nss_rx_offloaded"]
                    row["gmac_rx_host_delta"]=after["eth"]["eth0_nss_rx_host"]-before["eth"]["eth0_nss_rx_host"]
                row["wan_rx_packets_delta"]=(after["dsa"].get("wan",[None,None])[1]-before["dsa"].get("wan",[None,None])[1]) if "wan" in before["dsa"] and "wan" in after["dsa"] else None
                row["lan1_tx_packets_delta"]=(after["dsa"].get("lan1",[None,None])[0]-before["dsa"].get("lan1",[None,None])[0]) if "lan1" in before["dsa"] and "lan1" in after["dsa"] else None
                if row["gmac_rx_offloaded_delta"] is not None and row["wan_rx_packets_delta"] is not None:
                    row["gmac_excess_rx_packets"]=row["gmac_rx_offloaded_delta"]+(row["gmac_rx_host_delta"] or 0)-row["wan_rx_packets_delta"]
                if row["gmac_excess_rx_packets"] is not None and row["lan1_tx_packets_delta"]:
                    row["gmac_lan1_ratio"]=row["gmac_excess_rx_packets"]/row["lan1_tx_packets_delta"]
                details.append({"run":row,"before":before,"after":after})
                rows.append(row)
    (outdir/"per-run.json").write_text(json.dumps(details,indent=2,sort_keys=True)+"\n")
    with (outdir/"per-run.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    return rows

if __name__=="__main__":
    if len(sys.argv)!=3: raise SystemExit("usage: analyze_r1_snapshots.py SNAPSHOT_ROOT OUTPUT_DIR")
    rows=main(Path(sys.argv[1]),Path(sys.argv[2]));print(f"analyzed_pairs={len(rows)}")
