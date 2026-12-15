#!/usr/bin/env python3
"""Regression tests for the per-radio ath11k load verdict in ax23-ramboot-check.sh.

The base fixture is the ath11k/remoteproc dmesg excerpt of AX21 v5 Run #3
(ramtest-2, debug_mask=0x60). Every other case is derived from it by a small,
named mutation so that each one changes exactly one piece of evidence.
Shells: AX23_SHELLS="dash busybox-ash sh" (space separated; "busybox-ash"
runs `busybox ash`). Unavailable shells are reported and skipped, never passed.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CHECK = ROOT / "tools/ramtest/ax23-ramboot-check.sh"
FIX = HERE / "fixtures/ramboot-logcheck"
BASE = (FIX / "pass-run3-ax21v5-dmesg.txt").read_text().splitlines()
IPQ, QCN = "c000000.wifi", "b00a040.wifi"

FAILS = 0


def ok(cond, msg):
    global FAILS
    print(("PASS: " if cond else "FAIL: ") + msg)
    if not cond:
        FAILS += 1


def drop(lines, *needles):
    return [l for l in lines if not any(all(n in l for n in needle) for needle in needles)]


def replace(lines, needle, new):
    out, hit = [], False
    for l in lines:
        if all(n in l for n in needle) and not hit:
            out.extend(new)
            hit = True
        else:
            out.append(l)
    assert hit, needle
    return out


def k(dev, msg, ts="392.000000"):
    return f"[  {ts}] ath11k {dev}: {msg}"


def cut_after(lines, needle):
    for i, l in enumerate(lines):
        if all(n in l for n in needle):
            return lines[: i + 1]
    raise AssertionError(needle)


def only_dev(lines, dev):
    return [l for l in lines if "ath11k " not in l or f"ath11k {dev}:" in l]


CASES = {
    # name: (lines, expected_rc_kind, must_contain, must_not_contain)
    "run3-actual": (BASE, "ok", [f"PASS: ath11k {IPQ}", f"PASS: ath11k {QCN}"], ["FAIL"]),
    "fw-api-fallback-success": (
        drop(only_dev(BASE, QCN), ("nvmem-cell",)), "ok",
        [f"PASS: ath11k {QCN}: firmware init done, fw API 1 fallback confirmed"], ["FAIL"]),
    "nvmem-to-file-cal-success": (
        drop(only_dev(BASE, IPQ), ("firmware-2.bin",), ("using fw api 1",)), "ok",
        [f"PASS: ath11k {IPQ}: firmware init done, file calibration loaded"], ["FAIL"]),
    "interleaved-two-radios": (BASE, "ok", ["PASS: ath11k " + IPQ, "PASS: ath11k " + QCN], ["FAIL"]),
    "repeated-init-both-complete": (BASE + BASE, "ok", [f"PASS: ath11k {IPQ}", f"PASS: ath11k {QCN}"], ["FAIL"]),
    "crlf-uart-capture": ([l + "\r" for l in BASE], "ok", [f"PASS: ath11k {IPQ}"], ["FAIL"]),
    # ---- negative controls: each must FAIL ----
    "missing-board-data": (
        replace(drop(BASE, (IPQ, "found match board data"), (IPQ, "found board data"), (IPQ, "board api 2"),
                     (IPQ, "bdf_type"), (IPQ, "bdf download req fixed addr type 0"), (IPQ, "nvmem-cell"),
                     (IPQ, "cal-ahb"), (IPQ, "fixed addr type 2"), (IPQ, "caldata type"), (IPQ, "m3 info"),
                     (IPQ, "firmware init done"), (IPQ, "firmware start"), (IPQ, "wlan"), (IPQ, "htc")),
                (IPQ, "BDF download sequence completed"),
                [k(IPQ, "failed to fetch board data for bus=ahb,qmi-chip-id=0,qmi-board-id=255 from ath11k/IPQ5018/hw1.0/board-2.bin"),
                 k(IPQ, "qmi failed to fetch board file: -12"),
                 k(IPQ, "qmi BDF download sequence completed"),
                 k(IPQ, "failed to load board data file: -12")]),
        "fail", [f"FAIL: ath11k {IPQ}"], [f"FAIL: ath11k {QCN}"]),
    "missing-calibration": (
        replace(drop(BASE, (IPQ, "cal-ahb"), (IPQ, "fixed addr type 2"), (IPQ, "caldata type"),
                     (IPQ, "m3 info"), (IPQ, "firmware init done"), (IPQ, "firmware start"), (IPQ, "wlan"), (IPQ, "htc")),
                (IPQ, "BDF download sequence completed"),
                [k(IPQ, "qmi failed to load CAL data file:cal-ahb-c000000.wifi.bin"),
                 k(IPQ, "qmi BDF download sequence completed")]),
        "fail", [f"FAIL: ath11k {IPQ}: qmi failed to load CAL data file"], [f"FAIL: ath11k {QCN}"]),
    "genuine-enomem-driver": (BASE + [k(IPQ, "failed to allocate dma memory for srng: -12")], "fail",
                              [f"FAIL: ath11k {IPQ}: memory allocation failure"], []),
    "genuine-enomem-kernel": (BASE + ["[  393.1] kworker/0:1: page allocation failure: order:10, mode:0xcc0"], "fail",
                              ["FAIL: ath11k kernel: memory allocation failure"], []),
    "enomem-other-firmware-file": (BASE + [k(QCN, "boot failed to load m3_fw.mbn: -12")], "fail",
                                   [f"FAIL: ath11k {QCN}: memory allocation failure"], []),
    "firmware-2-invalid-not-fallback": (replace(BASE, (IPQ, "failed to load firmware-2.bin"),
                                                [k(IPQ, "boot failed to load firmware-2.bin: -22")]),
                                        "fail", [f"FAIL: ath11k {IPQ}"], []),
    "one-radio-only-incomplete": (cut_after(BASE, (QCN, "nvmem-cell")) + only_dev(BASE[BASE.index(next(l for l in BASE if QCN in l and "nvmem-cell" in l)) + 1:], IPQ),
                                  "fail", [f"FAIL: ath11k {QCN}", f"PASS: ath11k {IPQ}"], [f"FAIL: ath11k {IPQ}"]),
    "fw-fallback-without-api1": (drop(BASE, (IPQ, "using fw api 1")), "fail",
                                 [f"FAIL: ath11k {IPQ}: firmware init done but the fw API 1 fallback was never confirmed"], [f"FAIL: ath11k {QCN}"]),
    "cal-fallback-without-file": (drop(BASE, (QCN, "cal-ahb-b00a040")), "fail",
                                  [f"FAIL: ath11k {QCN}: firmware init done without file calibration"], [f"FAIL: ath11k {IPQ}"]),
    "cal-evidence-from-other-radio-only": (drop(BASE, (IPQ, "cal-ahb-c000000")), "fail", [f"FAIL: ath11k {IPQ}"], []),
    "truncated-after-cal-fallback": (cut_after(BASE, (IPQ, "nvmem-cell")), "fail",
                                     [f"FAIL: ath11k {IPQ}: calibration fallback without a loaded cal file"], []),
    "truncated-after-fw-fallback": (cut_after(BASE, (IPQ, "firmware-2.bin")), "fail",
                                    [f"FAIL: ath11k {IPQ}: fw API fallback without later success"], []),
    "success-then-later-terminal": (BASE + [k(IPQ, "qmi failed to load caldata", "500.0")], "fail",
                                    [f"FAIL: ath11k {IPQ}: qmi failed to load caldata"], []),
    "success-then-firmware-crash": (BASE + [k(QCN, "firmware crashed: MHI_CB_EE_RDDM_ENTRY", "600.0")], "fail",
                                    [f"FAIL: ath11k {QCN}"], []),
    "repeated-init-first-incomplete": (cut_after(BASE, (IPQ, "nvmem-cell")) + [k(IPQ, "qmi firmware init done")] + BASE, "fail",
                                       [f"FAIL: ath11k {IPQ}"], []),
    "m3-firmware-load-failure": (BASE + [k(QCN, "failed to load m3 firmware: -22")], "fail",
                                 [f"FAIL: ath11k {QCN}: failed to load m3 firmware"], []),
    "missing-q6-region": (BASE + [k(QCN, "qmi failed to get reserved memory region for q6-region")], "fail",
                          [f"FAIL: ath11k {QCN}"], []),
}


def shells():
    want = os.environ.get("AX23_SHELLS", "sh").split()
    out = []
    for s in want:
        if s == "busybox-ash":
            if shutil.which("busybox"):
                out.append(("busybox-ash", ["busybox", "ash"]))
            else:
                print("SKIP-SHELL: busybox not installed (not counted as pass)")
        elif shutil.which(s):
            out.append((s, [s]))
        else:
            print(f"SKIP-SHELL: {s} not installed (not counted as pass)")
    return out


def run(sh, path):
    return subprocess.run(sh + [str(CHECK), "logcheck", str(path)], capture_output=True, text=True)


def main():
    shs = shells()
    ok(bool(shs), "at least one requested shell is available")
    with tempfile.TemporaryDirectory() as td:
        for name, (lines, kind, must, mustnot) in CASES.items():
            f = pathlib.Path(td) / f"{name}.log"
            f.write_bytes(("\n".join(lines) + "\n").encode())
            for sname, sh in shs:
                r = run(sh, f)
                if kind == "ok":
                    good = r.returncode == 0
                else:
                    good = r.returncode not in (0, 2)
                miss = [m for m in must if m not in r.stdout]
                extra = [m for m in mustnot if m in r.stdout]
                ok(good and not miss and not extra,
                   f"[{sname}] {name}: rc={r.returncode} expected {kind}" +
                   (f" missing={miss}" if miss else "") + (f" unexpected={extra}" if extra else ""))
                if not (good and not miss and not extra):
                    print(r.stdout + r.stderr)
        empty = pathlib.Path(td) / "empty.log"
        empty.write_text("")
        for sname, sh in shs:
            r = run(sh, empty)
            ok(r.returncode == 2 and "UNKNOWN" in r.stdout, f"[{sname}] empty log is UNKNOWN (rc=2), never PASS")
            # debug_mask=0 (Sply, bootlog-9Wi1RiFi): the only ath11k device line is
            # the "qmi ignore" NOTE. A NOTE is not a load verdict.
            note_only = pathlib.Path(td) / "note-only.log"
            note_only.write_text("\n".join([
                "[   21.577253] memory profile low (the build's default, 177 MB)",
                k(QCN, "qmi ignore invalid mem req type 10", "28.962162"),
                "[   29.100000] br-lan: port 1(lan1) entered forwarding state"]) + "\n")
            r = run(sh, note_only)
            ok(r.returncode == 2 and "UNKNOWN" in r.stdout and "NOTE: ath11k" in r.stdout,
               f"[{sname}] NOTE-only log (debug_mask=0) is UNKNOWN (rc={r.returncode}), never PASS")
            r = run(sh, pathlib.Path(td) / "does-not-exist.log")
            ok(r.returncode == 64, f"[{sname}] unreadable log path is a usage error")
    # static guard: the old over-broad grep must be gone, safety gates untouched
    src = CHECK.read_text()
    ok("-12$' && fail" not in src, "old over-broad '-12$' grep removed")
    ok("| mask | head" not in src, "no early-closing head after the sed mask (Run #3 'sed: write error')")
    for gate in ("must be read-only in the RAM-test image", "ro_mode is", "root is not RAM",
                 "writable UBI-backed mount", "board-data-missing marker present", "crash/oops lines in dmesg"):
        ok(gate in src, f"safety gate kept: {gate}")
    print(f"SUMMARY: {FAILS} failure(s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
