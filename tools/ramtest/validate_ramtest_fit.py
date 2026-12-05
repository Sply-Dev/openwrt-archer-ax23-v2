#!/usr/bin/env python3
"""Offline validator: RAM-test FIT vs the installable initramfs FIT it was derived from.
Usage: validate_ramtest_fit.py <orig.itb> <ramtest.itb>
Checks:
  1. both FITs parse; every hash-N node in the RAM-test FIT matches its data (crc32/sha1)
  2. kernel-1 data and all kernel-1 properties are byte-identical
  3. the only FIT-level differences are fdt-1 data/hashes, descriptions and the mkimage timestamp
  4. DTB structural diff = `read-only` added to partitions + root marker property, nothing else
  5. RAM-test DTB: all 16 NAND partitions read-only; original: 12 ro, rw = APPSBLENV/rootfs/rootfs_1/data
  6. FIT fits the TFTP buffer 0x44000000 below reserved memory at 0x4a400000
Exit 0 only if every check passes."""
import hashlib, struct, sys, zlib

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

FAIL = []
def check(ok, msg):
    print(('PASS ' if ok else 'FAIL ') + msg)
    if not ok: FAIL.append(msg)

def partitions(dt):
    out = {}
    for p, props in dt.items():
        if '/partitions/partition@' in p:
            label = props.get('label', b'').rstrip(b'\0').decode()
            out[p.rsplit('/', 1)[1]] = (label, 'read-only' in props)
    return out

orig_b = open(sys.argv[1], 'rb').read(); rt_b = open(sys.argv[2], 'rb').read()
print('orig    %s %d B' % (hashlib.sha256(orig_b).hexdigest(), len(orig_b)))
print('ramtest %s %d B' % (hashlib.sha256(rt_b).hexdigest(), len(rt_b)))
fo, _ = parse_fdt(orig_b); fr, rtot = parse_fdt(rt_b)

# 1. hashes in the RAM-test FIT
for img in ('kernel-1', 'fdt-1'):
    data = fr['/images/' + img]['data']
    for h in ('hash-1', 'hash-2'):
        n = fr['/images/%s/%s' % (img, h)]
        algo = n['algo'].rstrip(b'\0').decode(); val = n['value']
        calc = struct.pack('>I', zlib.crc32(data)) if algo == 'crc32' else hashlib.new(algo, data).digest()
        check(calc == val, '%s %s %s matches data' % (img, h, algo))
# 2. kernel identical
check(fo['/images/kernel-1']['data'] == fr['/images/kernel-1']['data'],
      'kernel-1 data byte-identical (%d B, sha256 %s)' % (len(fr['/images/kernel-1']['data']),
       hashlib.sha256(fr['/images/kernel-1']['data']).hexdigest()))
for k in ('type', 'arch', 'os', 'compression', 'load', 'entry'):
    check(fo['/images/kernel-1'].get(k) == fr['/images/kernel-1'].get(k), 'kernel-1 %s identical (%r)' % (k, fr['/images/kernel-1'].get(k)))
for h in ('hash-1', 'hash-2'):
    check(fo['/images/kernel-1/' + h] == fr['/images/kernel-1/' + h], 'kernel-1 %s node identical' % h)
# 3. FIT-level differences
allowed = {('/', 'description'), ('/', 'timestamp'), ('/images/kernel-1', 'description'),
           ('/images/fdt-1', 'description'), ('/images/fdt-1', 'data'),
           ('/images/fdt-1/hash-1', 'value'), ('/images/fdt-1/hash-2', 'value'),
           ('/configurations/config@mp02.1', 'description')}
diffs = set()
for p in set(fo) | set(fr):
    a, b = fo.get(p), fr.get(p)
    if a is None or b is None:
        diffs.add((p, '<node %s>' % ('added' if a is None else 'removed'))); continue
    for k in set(a) | set(b):
        if a.get(k) != b.get(k): diffs.add((p, k))
print('FIT-level differing properties:', sorted(diffs))
check(diffs <= allowed, 'FIT differs only in fdt-1 data/hashes, descriptions, timestamp')
for k in ('default',):
    check(fo['/configurations'].get(k) == fr['/configurations'].get(k), 'configurations default identical (%r)' % fr['/configurations'].get(k))
for k in ('kernel', 'fdt'):
    check(fo['/configurations/config@mp02.1'].get(k) == fr['/configurations/config@mp02.1'].get(k), 'config@mp02.1 %s identical' % k)
# 4. DTB structural diff
do, _ = parse_fdt(fo['/images/fdt-1']['data']); dr, _ = parse_fdt(fr['/images/fdt-1']['data'])
ddiff = []
for p in sorted(set(do) | set(dr)):
    a, b = do.get(p), dr.get(p)
    if a is None or b is None: ddiff.append((p, 'NODE ' + ('added' if a is None else 'removed'))); continue
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            ddiff.append((p, k, 'added' if k not in a else 'removed' if k not in b else 'changed'))
for x in ddiff: print('  dtb diff:', x)
unexpected = [x for x in ddiff if not ((x[1] == 'read-only' and x[2] == 'added' and '/partitions/partition@' in x[0])
                                         or (x[0] == '/' and x[1] == 'ax23,ram-test-read-only' and x[2] == 'added'))]
check(not unexpected, 'DTB differs only by added read-only + root marker (%d diffs, unexpected %s)' % (len(ddiff), unexpected))
# 5. partition protection
po, pr = partitions(do), partitions(dr)
for n, (l, ro) in sorted(pr.items(), key=lambda x: int(x[0].split('@')[1], 16)):
    print('  %-20s %-14s orig=%s ramtest=%s' % (n, l, 'RO' if po[n][1] else 'rw', 'RO' if ro else 'rw'))
check(len(pr) == 16 and all(ro for _, ro in pr.values()), 'RAM-test DTB: all %d partitions read-only' % len(pr))
rw = sorted(l for l, ro in po.values() if not ro)
check(len(po) == 16 and rw == sorted(['0:APPSBLENV', 'rootfs', 'rootfs_1', 'data']), 'installable DTB: 12 ro, rw=%s' % rw)
check('ax23,ram-test-read-only' in dr['/'], 'RAM-test marker present at DT root')
# 6. memory fit
end = 0x44000000 + len(rt_b)
check(end < 0x4a400000, 'FIT buffer 0x44000000-0x%08x is below reserved memory 0x4a400000' % end)
print('RESULT:', 'PASS' if not FAIL else 'FAIL (%d)' % len(FAIL))
sys.exit(1 if FAIL else 0)
