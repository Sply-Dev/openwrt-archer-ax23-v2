#!/bin/bash
# Apply the public AX23 port to a disposable OpenWrt checkout.
set -euo pipefail
port=$(realpath "$1")
core=$(realpath "$2")
cd "$core"
test "$(git rev-parse HEAD)" = 98b1185d039344553aaf8270d0661cfad4f0a54d
test -z "$(git status --porcelain --untracked-files=normal)"
cp "$port"/target/linux/qualcommax/dts/ipq5018-archer-ax23-v2.dts target/linux/qualcommax/dts/
cp "$port"/target/linux/generic/pending-6.18/777-*.patch target/linux/generic/pending-6.18/
python3 - "$port" <<'PY'
from pathlib import Path
import sys

target = Path("target/linux/qualcommax/image/ipq50xx.mk")
snippet = Path(sys.argv[1], "target/linux/qualcommax/image/ipq50xx-ax23v2-snippet.mk")
definition = snippet.read_text().split("define Device/tplink_archer-ax23-v2", 1)[1]
source = target.read_text()
marker = "define Device/tplink_archer-ax55-v1"
assert source.count(marker) == 1
target.write_text(source.replace(marker, "define Device/tplink_archer-ax23-v2" + definition + "\n" + marker))
PY

normalized=$(mktemp)
trap 'rm -f "$normalized"' EXIT
for patch in "$port"/patches/00*.patch; do
	if [[ ${patch##*/} == 0015-* ]]; then
		# git apply rejects the published empty-file record. Recreate
		# that empty file separately and apply every functional hunk.
		python3 - "$patch" > "$normalized" <<'PY'
from pathlib import Path
import sys

lines = Path(sys.argv[1]).read_text().splitlines(keepends=True)
for i, line in enumerate(lines):
    if line.startswith("diff --git ") and line.rstrip().endswith("/files/.keep"):
        assert lines[i+1].strip() == "new file mode 100644"
        assert lines[i+2].strip() == "index 0000000000..e69de29bb2"
        del lines[i:i+3]
        break
else:
    raise SystemExit("Expected empty .keep diff missing")
sys.stdout.writelines(lines)
PY
		mkdir -p package/firmware/ipq-wifi-tplink-archer-ax23-v2/files
		touch package/firmware/ipq-wifi-tplink-archer-ax23-v2/files/.keep
		patch=$normalized
	fi
	git apply --check --ignore-space-change "$patch"
	git apply --ignore-space-change "$patch"
done

if [[ -d "$port/package/ax23-radio" ]]; then
	cp -R "$port/package/ax23-radio" package/
fi
