#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Fail-closed build-input provenance for build-refb-ramtest.sh (research only).

  check_build_inputs.py dts <core>                 pinned AX23 DTS before any compile
  check_build_inputs.py packages <core> [--sync]   repo files == core tree files
  check_build_inputs.py rootfs <rootfs-dir> [<staged-pbuf-init>]
                                                   built rootfs == repo files, and
                                                   /etc/init.d/qca-nss-pbuf == the staged init

Exit: 0 ok, 4 mismatch (nothing is overwritten except by an explicit --sync of
the files listed in required-sources.txt), 64 usage.
shortcut: rootfs compares the staged root that the initramfs is packed from, not
the unpacked FIT cpio; upgrade by reusing compare_ramtest_fits.py's cpio reader.
"""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
LIST = Path(__file__).with_name("required-sources.txt")
PBUF_INST = "etc/init.d/qca-nss-pbuf"
# Same pin as research/wifi-nss-ref-b/dts-candidate/make-candidate.sh (a test keeps them equal).
DTS_REL = "target/linux/qualcommax/dts/ipq5018-archer-ax23-v2.dts"
DTS_SHA = "e7a59e653f137d49203619f001a24d65d580909b71096c4a983fc3de1b761291"
DTS_COMMIT = "91ead84"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def entries():
    out = []
    for line in LIST.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            src, inst = line.split()
            out.append((src, inst))
    if not out:
        sys.exit("refused: required-sources.txt lists no file")
    return out


def repo_file(rel):
    p = TOP / rel
    if not p.is_file():
        print(f"FAIL {rel}: not in the repo checkout {TOP}")
        return None
    # Committed provenance: the path must exist at HEAD. git diff alone passes an
    # untracked, ignored or staged-only file, and a missing repo fails closed.
    head = subprocess.run(["git", "-C", str(TOP), "rev-parse", "--verify", "-q", f"HEAD:{rel}"], capture_output=True)
    if head.returncode != 0:
        print(f"FAIL {rel}: not committed at HEAD (untracked, ignored or only staged); provenance must name a commit")
        return None
    git = subprocess.run(["git", "-C", str(TOP), "diff", "--quiet", "HEAD", "--", rel])
    if git.returncode not in (0,):  # 1 = modified; also fail if git is unusable
        print(f"FAIL {rel}: has uncommitted changes; provenance must name a commit")
        return None
    return p


def commit(rel):
    r = subprocess.run(["git", "-C", str(TOP), "log", "-1", "--format=%h", "--", rel], capture_output=True, text=True)
    return r.stdout.strip() or "?"


def cmd_dts(core):
    d = Path(core) / DTS_REL
    pre = d.with_name(d.name + ".pre-ramtest")
    src = pre if pre.exists() else d  # the build starts from .pre-ramtest when it exists
    if not src.is_file():
        print(f"FAIL: no AX23 DTS at {src}")
        return 4
    got = sha(src)
    if got != DTS_SHA:
        print(f"FAIL: {src}\n  sha256 {got}\n  pinned {DTS_SHA} (AX23 DTS as committed in {DTS_COMMIT})")
        print("  Nothing was changed. This tree holds a different DTS (for example the research-staged one).")
        print(f"  Recovery: cp {d} {d}.mine   # keep your file")
        print(f"            git -C <repo> show {DTS_COMMIT}:{DTS_REL} > {d}")
        print(f"            rm -f {pre}      # only if that file is the wrong one")
        return 4
    print(f"OK dts {src.name} pinned sha256 {got[:12]}")
    return 0


def cmd_packages(core, sync):
    bad = 0
    for rel, _ in entries():
        s = repo_file(rel)
        if s is None:
            bad += 1
            continue
        d = Path(core) / rel
        want = sha(s)
        have = sha(d) if d.is_file() else None
        if have == want:
            print(f"OK {rel} {want[:12]} (repo commit {commit(rel)})")
            continue
        print(f"{'STALE' if have else 'MISSING'} {rel}: core {have and have[:12]} != repo {want[:12]}")
        if not sync:
            print("  re-run with --sync (AX23_RAMTEST_SYNC=1 for the build script) to copy exactly this file")
            bad += 1
            continue
        if have:
            shutil.copyfile(d, f"{d}.pre-sync.{have[:12]}")  # keep what was there
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(s, d)  # new mtime on purpose: make must rebuild the package
        print(f"  synced; previous copy kept as {d.name}.pre-sync.{(have or 'none')[:12]}")
        if sha(d) != want:
            bad += 1
    return 4 if bad else 0


def cmd_rootfs(root, staged=None):
    bad = 0
    if staged is not None:  # the init the build staged; the image must carry exactly it
        s, d = Path(staged), Path(root) / PBUF_INST
        if not s.is_file():
            print(f"FAIL staged pbuf init {s}: not found")
            bad += 1
        elif not d.is_file():
            print(f"FAIL /{PBUF_INST}: not in the built rootfs")
            bad += 1
        elif sha(d) != sha(s):
            print(f"FAIL /{PBUF_INST}: image {sha(d)[:12]} != staged {sha(s)[:12]} (image lacks the intended pbuf init)")
            bad += 1
        else:
            print(f"OK /{PBUF_INST} {sha(d)[:12]} == staged init")
    for rel, inst in entries():
        s = repo_file(rel)
        d = Path(root) / inst
        if s is None:
            bad += 1
        elif not d.is_file():
            print(f"FAIL /{inst}: not in the built rootfs")
            bad += 1
        elif sha(d) != sha(s):
            print(f"FAIL /{inst}: image {sha(d)[:12]} != repo {rel} {sha(s)[:12]} (image lacks the intended change)")
            bad += 1
        else:
            print(f"OK /{inst} {sha(d)[:12]} == repo {rel} (commit {commit(rel)})")
    return 4 if bad else 0


def main(a):
    if len(a) >= 2 and a[0] == "dts" and len(a) == 2:
        return cmd_dts(a[1])
    if len(a) in (2, 3) and a[0] == "packages" and (len(a) == 2 or a[2] == "--sync"):
        return cmd_packages(a[1], len(a) == 3)
    if len(a) in (2, 3) and a[0] == "rootfs":
        return cmd_rootfs(*a[1:])
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
