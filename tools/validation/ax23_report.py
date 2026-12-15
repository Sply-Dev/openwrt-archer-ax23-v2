#!/usr/bin/env python3
"""AX21/AX23 validation evidence analysis and report generator (host side, offline).

Subcommands (all read files only, never contact a router):
  uart LOG              structure a RAM-test UART log: stages, memory, QMI, radios
  qmi LOG DTS           check every logged QMI segment against the DTS reservations
  memory CSV            classify a soak CSV from `ax23-validate.sh soak`
  memtrace CSV [TOL]    classify an idle/burst/idle series from `ax23-memtrace.sh sample`
  memdelta LOG          meminfo deltas between dumps of a console log, unclassified remainder
  r1compare OFF ON      ramtest-3 R1 OFF/ON evidence dirs: throughput, latency, memory, CPU, stability
  bench DIR             median/range/outliers of ax23-ab-client.py summaries
  offload BEFORE AFTER  counter deltas between two `ax23-validate.sh E` snapshots
  r1telemetry BEFORE AFTER schema-aware R1 raw telemetry comparison (INCONCLUSIVE)
  report DIR            Markdown report over every *.txt/*.csv/*.log in DIR
  redact FILE           print FILE with MACs, IPs, SSIDs and keys masked

Rules: missing data is reported as UNAVAILABLE/UNKNOWN, never inferred. Values
are labelled "measured" only when read from a log line that printed them.
"""
import json
import ipaddress
import re
import statistics
import subprocess
import sys
from pathlib import Path

MAC = re.compile(r"\b([0-9a-fA-F]{1,2}:){5}[0-9a-fA-F]{1,2}\b")
IPV4 = re.compile(r"\b(?!0\.0\.0\.0\b)(\d{1,3}\.){3}\d{1,3}\b")
IPV6_CANDIDATE = re.compile(r"(?<![A-Za-z0-9_])[0-9a-fA-F:.]*:[0-9a-fA-F:.]+(?:%[A-Za-z0-9_.-]+)?(?![A-Za-z0-9_])")
SECRET = re.compile(r"^(\s*\S*\.(?:ssid|key|password|sae_password|wpa_psk|auth_secret)\s*[=:]\s*).*$", re.I | re.M)
TS = re.compile(r"^\[\s*(\d+\.\d+)\]\s*")
ATH = re.compile(r"ath11k (\S+): (.*)$")


def redact(text):
    def mask_ipv6(match):
        candidate = match.group(0)
        try:
            ipaddress.IPv6Address(candidate)
        except ValueError:
            return candidate
        return "<IPv6>"

    text = SECRET.sub(r"\1<redacted>", text)
    text = MAC.sub("xx:xx:xx:xx:xx:xx", text)
    text = IPV6_CANDIDATE.sub(mask_ipv6, text)
    return IPV4.sub("x.x.x.x", text)


def strip(line):
    line = line.rstrip("\r\n")
    i = line.find("[")
    if i > 0 and TS.match(line[i:]):  # console prompt interleaved before a kernel line
        line = line[i:]
    return line


# ------------------------------------------------------------------ uart
MEMKEYS = ("MemTotal", "MemFree", "MemAvailable", "Shmem", "Slab", "SReclaimable", "SUnreclaim", "VmallocUsed", "Cached")


def meminfo_blocks(lines):
    """Every /proc/meminfo dump: the command line that preceded it and its values."""
    out, cur, ctx = [], None, ""
    for n, raw in enumerate(lines, 1):
        line = raw.rstrip("\r\n")
        if line.startswith("root@") and "#" in line:
            ctx = line.split("#", 1)[1].strip()
        m = re.match(r"^(\w[\w()]*):\s+(\d+) kB$", line)
        if m and m.group(1) == "MemTotal":
            cur = {"line": n, "command": ctx, "values": {}}
            out.append(cur)
        if m and cur is not None and m.group(1) in MEMKEYS:
            cur["values"][m.group(1)] = int(m.group(2))
    return out


def buddy(lines):
    return [(n, [int(x) for x in l.split()[4:]]) for n, l in enumerate(lines, 1) if l.startswith("Node 0, zone")]


def qmi_segments(lines):
    req, alloc, notes = {}, {}, {}
    seen = set()
    for raw in lines:
        line = strip(raw)
        m = ATH.search(line)
        if not m:
            continue
        dev, msg = m.groups()
        key = (dev, msg)
        if key in seen:  # the UART log repeats dmesg dumps; count each line once
            continue
        seen.add(key)
        r = re.match(r"qmi mem seg type (\d+) size (\d+)$", msg)
        if r:
            req.setdefault(dev, []).append((int(r[1]), int(r[2])))
        a = re.match(r"qmi req mem_seg\[(\d+)\] 0x([0-9a-f]+) (\d+) (\d+)$", msg)
        if a:
            alloc.setdefault(dev, []).append((int(a[1]), int(a[2], 16), int(a[3]), int(a[4])))
        if "ignore invalid mem req type" in msg or "failed to get reserved memory region" in msg:
            notes.setdefault(dev, []).append(msg)
    return req, alloc, notes


def uart(path):
    lines = Path(path).read_text(errors="replace").splitlines()
    res = {"file": str(path), "lines": len(lines)}
    res["meminfo"] = meminfo_blocks(lines)
    res["buddyinfo"] = buddy(lines)
    req, alloc, notes = qmi_segments(lines)
    res["qmi"] = {d: {"requested": req.get(d, []), "allocated": alloc.get(d, []), "notes": notes.get(d, [])}
                  for d in sorted(set(req) | set(alloc))}
    text = "\n".join(lines)
    res["remoteproc"] = re.findall(r"\[\s*([\d.]+)\] remoteproc remoteproc0: (powering up q6wcss|remote processor q6wcss is now up)", text)
    res["fw_build"] = sorted(set(re.findall(r"fw_build_id (\S+)", text)))
    res["nss_fw"] = sorted(set(re.findall(r"firmware (NSS\.FW\.[\w.-]+)", text)))
    res["phys"] = sorted(set(re.findall(r"^(phy\d+): (\S+\.wifi)$", text, re.M)))
    res["switch"] = sorted(set(re.findall(r"found an (RTL\w+-?\w*) switch", text)))
    res["mtd_ro"] = len(re.findall(r"^mtd\d+ \S+ flags=0x0 ro$", text, re.M))
    res["oops"] = len(re.findall(r"Oops|BUG:|Kernel panic|Call trace", text))
    return res


def memory_stages(res):
    """Label meminfo dumps: before ath11k (M1 candidate) and after (M2 candidate)."""
    blocks = [b for b in res["meminfo"] if b["command"].startswith("cat /proc/meminfo")]
    return blocks


def cmd_uart(args):
    res = uart(args[0])
    blocks = memory_stages(res)
    print(json.dumps({k: v for k, v in res.items() if k != "meminfo"}, indent=1, default=str))
    print("meminfo dumps (measured, in log order):")
    for b in blocks:
        v = b["values"]
        print(f"  line {b['line']}: " + ", ".join(f"{k}={v[k]}" for k in MEMKEYS if k in v))
    if len(blocks) >= 2:
        a, b = blocks[0]["values"], blocks[1]["values"]
        print("delta second-first (kB): " + ", ".join(f"{k}={b[k]-a[k]:+d}" for k in MEMKEYS if k in a and k in b))
    return 0


# ------------------------------------------------------------------ qmi
def dts_regions(dts_text):
    regs, ph = {}, {}
    for m in re.finditer(r"\n\s*([\w-]+)@([0-9a-f]+) \{(.*?)\n\s*\};", dts_text, re.S):
        name, body = m.group(1), m.group(3)
        r = re.search(r"reg = <0x0+ (0x[0-9a-f]+) 0x0+ (0x[0-9a-f]+)>", body)
        if not r or "no-map" not in body:
            continue
        start, size = int(r[1], 16), int(r[2], 16)
        regs[name] = (start, size)
        p = re.search(r"phandle = <(0x[0-9a-f]+)>", body)
        if p:
            ph[int(p[1], 16)] = name
    return regs, ph


def dts_wifi(dts_text, ph):
    out = {}
    for m in re.finditer(r"\n\s*wifi@([0-9a-f]+) \{(.*?)\n\t\t\};", dts_text, re.S):
        body = m.group(2)
        if 'status = "okay"' not in body:
            continue
        mr = re.search(r"memory-region = <([^>]*)>", body)
        nm = re.search(r"memory-region-names = ([^;]*);", body)
        if not mr or not nm:
            continue
        handles = [int(x, 16) for x in mr[1].split()]
        names = re.findall(r'"([^"]+)"', nm[1])
        out[m.group(1) + ".wifi"] = dict(zip(names, (ph.get(h, f"phandle-{h:#x}") for h in handles)))
    return out


TYPE_REGION = {2: "q6-region", 3: "m3-dump", 1: "HOST_DDR (region 0)", 4: "CALDB"}


def qmi_check(log, dts):
    text = Path(dts).read_text()
    regs, ph = dts_regions(text)
    wifi = dts_wifi(text, ph)
    req, alloc, notes = qmi_segments(Path(log).read_text(errors="replace").splitlines())
    rows, fails = [], 0
    names = sorted(regs, key=lambda n: regs[n][0])
    for a, b in zip(names, names[1:]):
        if regs[a][0] + regs[a][1] > regs[b][0]:
            rows.append(f"FAIL: reserved regions {a} and {b} overlap")
            fails += 1
    for dev in sorted(set(req) | set(alloc)):
        mapping = wifi.get(dev)
        if mapping is None:
            rows.append(f"FAIL: {dev}: no enabled wifi node with memory-region-names in the DTS")
            fails += 1
            continue
        got = {t: (pa, sz) for _, pa, sz, t in alloc.get(dev, [])}
        for t, sz in req.get(dev, []):
            rname = TYPE_REGION.get(t)
            label = mapping.get(rname) if rname in ("q6-region", "m3-dump") else None
            if t not in got:
                why = ("intentionally ignored by the driver (not a handled type)" if t not in TYPE_REGION
                       else f"not allocated: DT has no '{rname}' for this device" if label is None
                       else "requested but not allocated")
                status = "NOTE" if (t not in TYPE_REGION or (t == 3 and label is None)) else "FAIL"
                fails += status == "FAIL"
                rows.append(f"{status}: {dev}: type {t} size {sz}: {why}")
                continue
            pa, asz = got[t]
            if label is None or label not in regs:
                rows.append(f"FAIL: {dev}: type {t} at {pa:#x} has no named DT region to check against")
                fails += 1
                continue
            rs, rsz = regs[label]
            ok = rs <= pa and pa + asz <= rs + rsz and asz == sz
            align = "4 KiB-aligned" if pa % 4096 == 0 else "UNALIGNED"
            rows.append(f"{'PASS' if ok and pa % 4096 == 0 else 'FAIL'}: {dev}: type {t} size {sz} at {pa:#x}..{pa+asz-1:#x} "
                        f"inside {label} {rs:#x}..{rs+rsz-1:#x} ({rsz} bytes), {align}, offset {pa-rs:#x}")
            fails += not (ok and pa % 4096 == 0)
        for n in notes.get(dev, []):
            rows.append(f"NOTE: {dev}: {n}")
    lo = min(s for s, _ in regs.values() if s >= 0x4b000000) if regs else 0
    span = [n for n in names if regs[n][0] >= 0x4b000000]
    if span:
        end = max(regs[n][0] + regs[n][1] for n in span)
        gaps = [(a, b) for a, b in zip(span, span[1:]) if regs[a][0] + regs[a][1] != regs[b][0]]
        rows.append(f"INFO: WCSS/Q6 reservations {lo:#x}..{end-1:#x} = {(end-lo)//(1<<20)} MiB, "
                    + ("contiguous" if not gaps else f"gaps between {gaps}"))
    return rows, fails


def cmd_qmi(args):
    rows, fails = qmi_check(args[0], args[1])
    print("\n".join(rows))
    print(f"SUMMARY: failures={fails}")
    return 1 if fails else 0


# ------------------------------------------------------------------ memory soak
def slope(xs, ys):
    if len(xs) < 2 or len(set(xs)) < 2:
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def cmd_memory(args):
    rows = [l.split(",") for l in Path(args[0]).read_text().splitlines() if l and l[0].isdigit()]
    hdr = "utc,uptime_s,MemAvailable,MemFree,Shmem,Slab,SReclaimable,SUnreclaim,VmallocUsed,order10_free,temp_max_mC".split(",")
    data = [dict(zip(hdr, r)) for r in rows if len(r) == len(hdr)]
    if len(data) < 3:
        print("UNKNOWN: fewer than 3 complete samples; no trend is reported")
        return 2
    t = [float(d["uptime_s"]) / 3600 for d in data]
    out = {}
    for k in ("MemAvailable", "Shmem", "SReclaimable", "SUnreclaim", "VmallocUsed", "order10_free"):
        try:
            ys = [float(d[k]) for d in data]
        except ValueError:
            out[k] = None
            continue
        out[k] = slope(t, ys)
    hours = t[-1] - t[0]
    print(f"samples={len(data)} span_h={hours:.2f} (slopes in kB/h, order10 in blocks/h; least squares, measured inputs)")
    for k, v in out.items():
        print(f"  {k}: {'UNAVAILABLE' if v is None else f'{v:+.1f}'}")
    verdict = []
    su = out.get("SUnreclaim")
    if hours < 2:
        verdict.append("SHORT: under 2 h; trend is indicative only, not a leak verdict")
    if su is not None and su > 256 and hours >= 2:
        verdict.append("SUSPECT-LEAK: unreclaimable slab grows >256 kB/h over >=2 h; confirm with slabinfo")
    if out.get("SReclaimable") and out["SReclaimable"] > 0 and (su or 0) <= 256:
        verdict.append("CACHE: growth is reclaimable slab, not a leak by itself")
    if out.get("Shmem") and out["Shmem"] > 256:
        verdict.append("SHMEM-GROWTH: tmpfs/initramfs usage grows (logs or captures written to RAM?)")
    if out.get("order10_free") is not None and out["order10_free"] < 0:
        verdict.append("FRAGMENTATION: free 4 MiB blocks decline")
    print("VERDICT: " + ("; ".join(verdict) if verdict else "no sustained growth beyond thresholds in this window"))
    return 0


# ------------------------------------------------------------------ bench
def cmd_bench(args):
    groups = {}
    for f in sorted(Path(args[0]).glob("*-summary.json")):
        d = json.loads(f.read_text())
        p = d.get("parameters", {})
        key = (p.get("variant"), p.get("path"), p.get("streams"), p.get("reverse"), p.get("udp_bps"))
        groups.setdefault(key, []).append(d)
    print("| variant | path | streams | dir | udp | n | median Mbit/s | range | outliers | loaded p50 ms | loss % |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    rc = 0
    for key, runs in sorted(groups.items(), key=lambda kv: str(kv[0])):
        ok = [r for r in runs if r.get("iperf_exit") == 0 and not r.get("iperf_error")]
        v = sorted(r["receiver_goodput_mbps"] for r in ok)
        if len(v) < 3:
            print(f"| {key[0]} | {key[1]} | {key[2]} | {'down' if key[3] else 'up'} | {key[4] or '-'} | {len(v)} | INSUFFICIENT (<3 valid runs) | | | | |")
            rc = 2
            continue
        med = statistics.median(v)
        q = statistics.quantiles(v, n=4) if len(v) >= 4 else [v[0], med, v[-1]]
        iqr = q[2] - q[0]
        outl = [x for x in v if (len(v) >= 4 and (x < q[0] - 1.5 * iqr or x > q[2] + 1.5 * iqr)) or abs(x - med) > 0.2 * med]
        lat = [r["loaded_latency"]["p50_ms"] for r in ok if r.get("loaded_latency", {}).get("p50_ms") is not None]
        loss = [r["loaded_latency"]["loss_percent"] for r in ok if r.get("loaded_latency", {}).get("loss_percent") is not None]
        print(f"| {key[0]} | {key[1]} | {key[2]} | {'down' if key[3] else 'up'} | {key[4] or '-'} | {len(v)} | {med:.1f} | "
              f"{v[0]:.1f}-{v[-1]:.1f} | {', '.join(f'{x:.1f}' for x in outl) or 'none'} | "
              f"{statistics.median(lat) if lat else 'n/a'} | {max(loss) if loss else 'n/a'} |")
    return rc


# ------------------------------------------------------------------ offload verdict
# NSS stats block headers: "<<<<<<<<< INTERNAL: IPQ5018 >>>>>>>>>" as the
# driver prints them, and the older "<<+ INTERNAL: IPQ5018" capture form.
BLOCK = re.compile(r"^\s*<+\+?\s*(INTERNAL|ATTACH\s+\d+|PDEV\s+\d+|N2H\s+\d+)\s*:?\s*(.*?)\s*>*\s*$")
# A section header: "[/sys/...]" or a command label such as "[ethtool -S wan]".
SECTION = re.compile(r"^\[\s*([^\]\s][^\]]*?)\s*\]$")


def counters(text):
    out, sec, wifili_seen, soc = {}, "", False, ""
    for line in text.splitlines():
        m = SECTION.match(line)
        if m:
            path = m.group(1)
            if path.startswith("/"):
                sec = "/".join(path.rsplit("/", 2)[-2:]) + "."
                sec = sec.split("/", 1)[1] if sec.startswith("stats/") else sec
            else:
                sec = path + "."
            wifili_seen, soc = path.endswith("/stats/wifili"), ""
            continue
        bm = BLOCK.match(line) if wifili_seen else None
        if bm:
            # IPQ5018 and QCN6122 both label their counters wifili[0]_...:
            # the SoC block keeps them apart (legacy captures have none).
            kind = bm[1].split()
            if kind[0] == "INTERNAL":
                soc = "internal."
            elif kind[0] == "ATTACH":
                soc = f"attach{kind[1]}."
            continue
        if sec and re.match(r"^\s*\d+\s*$", line):  # single-value debugfs file
            out[sec.rstrip(".")] = int(line)
            continue
        if line.startswith("### "):
            sec = ""
            wifili_seen = False
        # NSS WIFILI stores an array index in the counter label. Preserve it as
        # a distinct radio/PDEV key; duplicate labels are not summed together.
        wm = re.match(r"\s*wifili\[(\d+)\]_(\w+)\s*=\s*(\d+)\b", line) if wifili_seen else None
        if wm:
            out[f"wifili.{soc}pdev{wm[1]}.{wm[2]}"] = int(wm[3])
        for k, v in re.findall(r"([A-Za-z_][\w./-]*)\s*(?:=|:)\s*(\d+)\b", line):
            if not (wifili_seen and k.startswith("wifili[")):
                out[sec + k] = int(v)
        m = re.match(r"^\s*(\S+)\s+linux_tx_packets=(\d+) linux_rx_packets=(\d+)", line)
        if m:
            out[f"host.{m[1]}.tx"], out[f"host.{m[1]}.rx"] = int(m[2]), int(m[3])
    return out


def offload_verdict(before, after):
    """Snapshot pair -> ("INCONCLUSIVE", "<CLASS>: reason", deltas).

    Two snapshots of aggregate counters cannot attribute a flow to the Wi-Fi
    NSS path: wifili counts every radio packet the NSS sees, and ECM's
    accelerated_count is a gauge over all connections. The verdict is
    therefore always INCONCLUSIVE; the class says what the counters showed:
    WIFILI-ACTIVITY, NO-WIFILI-ACTIVITY, COUNTERS-MISSING or COUNTER-RESET.
    Flow ownership needs the specific ECM rule and its byte deltas."""
    b, a = counters(before), counters(after)
    d = {k: a[k] - b[k] for k in a if k in b and a[k] != b[k]}
    # Only complete, paired payload counters provide activity evidence.
    # Empty/missing WIFILI blocks (common in OFF captures) stay absent, never 0.
    payload = ("tx_enqueue", "tx_sent_count", "tx_dequeue", "rx_deliverd")
    keys = {k for k in a.keys() & b.keys()
            if re.match(r"wifili\.(?:internal\.|attach\d+\.)?pdev\d+\.", k) and k.rsplit(".", 1)[-1] in payload}
    # Older captures use flat aggregate packet labels. Keep their historical
    # activity classification for compatibility; they still cannot identify a radio.
    if not keys:
        keys = {k for k in ("wifili.rx_pkts", "wifili.tx_pkts", "wifili.rx_packets", "wifili.tx_packets")
                if k in a and k in b}
    paired = keys
    gauges = [k for k in a.keys() & b.keys() if k.endswith("/accelerated_count")]
    if not paired or not gauges:
        return "INCONCLUSIVE", "COUNTERS-MISSING: matching wifili packet counters and ECM gauges required in both captures", d
    if any(a[k] < b[k] for k in paired):
        return "INCONCLUSIVE", "COUNTER-RESET: a wifili packet counter decreased between captures", d
    if any(a[k] > b[k] for k in paired):
        n = sum(a[k] - b[k] for k in paired)
        return "INCONCLUSIVE", (f"WIFILI-ACTIVITY: wifili packet counters advanced (+{n}); aggregate activity is not "
                                "flow attribution: check the test flow's ECM rule and byte deltas"), d
    return "INCONCLUSIVE", "NO-WIFILI-ACTIVITY: the paired wifili packet counters did not advance", d


def r1_snapshot(text):
    """Parse an E snapshot without collapsing radio/PDEV counter identities."""
    meta = dict(re.findall(r"^([a-z][a-z0-9_]*)=(.*)$", text, re.M))
    sections, section, identity, attachment, core = {}, "", "", "", None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        sm = SECTION.match(line)
        if sm:
            section, identity, attachment, core = sm[1], "", "", None
            continue
        if not section:
            continue
        # cpu_load_ubi: "Core 0:", "Min Avg Max", then " 1%  9%  30%".
        cm = re.match(r"^Core\s+(\d+):\s*$", line)
        if cm:
            core = cm[1]
            continue
        pm = re.match(r"^\s*(\d+)%\s+(\d+)%\s+(\d+)%\s*$", line)
        if pm and core is not None and i and re.match(r"^\s*Min\s+Avg\s+Max\s*$", lines[i - 1]):
            for name, v in zip(("min", "avg", "max"), pm.groups()):
                sections[f"{section}|core{core}|{name}_percent"] = int(v)
            continue
        im = BLOCK.match(line)
        if im:
            kind, detail = im.groups()
            kind = kind.strip()
            kind = " ".join(kind.split())
            if kind.startswith("N2H"):
                attachment = identity = kind
                continue
            if kind.startswith("ATTACH") or kind == "INTERNAL":
                attachment = f"{kind} {detail.strip()}".strip()
                identity = attachment
            else:
                identity = " / ".join(x for x in (attachment, f"{kind} {detail.strip()}".strip()) if x)
            continue
        cm = re.match(r"\s*([A-Za-z_][\w.\[\]-]*)\s*(?:=|:)\s*(\d+)\b", line)
        if cm:
            # Legacy indexed labels are retained as their own PDEV, while v2
            # block headers supply the stable INTERNAL/ATTACH/PDEV identity.
            key = f"{section}|{identity}|{cm[1]}" if identity else f"{section}|{cm[1]}"
            sections[key] = int(cm[2])
    meta["firmware_build_ids"] = ",".join(sorted(set(re.findall(r"fw_build_id\s+(\S+)", text))))
    unavailable = {"", "UNAVAILABLE", "OPERATOR-SUPPLIED-MISSING", "UNKNOWN"}
    meta = {key: value for key, value in meta.items()
            if value.strip() not in unavailable and not value.strip().startswith("UNAVAILABLE:")}
    return meta, sections


def r1_pair(before, after):
    """Return a conservative, detailed comparison of a matched capture pair."""
    bm, b = r1_snapshot(before)
    am, a = r1_snapshot(after)
    problems, rows = [], []
    for key in ("board", "source_revision", "fit_sha256", "firmware_build_ids", "capture_schema_version"):
        x, y = bm.get(key), am.get(key)
        if x and y and x != y:
            label = {"capture_schema_version": "schema", "firmware_build_ids": "firmware/build identity"}.get(key, key)
            problems.append(f"{label} mismatch")
        elif not x or not y:
            label = {"capture_schema_version": "schema", "firmware_build_ids": "firmware/build identity"}.get(key, key)
            rows.append(f"{label}: UNAVAILABLE (not recorded in both captures)")
    try:
        if float(am["uptime_s"]) < float(bm["uptime_s"]):
            problems.append("uptime decreased; reboot/reset context differs")
    except (KeyError, ValueError):
        rows.append("uptime continuity: UNAVAILABLE")
    if problems:
        rows.append("counter deltas: WITHHELD because capture identity/uptime checks failed")
        return "INCONCLUSIVE", "; ".join(problems), rows
    for key in sorted(set(a) | set(b)):
        if key not in a or key not in b:
            rows.append(f"{key}: UNAVAILABLE in {'after' if key not in a else 'before'} capture")
        else:
            delta = a[key] - b[key]
            state = "COUNTER-RESET" if delta < 0 else f"{delta:+d}"
            rows.append(f"{key}: {b[key]} -> {a[key]} ({state})")
    verdict = "INCONCLUSIVE"
    reason = "; ".join(problems) if problems else "aggregate counters do not establish flow ownership"
    return verdict, reason, rows


def cmd_r1telemetry(args):
    before, after = (Path(p).read_text(errors="replace") for p in args)
    verdict, why, rows = r1_pair(before, after)
    print(f"VERDICT: {verdict}: {why}")
    for row in rows:
        print("  " + row)
    return 2


def cmd_offload(args):
    v, why, d = offload_verdict(Path(args[0]).read_text(), Path(args[1]).read_text())
    print(f"VERDICT: {v}: {why}")
    for k in sorted(d):
        print(f"  {k}: {d[k]:+d}")
    return 2  # snapshots alone cannot establish flow ownership


# ------------------------------------------------------------------ memtrace / memdelta
UNTRACKED_SUB = ("MemFree", "Cached", "Buffers", "AnonPages", "Slab", "KernelStack", "PageTables", "VmallocUsed", "Percpu")
DELTA_KEYS = ("MemAvailable", "MemFree", "untracked", "Slab", "SReclaimable", "SUnreclaim", "AnonPages", "Shmem",
              "KernelStack", "VmallocUsed")


def untracked(v):
    """Pages owned by the kernel that meminfo does not classify (page-backed skbs, page_pool, alloc_page)."""
    if "MemTotal" not in v or any(k not in v for k in UNTRACKED_SUB if k != "Buffers"):
        return None
    return v["MemTotal"] - sum(v.get(k, 0) for k in UNTRACKED_SUB)


def cmd_memdelta(args):
    """Deltas between consecutive /proc/meminfo dumps of a UART/console log, with the unclassified remainder."""
    blocks, cur, ctx = [], None, ""
    for n, raw in enumerate(Path(args[0]).read_text(errors="replace").splitlines(), 1):
        line = raw.rstrip("\r")
        if line.startswith("root@") and "#" in line:
            ctx = line.split("#", 1)[1].strip()
        m = re.match(r"^\s*(\w[\w()]*):\s+(\d+) kB$", line)
        if not m:
            continue
        if m.group(1) == "MemTotal":
            cur = {"line": n, "command": ctx, "v": {}}
            blocks.append(cur)
        if cur is not None:
            cur["v"][m.group(1)] = int(m.group(2))
    if len(blocks) < 2:
        print("UNKNOWN: fewer than two meminfo dumps")
        return 2
    for b in blocks:
        b["v"]["untracked"] = untracked(b["v"])
    print("| dump (line) | " + " | ".join(DELTA_KEYS) + " |")
    print("|---|" + "---|" * len(DELTA_KEYS))
    for b in blocks:
        print(f"| {b['line']} | " + " | ".join('n/a' if b['v'].get(k) is None else str(b['v'][k]) for k in DELTA_KEYS) + " |")
    for a, b in zip(blocks, blocks[1:]):
        d = {k: (b["v"][k] - a["v"][k]) if a["v"].get(k) is not None and b["v"].get(k) is not None else None
             for k in DELTA_KEYS}
        print(f"\nDELTA line {a['line']} -> {b['line']} (kB, measured inputs):")
        for k in DELTA_KEYS:
            print(f"  {k}: {'n/a' if d[k] is None else f'{d[k]:+d}'}")
        if d["MemFree"] is not None and d["untracked"] is not None and d["MemFree"] < 0:
            share = 100.0 * d["untracked"] / -d["MemFree"]
            print(f"  unclassified share of the MemFree drop: {share:.0f}% "
                  "(page-backed buffers outside slab/anon/cache: candidate pools, not a leak verdict)")
    return 0


def _segments(rows):
    segs = []
    for r in rows:
        if not segs or segs[-1]["phase"] != r["phase"]:
            segs.append({"phase": r["phase"], "rows": []})
        segs[-1]["rows"].append(r)
    return segs


def _tail_median(seg, key):
    vals = []
    for r in seg["rows"][-max(1, len(seg["rows"]) // 3):]:
        try:
            vals.append(float(r[key]))
        except (KeyError, TypeError, ValueError):
            pass
    return statistics.median(vals) if vals else None


def cmd_memtrace(args):
    """Classify a load/recovery series from `ax23-memtrace.sh sample` (phases idle0, burstN, idleN)."""
    lines = Path(args[0]).read_text(errors="replace").splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.startswith("uptime_s,phase,"))
    except StopIteration:
        print("UNKNOWN: no memtrace header")
        return 2
    hdr = lines[start].split(",")
    rows = [dict(zip(hdr, l.split(","))) for l in lines[start + 1:] if l and l[0].isdigit() and len(l.split(",")) == len(hdr)]
    segs = _segments(rows)
    idles = [s for s in segs if s["phase"].startswith("idle")]
    keys = ("MemAvailable", "untracked_kB", "nss_pool_kB", "Slab", "SUnreclaim", "SReclaimable", "AnonPages", "Shmem",
            "conntrack", "free_o8_up")
    print(f"samples={len(rows)} phases={' '.join(s['phase'] for s in segs)}")
    print("| phase | n | " + " | ".join(keys) + " |")
    print("|---|---|" + "---|" * len(keys))
    for s in segs:
        print(f"| {s['phase']} | {len(s['rows'])} | " + " | ".join(
            "n/a" if _tail_median(s, k) is None else f"{_tail_median(s, k):.0f}" for k in keys) + " |")
    stops = [l for l in lines if l.startswith("STOP:")]
    if stops:
        print("VERDICT: STOPPED: " + stops[-1])
        return 1
    avail = [_tail_median(s, "MemAvailable") for s in idles]
    if len(idles) < 3 or any(a is None for a in avail):
        print("VERDICT: INSUFFICIENT: need idle0 plus at least two post-burst idle phases")
        return 2
    steps = [b - a for a, b in zip(avail, avail[1:])]
    print("idle-to-idle MemAvailable steps (kB): " + ", ".join(f"{x:+.0f}" for x in steps))
    tol = float(args[1]) if len(args) > 1 else 1024.0
    first, later = steps[0], steps[1:]

    def attrib(a, b):
        out = []
        for k in ("untracked_kB", "nss_pool_kB", "Slab", "SUnreclaim", "SReclaimable", "AnonPages", "Shmem"):
            x, y = _tail_median(a, k), _tail_median(b, k)
            if x is not None and y is not None:
                out.append(f"{k} {y - x:+.0f}")
        return ", ".join(out)

    if len(later) >= 2 and all(x < -tol for x in later):
        verdict = f"LEAK-SUSPECT: MemAvailable keeps falling after every cycle (median {statistics.median(later):+.0f} kB/cycle)"
        rc = 1
    elif first < -tol and all(abs(x) <= tol for x in later):
        verdict = f"RETAINED-POOL: one-time {first:+.0f} kB after the first burst, flat (|step| <= {tol:.0f}) afterwards"
        rc = 0
    elif all(abs(x) <= tol for x in steps):
        verdict = "RECOVERED: idle MemAvailable returns within tolerance after each burst"
        rc = 0
    else:
        verdict = "MIXED: steps do not fit a pool or a steady leak; extend the series"
        rc = 2
    print("VERDICT: " + verdict)
    print("first-cycle attribution (kB, tail medians): " + attrib(idles[0], idles[1]))
    print("last-cycle attribution (kB, tail medians): " + attrib(idles[-2], idles[-1]))
    return rc


# ------------------------------------------------------------------ r1compare
STABILITY = {
    "oops/BUG": re.compile(r"Internal error: Oops|\bBUG: |Kernel panic"),
    "WARNING": re.compile(r"\bWARNING: CPU: |------------\[ cut here \]"),
    "firmware crash/recovery": re.compile(r"firmware crashed|start recovery|recovery started|wdog bite|q6v5 fatal error", re.I),
    "OOM/alloc failure": re.compile(r"Out of memory|oom-kill|page allocation failure", re.I),
    "NSS errors": re.compile(r"nss.*(timeout|timed out|failed|error)|nbuf_alloc_errors = [1-9]", re.I),
    "TX resource errors": re.compile(r"\b(full|dma_fail|fifo_full|invalid_release|unknown_fw|unknown_non_fw)=[1-9]"),
}


def _evidence(root):
    """Collect one side's evidence directory: bench summaries, memtrace CSVs, E snapshots, logs."""
    ev = {"bench": {}, "memtrace": [], "offload": [], "stability": {k: 0 for k in STABILITY}, "files": 0}
    for f in sorted(Path(root).rglob("*")):
        if not f.is_file():
            continue
        if f.name.endswith("-summary.json"):
            d = json.loads(f.read_text())
            p = d.get("parameters", {})
            if d.get("iperf_exit") == 0 and not d.get("iperf_error") and d.get("receiver_goodput_mbps") is not None:
                key = f"{p.get('path')} s{p.get('streams')} {'down' if p.get('reverse') else 'up'}" + \
                      (f" udp{p.get('udp_bps')}" if p.get("udp_bps") else "") + (f" v{p.get('family')}" if p.get("family") else "")
                ev["bench"].setdefault(key, []).append(d)
            ev["files"] += 1
            continue
        if f.suffix not in (".txt", ".log", ".csv"):
            continue
        ev["files"] += 1
        text = f.read_text(errors="replace")
        if text.startswith("uptime_s,phase,"):
            ev["memtrace"].append(text)
        for k, rx in STABILITY.items():
            ev["stability"][k] += len(rx.findall(text))
    for b in sorted(Path(root).rglob("*before*.txt")):
        a = b.with_name(b.name.replace("before", "after"))
        if a.exists():
            v, why, _ = offload_verdict(b.read_text(errors="replace"), a.read_text(errors="replace"))
            # Aggregate snapshot counters show activity, never flow ownership.
            ev["offload"].append(f"{b.stem}: {v} ({why.split(':', 1)[0]}, snapshot counters only)")
    return ev


def _mem_summary(texts):
    rows = []
    for t in texts:
        lines = t.splitlines()
        hdr = lines[0].split(",")
        rows += [dict(zip(hdr, l.split(","))) for l in lines[1:] if l and l[0].isdigit() and len(l.split(",")) == len(hdr)]
    if not rows:
        return None
    num = lambda r, k: float(r[k]) if r.get(k) not in (None, "") else None
    avail = [num(r, "MemAvailable") for r in rows if num(r, "MemAvailable") is not None]
    out = {"samples": len(rows), "min_avail": min(avail) if avail else None,
           "max_untracked": max((num(r, "untracked_kB") or 0) for r in rows)}
    burst = [r for r in rows if not r["phase"].startswith("idle")] or rows
    for c in ("cpu0", "cpu1"):
        b = [num(r, f"{c}_busy") for r in burst]
        t = [num(r, f"{c}_total") for r in burst]
        if len(b) >= 2 and None not in (b[0], b[-1], t[0], t[-1]) and t[-1] > t[0]:
            out[f"{c}_busy_pct"] = 100.0 * (b[-1] - b[0]) / (t[-1] - t[0])
    n0 = [num(r, "net_rx_cpu0") for r in burst]
    n1 = [num(r, "net_rx_cpu1") for r in burst]
    if len(n0) >= 2 and None not in (n0[0], n0[-1], n1[0], n1[-1]):
        d0, d1 = n0[-1] - n0[0], n1[-1] - n1[0]
        out["net_rx_cpu0_share"] = 100.0 * d0 / (d0 + d1) if d0 + d1 > 0 else None
    return out


def cmd_r1compare(args):
    """OFF vs ON evidence directories -> one Markdown comparison; never a pass/fail on its own."""
    off, on = _evidence(args[0]), _evidence(args[1])
    if not off["files"] or not on["files"]:
        print("UNKNOWN: an evidence directory is empty")
        return 2
    fmt = lambda x, u="": "n/a" if x is None else (f"{x:.1f}{u}" if isinstance(x, float) else f"{x}{u}")
    out = ["# ramtest-3 R1 OFF/ON comparison (offline, from captured evidence)", "",
           f"OFF: `{args[0]}` ({off['files']} files) | ON: `{args[1]}` ({on['files']} files)", "",
           "## Throughput and loaded latency (receiver goodput median over valid runs)", "",
           "| condition | OFF n | OFF Mbit/s | ON n | ON Mbit/s | change | OFF p95 ms | ON p95 ms |", "|---|---|---|---|---|---|---|---|"]
    for key in sorted(set(off["bench"]) | set(on["bench"])):
        cells = []
        for side in (off, on):
            runs = side["bench"].get(key, [])
            g = [r["receiver_goodput_mbps"] for r in runs]
            p95 = [r.get("loaded_latency", {}).get("p95_ms") for r in runs]
            p95 = [x for x in p95 if x is not None]
            cells.append((len(g), statistics.median(g) if len(g) >= 3 else None, statistics.median(p95) if len(p95) >= 3 else None))
        ch = f"{100.0 * (cells[1][1] - cells[0][1]) / cells[0][1]:+.1f}%" if cells[0][1] and cells[1][1] else "INSUFFICIENT (<3 runs)"
        out.append(f"| {key} | {cells[0][0]} | {fmt(cells[0][1])} | {cells[1][0]} | {fmt(cells[1][1])} | {ch} | {fmt(cells[0][2])} | {fmt(cells[1][2])} |")
    if not (off["bench"] or on["bench"]):
        out.append("| (no *-summary.json) | | | | | INSUFFICIENT | | |")
    mo, mn = _mem_summary(off["memtrace"]), _mem_summary(on["memtrace"])
    out += ["", "## Memory and CPU (ax23-memtrace.sh series; CPU over non-idle phases)", "",
            "| metric | OFF | ON |", "|---|---|---|"]
    for k, label, u in (("samples", "samples", ""), ("min_avail", "minimum MemAvailable", " kB"),
                        ("max_untracked", "max unclassified kernel pages", " kB"), ("cpu0_busy_pct", "CPU0 busy", " %"),
                        ("cpu1_busy_pct", "CPU1 busy", " %"), ("net_rx_cpu0_share", "NET_RX share on CPU0", " %")):
        out.append(f"| {label} | {fmt((mo or {}).get(k), u)} | {fmt((mn or {}).get(k), u)} |")
    out += ["", "## Acceleration evidence (E snapshot pairs *before*/*after*)", "",
            f"- OFF: {', '.join(off['offload']) or 'no snapshot pairs'}",
            f"- ON: {', '.join(on['offload']) or 'no snapshot pairs'}",
            "- Snapshot counters cannot prove flow ownership; ON acceleration needs the per-flow ECM rule and byte",
            "  deltas required by AX23-WIFI-NSS-AB-RUNBOOK.md.", "",
            "## Stability (matches in every captured .txt/.log/.csv)", "", "| class | OFF | ON |", "|---|---|---|"]
    for k in STABILITY:
        out.append(f"| {k} | {off['stability'][k]} | {on['stability'][k]} |")
    gaps = []
    if not (mo and mn):
        gaps.append("memory/CPU series missing on a side")
    if not any(len(v) >= 3 for v in off["bench"].values()) or not any(len(v) >= 3 for v in on["bench"].values()):
        gaps.append("fewer than 3 valid runs per condition on a side")
    if any(on["stability"][k] > off["stability"][k] for k in ("oops/BUG", "firmware crash/recovery", "OOM/alloc failure")):
        gaps.append("ON shows more critical stability events than OFF: stop rule applies")
    out += ["", "STATUS: " + ("COMPLETE (comparison only; gates are judged by the runbook)" if not gaps else "INCOMPLETE: " + "; ".join(gaps))]
    print(redact("\n".join(out)))
    return 0 if not gaps else 2


# ------------------------------------------------------------------ report
def cmd_report(args):
    root = Path(args[0])
    out = ["# AX23/AX21 validation evidence report", "",
           "Generated offline from files in the evidence directory. Every value is copied from a capture;",
           "missing items are listed as UNAVAILABLE. Identifiers are redacted.", ""]
    for f in sorted(root.iterdir()):
        if f.suffix not in (".txt", ".log", ".csv"):
            continue
        text = f.read_text(errors="replace")
        out.append(f"## {f.name}")
        res = re.findall(r"^PROFILE RESULT: (\w+)", text, re.M)
        if res:
            out.append(f"- profile result: **{res[-1]}**")
            for line in re.findall(r"^(FAIL|UNKNOWN): (.*)$", text, re.M):
                out.append(f"  - {line[0]}: {redact(line[1])}")
            mem = {k: v for k, v in re.findall(r"^(MemAvailable|MemFree|Slab|SUnreclaim|Shmem|VmallocUsed):\s+(\d+) kB", text, re.M)}
            if mem:
                out.append("- memory (kB, measured): " + ", ".join(f"{k} {v}" for k, v in mem.items()))
            un = re.findall(r"^UNAVAILABLE: (.*)$", text, re.M)
            if un:
                out.append("- unavailable interfaces: " + ", ".join(sorted(set(un))))
        elif "U-Boot" in text or "Booting Linux" in text:
            res = uart(f)
            blocks = memory_stages(res)
            out.append(f"- UART log: {res['lines']} lines, switch {res['switch'] or 'UNAVAILABLE'}, "
                       f"{res['mtd_ro']} read-only MTD lines, oops/BUG lines {res['oops']}")
            for b in blocks:
                out.append(f"  - meminfo at line {b['line']}: MemAvailable {b['values'].get('MemAvailable')} kB")
            for dev, q in res["qmi"].items():
                out.append(f"  - {dev}: requested {q['requested']}, allocated {[(i, hex(a), s, t) for i, a, s, t in q['allocated']]}")
        elif text.startswith("utc,uptime_s"):
            out.append("- soak CSV: run `ax23_report.py memory` for the trend verdict")
        out.append("")
    print(redact("\n".join(out)))
    return 0


def main(argv):
    cmds = {"uart": (cmd_uart, 1), "qmi": (cmd_qmi, 2), "memory": (cmd_memory, 1), "memtrace": (cmd_memtrace, 1), "memdelta": (cmd_memdelta, 1), "r1compare": (cmd_r1compare, 2), "bench": (cmd_bench, 1),
            "offload": (cmd_offload, 2), "r1telemetry": (cmd_r1telemetry, 2), "report": (cmd_report, 1),
            "redact": (lambda a: print(redact(Path(a[0]).read_text(errors="replace")), end="") or 0, 1)}
    if len(argv) >= 2 and argv[1] == "memtrace" and len(argv) == 4:
        return cmd_memtrace(argv[2:])
    if len(argv) < 2 or argv[1] not in cmds or len(argv) - 2 != cmds[argv[1]][1]:
        print(__doc__, file=sys.stderr)
        return 64
    return cmds[argv[1]][0](argv[2:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
