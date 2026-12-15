"""Consistency checks for generated R1 analysis artifacts."""
import csv, json, math, sys
from pathlib import Path

p=Path(sys.argv[1]); rows=list(csv.DictReader((p/'per-run.csv').open())); data=json.loads((p/'per-run.json').read_text())
assert len(rows)==len(data)==12
for r,item in zip(rows,data):
    run,b,a=item['run'],item['before'],item['after']
    assert (r['side'],r['band'],int(r['run']))==(run['side'],run['band'],run['run'])
    assert math.isclose(float(r['interval_s']),a['uptime_s']-b['uptime_s'],abs_tol=1e-8)
    for core in ('cpu0','cpu1'):
        d=[y-x for x,y in zip(b['cpu'][core],a['cpu'][core])]; total=sum(d)
        assert math.isclose(float(r[f'{core}_util_pct']),100*(total-d[3]-d[4])/total,abs_tol=1e-9)
    k='/sys/kernel/debug/qca-nss-drv/stats/n2h|n2h_pbuf_ocm_alloc_fail_payload'
    assert int(r['ocm_alloc_fail_payload_delta'])==a['counters'][k]-b['counters'][k]
    if r['side']=='on' and r['band']=='5g':
        excess=int(r['gmac_rx_offloaded_delta'])+int(r['gmac_rx_host_delta'])-int(r['wan_rx_packets_delta'])
        assert excess==int(r['gmac_excess_rx_packets'])
        assert math.isclose(float(r['gmac_lan1_ratio']),excess/int(r['lan1_tx_packets_delta']),abs_tol=1e-12)
print('PASS: 12 CSV/JSON pairs; CPU, interval, OCM, and target ratios recomputed')
