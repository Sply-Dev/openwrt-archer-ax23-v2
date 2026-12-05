#!/bin/bash
# Build a RAM-test-only FIT from a validated initramfs FIT:
#   - kernel-1 (kernel + embedded initramfs) copied BYTE-IDENTICAL
#   - fdt-1 recompiled with `read-only;` on EVERY flash partition, plus a marker property
# With every MTD partition read-only, the kernel refuses all NAND write/erase/markbad
# (mtdcore -EROFS) and UBI attaches only in ro_mode, so neither OpenWrt's UBI auto-attach
# (patch 490) nor U-Boot bootargs (ubi.mtd=) can cause a flash write from Linux.
# Usage: make_ramtest_fit.sh <tree> <in.itb> <out.itb>
set -eu
TREE=$(realpath "$1"); IN=$2; OUT=$3
export PATH="$TREE/staging_dir/host/bin:$PATH"
DTC=$(find "$TREE/build_dir" -path '*linux-*/scripts/dtc/dtc' -type f | head -1)
[ -x "$DTC" ] || { echo "kernel dtc not found (rebuild kernel first)"; exit 2; }
KVER=$(basename "$(dirname "$(dirname "$(dirname "$DTC")")")")
export PATH=$(dirname "$DTC"):$PATH
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
python3 -I - "$IN" "$W" <<'PY'
import struct,sys,os
d=open(sys.argv[1],'rb').read(); out=sys.argv[2]
m,tot,so,stro,_,v,_,_,ss,sz=struct.unpack_from('>10I',d); strs=d[stro:stro+ss]; pos=so; path=[]
while pos<so+sz:
    t,=struct.unpack_from('>I',d,pos); pos+=4
    if t==1: e=d.index(b'\0',pos); path.append(d[pos:e].decode()); pos=(e+4)&~3
    elif t==2: path.pop()
    elif t==3:
        l,no=struct.unpack_from('>II',d,pos); pos+=8; n=strs[no:strs.index(b'\0',no)].decode()
        if n=='data' and len(path)==3: open(os.path.join(out,path[2]+'.bin'),'wb').write(d[pos:pos+l])
        if n=='timestamp' and len(path)==1: open(os.path.join(out,'timestamp'),'w').write(str(struct.unpack_from('>I',d,pos)[0]))
        pos=(pos+l+3)&~3
    elif t==9: break
PY
ls -l $W
# reproducible: reuse the source FIT's timestamp
export SOURCE_DATE_EPOCH=$(cat $W/timestamp); echo "SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH (from input FIT)"
$DTC -q -I dtb -O dts -o $W/fdt.dts $W/fdt-1.bin
# add read-only to every partition node inside the NAND "partitions" container
python3 -I - $W/fdt.dts <<'PY'
import re,sys
p=sys.argv[1]; s=open(p).read()
a=s.index('partitions {'); depth=0; i=a;
while True:
    c=s[i]
    if c=='{': depth+=1
    elif c=='}':
        depth-=1
        if depth==0: break
    i+=1
block=s[a:i]
def fix(m):
    body=m.group(2)
    if 'read-only;' not in body: body=body.rstrip()+'\n\t\t\t\t\tread-only;\n\t\t\t\t'
    return m.group(1)+body+'}'
newblock=re.sub(r'(partition@[0-9a-f]+ \{)([^{}]*)\}',fix,block)
s=s[:a]+newblock+s[i:]
s=s.replace('/ {\n','/ {\n\tax23,ram-test-read-only = "all flash partitions read-only (RAM test image, not for installation)";\n',1)
open(p,'w').write(s)
print('partitions:',len(re.findall(r'partition@',newblock)),'read-only:',newblock.count('read-only;'))
PY
$DTC -q -I dts -O dtb -o $W/fdt-ramtest.dtb $W/fdt.dts
cat > $W/ramtest.its <<EOF
/dts-v1/;
/ {
	description = "ARM64 OpenWrt FIT (Flattened Image Tree) - AX23 RAM TEST, all flash read-only";
	#address-cells = <1>;
	images {
		kernel-1 {
			description = "ARM64 OpenWrt Linux-${KVER#linux-}";
			data = /incbin/("$W/kernel-1.bin");
			type = "kernel"; arch = "arm64"; os = "linux"; compression = "lzma";
			load = <0x41000000>; entry = <0x41000000>;
			hash-1 { algo = "crc32"; }; hash-2 { algo = "sha1"; };
		};
		fdt-1 {
			description = "ARM64 OpenWrt tplink_archer-ax23-v2 device tree blob (RAM test, read-only flash)";
			data = /incbin/("$W/fdt-ramtest.dtb");
			type = "flat_dt"; arch = "arm64"; compression = "none";
			hash-1 { algo = "crc32"; }; hash-2 { algo = "sha1"; };
		};
	};
	configurations {
		default = "config@mp02.1";
		config@mp02.1 { description = "OpenWrt tplink_archer-ax23-v2 RAM test"; kernel = "kernel-1"; fdt = "fdt-1"; };
	};
};
EOF
mkimage -q -f $W/ramtest.its "$OUT" || mkimage -f $W/ramtest.its "$OUT"
echo "kernel-1 sha256 $(sha256sum $W/kernel-1.bin | cut -c1-64)"
echo "orig fdt sha256 $(sha256sum $W/fdt-1.bin | cut -c1-64)"
echo "ramtest fdt sha256 $(sha256sum $W/fdt-ramtest.dtb | cut -c1-64)"
cp $W/fdt-ramtest.dtb "${OUT%.itb}.dtb"
echo "out $(sha256sum "$OUT")"; stat -c '%s bytes' "$OUT"
python3 -I "$(dirname "$0")/validate_ramtest_fit.py" "$IN" "$OUT"
