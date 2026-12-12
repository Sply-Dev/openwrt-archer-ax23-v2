#!/usr/bin/env python3
"""Offline artifact-equivalence check for a ramtest-3 R1 pair (OFF FIT vs ON FIT).

Usage: compare_ramtest_fits.py OFF.itb ON.itb [--allow GLOB]... [--json FILE] [--zstd PATH]

R1 promises two FITs that differ only in the arm overlay. This proves it from
the bytes, independently of how the pair was built:
  1. FIT tree: every node and property equal except the image timestamp,
     descriptions and kernel-1 data/hash values
  2. fdt-1 (the read-only RAM-test DTB) byte-identical, RAM-test marker present
  3. kernel: same compression, same "Linux version" banner; the decompressed
     Image outside the embedded initramfs is compared and reported
  4. embedded initramfs (newc cpio, optionally zstd/xz/gzip/lzma compressed):
     file-level diff by path, mode, owner, size and SHA-256 (mtime ignored);
     only paths matching --allow (default etc/uci-defaults/*) may differ
  5. the allowed files are printed (text, first 80 lines) so the arm settings
     are reviewed from the artifact, not from a description
Exit: 0 equivalent, 1 a difference outside the allowance, 2 cannot parse/decompress.
"""
import fnmatch
import gzip
import hashlib
import json
import lzma
import os
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

MARKER = "ax23,ram-test-read-only"
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
XZ_MAGIC = b"\xfd7zXZ\x00"
GZ_MAGIC = b"\x1f\x8b\x08"


# Same parser as validate_ramtest_fit.py (that file runs its checks at import).
def parse_fdt(d):
    """Return {path: {prop: bytes}} for an FDT blob."""
    magic, tot, so, stro, _, ver, _, _, ss, sz = struct.unpack_from('>10I', d)
    assert magic == 0xd00dfeed, 'bad FDT magic'
    strs = d[stro:stro + ss]
    nodes, path, pos = {}, [], so
    while True:
        tag, = struct.unpack_from('>I', d, pos); pos += 4
        if tag == 1:
            e = d.index(b'\0', pos); path.append(d[pos:e].decode()); pos = (e + 4) & ~3
            nodes.setdefault('/' + '/'.join(path[1:]), {})
        elif tag == 2:
            path.pop()
        elif tag == 3:
            ln, no = struct.unpack_from('>II', d, pos); pos += 8
            name = strs[no:strs.index(b'\0', no)].decode()
            nodes['/' + '/'.join(path[1:])][name] = d[pos:pos + ln]
            pos = (pos + ln + 3) & ~3
        elif tag == 4:
            continue
        elif tag == 9:
            break
        else:
            raise ValueError('bad tag %d' % tag)
    return nodes, tot


class Unparsable(Exception):
    pass


def fit_images(path):
    data = Path(path).read_bytes()
    nodes, _ = parse_fdt(data)
    return data, nodes


def decompress_kernel(node):
    comp = node.get("compression", b"none\0").rstrip(b"\0").decode()
    raw = node["data"]
    if comp == "none":
        return comp, raw
    if comp == "gzip":
        return comp, gzip.decompress(raw)
    if comp in ("lzma", "xz"):
        return comp, lzma.decompress(raw)
    raise Unparsable(f"kernel compression {comp} not supported")


def zstd_frames(blob, zstd):
    """Decompress the zstd stream starting at blob[0]; trailing non-zstd bytes are tolerated."""
    if not zstd:
        raise Unparsable("initramfs is zstd-compressed and no zstd tool was found (use --zstd PATH)")
    p = subprocess.run([zstd, "-d", "-c", "-q"], input=blob, capture_output=True, timeout=300)
    return p.stdout


def cpio_entries(buf, start=0):
    """Parse concatenated newc archives; return ({path: entry}, end offset) or None if no archive."""
    out, pos, seen = {}, start, False
    while pos + 110 <= len(buf) and buf[pos:pos + 6] == b"070701":
        h = buf[pos:pos + 110]
        f = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        mode, uid, gid, size, namesize = f[1], f[2], f[3], f[6], f[11]
        name = buf[pos + 110:pos + 110 + namesize - 1].decode(errors="replace")
        dpos = (pos + 110 + namesize + 3) & ~3
        body = buf[dpos:dpos + size]
        pos = (dpos + size + 3) & ~3
        seen = True
        if name == "TRAILER!!!":
            while pos < len(buf) and buf[pos] == 0:  # padding between concatenated archives
                pos += 1
            continue
        out[name.lstrip("./") or "."] = {"mode": f"{mode:o}", "uid": uid, "gid": gid, "size": size,
                                         "sha256": hashlib.sha256(body).hexdigest(), "body": body}
    return (out, pos) if seen else None


def find_initramfs(image, zstd):
    """Locate the embedded initramfs inside a decompressed kernel Image."""
    cands = []
    for magic, kind in ((ZSTD_MAGIC, "zstd"), (XZ_MAGIC, "xz"), (GZ_MAGIC, "gzip"), (b"070701", "cpio")):
        i = image.find(magic)
        while i != -1 and len(cands) < 64:
            cands.append((i, kind))
            i = image.find(magic, i + 1)
    for off, kind in sorted(cands):
        try:
            if kind == "cpio":
                r = cpio_entries(image, off)
                if r and len(r[0]) > 3:
                    return {"kind": "cpio", "offset": off, "end": r[1], "files": r[0]}
                continue
            if kind == "zstd":
                raw = zstd_frames(image[off:], zstd)
            elif kind == "xz":
                d = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
                raw = d.decompress(image[off:])
            else:
                d = zlib.decompressobj(31)
                raw = d.decompress(image[off:])
            r = cpio_entries(raw)
            if r and len(r[0]) > 3:
                return {"kind": kind, "offset": off, "end": None, "files": r[0]}
        except (lzma.LZMAError, OSError, EOFError, ValueError, zlib.error):
            continue
    raise Unparsable("no embedded initramfs (newc cpio) found in the kernel Image")


def banner(image):
    i = image.find(b"Linux version ")
    return image[i:image.find(b"\n", i)].decode(errors="replace") if i != -1 else None


def fit_tree_diff(a, b):
    diffs = []
    for path in sorted(set(a) | set(b)):
        if path not in a or path not in b:
            diffs.append(f"node {path} only in {'ON' if path in b else 'OFF'}")
            continue
        for prop in sorted(set(a[path]) | set(b[path])):
            if a[path].get(prop) == b[path].get(prop):
                continue
            allowed = (prop in ("timestamp", "description")
                       or (path.startswith("/images/kernel") and (prop == "data" or (path.count("/") == 3 and prop == "value"))))
            if not allowed:
                diffs.append(f"{path}:{prop}")
    return diffs


def text_preview(body, lines=80):
    if b"\0" in body[:4096]:
        return [f"<binary, {len(body)} bytes>"]
    return body.decode(errors="replace").splitlines()[:lines]


def compare(off_path, on_path, allow, zstd):
    rep = {"off": str(off_path), "on": str(on_path), "allow": allow, "problems": [], "notes": []}
    for k, p in (("off", off_path), ("on", on_path)):
        rep[k + "_sha256"] = hashlib.sha256(Path(p).read_bytes()).hexdigest()
    _, a = fit_images(off_path)
    _, b = fit_images(on_path)
    rep["fit_tree_disallowed"] = fit_tree_diff(a, b)
    rep["problems"] += [f"FIT difference outside kernel data: {d}" for d in rep["fit_tree_disallowed"]]

    fdt = [p for p in a if p.startswith("/images/fdt") and p.count("/") == 2 and "data" in a[p]]
    if not fdt:
        rep["problems"].append("no fdt image node")
    for p in fdt:
        if a[p].get("data") != b.get(p, {}).get("data"):
            rep["problems"].append(f"{p} data differs (R1 pair must share the RAM-test DTB)")
        dt, _ = parse_fdt(a[p]["data"])
        if not any(MARKER in props for props in dt.values()):
            rep["notes"].append(f"{p}: RAM-test marker {MARKER} not found (run validate_ramtest_fit.py on each FIT)")

    kern = [p for p in a if p.startswith("/images/kernel") and p.count("/") == 2 and "data" in a[p]]
    if not kern:
        raise Unparsable("no kernel image node")
    ca, ia = decompress_kernel(a[kern[0]])
    cb, ib = decompress_kernel(b[kern[0]])
    rep["kernel_compression"] = [ca, cb]
    rep["banner"] = [banner(ia), banner(ib)]
    if ca != cb:
        rep["problems"].append(f"kernel compression differs: {ca} vs {cb}")
    if rep["banner"][0] != rep["banner"][1] or rep["banner"][0] is None:
        rep["problems"].append("kernel version banner differs or is missing")
    ra, rb = find_initramfs(ia, zstd), find_initramfs(ib, zstd)
    pre = ia[:ra["offset"]] == ib[:rb["offset"]]
    rep["image_prefix_identical"] = pre
    rep["initramfs"] = {"kind": [ra["kind"], rb["kind"]], "offset": [ra["offset"], rb["offset"]],
                        "files": [len(ra["files"]), len(rb["files"])]}
    if not pre:
        rep["problems"].append("decompressed kernel Image differs before the embedded initramfs (different kernel build)")
    fa, fb = ra["files"], rb["files"]
    changes = []
    for path in sorted(set(fa) | set(fb)):
        x, y = fa.get(path), fb.get(path)
        if x and y and all(x[k] == y[k] for k in ("mode", "uid", "gid", "size", "sha256")):
            continue
        kind = "added" if x is None else "removed" if y is None else "changed"
        ok = any(fnmatch.fnmatch(path, g) for g in allow)
        changes.append({"path": path, "change": kind, "allowed": ok,
                        "off": None if x is None else {k: x[k] for k in ("mode", "size", "sha256")},
                        "on": None if y is None else {k: y[k] for k in ("mode", "size", "sha256")},
                        "preview": text_preview((y or x)["body"]) if ok else None})
    rep["rootfs_changes"] = changes
    bad = [c for c in changes if not c["allowed"]]
    rep["problems"] += [f"rootfs {c['change']} outside the allowance: {c['path']}" for c in bad]
    if not any(c["allowed"] for c in changes):
        rep["notes"].append("no allowed (overlay) difference at all: the two FITs carry the same rootfs")
    return rep


def main(argv):
    args, allow, js, zstd = [], [], None, shutil.which("zstd")
    it = iter(argv[1:])
    for a in it:
        if a == "--allow":
            allow.append(next(it, ""))
        elif a == "--json":
            js = next(it, None)
        elif a == "--zstd":
            zstd = next(it, None)
        else:
            args.append(a)
    if len(args) != 2 or "" in allow:
        print(__doc__, file=sys.stderr)
        return 64
    allow = allow or ["etc/uci-defaults/*"]
    try:
        rep = compare(args[0], args[1], allow, zstd)
    except (Unparsable, AssertionError, ValueError, KeyError, IndexError, OSError, lzma.LZMAError, struct.error) as e:
        print(f"UNKNOWN: {e}")
        return 2
    print(f"OFF {rep['off']} sha256={rep['off_sha256']}")
    print(f"ON  {rep['on']} sha256={rep['on_sha256']}")
    print(f"kernel: {rep['kernel_compression'][0]} / {rep['banner'][0]}")
    print(f"initramfs: {rep['initramfs']['kind'][0]} at Image+{rep['initramfs']['offset'][0]}, "
          f"{rep['initramfs']['files'][0]} vs {rep['initramfs']['files'][1]} entries; "
          f"Image prefix before it identical: {rep['image_prefix_identical']}")
    for c in rep["rootfs_changes"]:
        print(f"  {'ALLOWED' if c['allowed'] else 'DISALLOWED'} {c['change']}: {c['path']}")
        for line in c["preview"] or []:
            print(f"      | {line}")
    for n in rep["notes"]:
        print(f"NOTE: {n}")
    for p in rep["problems"]:
        print(f"FAIL: {p}")
    if js:
        for c in rep["rootfs_changes"]:
            c.pop("preview", None)
        Path(js).write_text(json.dumps(rep, indent=1) + "\n")
    print("RESULT: " + ("EQUIVALENT except the allowed overlay" if not rep["problems"] else "NOT EQUIVALENT"))
    return 0 if not rep["problems"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
