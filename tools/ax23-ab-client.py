#!/usr/bin/env python3
"""Run one read-only, Linux-client iperf3 and latency A/B measurement."""

import argparse
import json
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import time


RTT = re.compile(r"\btime[=<]([0-9.]+)\s*ms\b")


def latency(text):
    in_order = [float(value) for value in RTT.findall(text)]
    samples = sorted(in_order)
    if not samples:
        return {"samples": 0, "p50_ms": None, "p95_ms": None,
                "p99_ms": None, "max_ms": None, "loss_percent": None}
    sent = re.search(r"(\d+) packets transmitted, (\d+) received", text)
    loss = None if not sent or not int(sent[1]) else round(
        100 * (1 - int(sent[2]) / int(sent[1])), 2)
    percentile = lambda q: samples[min(len(samples) - 1, (len(samples) * q + 99) // 100 - 1)]
    return {"samples": len(samples), "p50_ms": percentile(50),
            "p95_ms": percentile(95), "p99_ms": percentile(99),
            "max_ms": max(samples), "loss_percent": loss,
            "consecutive_rtt_delta_mean_ms": statistics.mean(
                abs(a - b) for a, b in zip(in_order, in_order[1:])) if len(in_order) > 1 else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, help="iperf3 server across the routed path")
    parser.add_argument("--port", type=int, default=5201,
                        help="iperf3 port; use separate server ports for simultaneous clients")
    parser.add_argument("--latency-target", help="ping target; defaults to server")
    parser.add_argument("--variant", required=True)
    parser.add_argument("--path", required=True, help="e.g. 5g-to-wan or wan-to-5g")
    parser.add_argument("--run", required=True, help="unique repetition label")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--streams", type=int, default=4)
    parser.add_argument("--reverse", action="store_true", help="server sends to client")
    parser.add_argument("--udp-bps", help="optional UDP offered rate, e.g. 100M")
    parser.add_argument("--start-at-epoch", type=float,
                        help="optional common UTC epoch for synchronized multi-client runs")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.seconds < 10 or args.streams < 1 or args.streams > 16 or not 1 <= args.port <= 65535:
        parser.error("seconds must be >=10, streams 1..16 and port 1..65535")
    ping_target = args.latency_target or args.server
    idle_cmd = ["ping", "-n", "-D", "-i", "0.2", "-c", "30", ping_target]
    loaded_cmd = ["ping", "-n", "-D", "-i", "0.2", "-w", str(args.seconds + 2), ping_target]
    iperf_cmd = ["iperf3", "-c", args.server, "-p", str(args.port), "-J", "-t", str(args.seconds),
                 "-P", str(args.streams)]
    if args.reverse:
        iperf_cmd.append("-R")
    if args.udp_bps:
        iperf_cmd.extend(["-u", "-b", args.udp_bps])
    if args.dry_run:
        print(json.dumps({"idle_ping": idle_cmd, "loaded_ping": loaded_cmd,
                          "throughput": iperf_cmd}, indent=2))
        return 0
    if sys.platform != "linux" or not all(shutil.which(x) for x in ("ping", "iperf3")):
        parser.error("run on a Linux client with ping and iperf3 installed")
    args.output.mkdir(parents=True, exist_ok=True)
    stem = f"{args.variant}-{args.path}-{args.run}"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", stem):
        parser.error("variant, path and run must contain only letters, digits, dot, underscore or dash")
    results = {}
    idle = subprocess.run(idle_cmd, capture_output=True, text=True, timeout=30)
    (args.output / f"{stem}-idle-ping.txt").write_text(idle.stdout + idle.stderr)
    results["idle_latency"] = latency(idle.stdout)
    if args.start_at_epoch is not None:
        if time.time() > args.start_at_epoch:
            parser.error("start-at-epoch has already passed after idle latency measurement")
        time.sleep(max(0, args.start_at_epoch - time.time() - 0.5))
    with subprocess.Popen(loaded_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True) as ping_process:
        time.sleep(0.5)
        throughput = subprocess.run(iperf_cmd, capture_output=True, text=True,
                                    timeout=args.seconds + 30)
        ping_out, ping_err = ping_process.communicate(timeout=args.seconds + 8)
    (args.output / f"{stem}-loaded-ping.txt").write_text(ping_out + ping_err)
    (args.output / f"{stem}-iperf3.json").write_text(throughput.stdout)
    results["loaded_latency"] = latency(ping_out)
    results["iperf_exit"] = throughput.returncode
    try:
        data = json.loads(throughput.stdout)
        end = data["end"]
        receiver = end.get("sum_received") or end.get("sum") or {}
        results["receiver_goodput_mbps"] = receiver.get("bits_per_second", 0) / 1e6
        results["tcp_retransmits"] = end.get("sum_sent", {}).get("retransmits")
        results["udp_jitter_ms"] = receiver.get("jitter_ms")
        results["udp_lost_packets"] = receiver.get("lost_packets")
        results["udp_packets"] = receiver.get("packets")
        results["iperf_error"] = data.get("error")
    except (ValueError, KeyError) as error:
        results["iperf_error"] = str(error) + ": " + throughput.stderr[-500:]
    results["parameters"] = {"variant": args.variant, "path": args.path,
                             "run": args.run, "seconds": args.seconds,
                             "streams": args.streams, "port": args.port,
                             "start_at_epoch": args.start_at_epoch, "reverse": args.reverse,
                             "udp_bps": args.udp_bps}
    (args.output / f"{stem}-summary.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 0 if throughput.returncode == 0 and not results.get("iperf_error") else 1


if __name__ == "__main__":
    sys.exit(main())
