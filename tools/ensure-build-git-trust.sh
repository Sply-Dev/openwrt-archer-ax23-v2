#!/bin/sh
# Run only in your own isolated build container when the checkout owner differs
# from the build user. Git safe.directory lets OpenWrt derive pinned feed versions.
set -eu
[ "$#" -gt 0 ] || { echo "usage: $0 OPENWRT_TREE [FEED_TREE ...]" >&2; exit 2; }
for path do
    dir=$(realpath "$path")
    [ -d "$dir/.git" ] || { echo "not a Git checkout: $dir" >&2; exit 2; }
    git config --global --get-all safe.directory | grep -Fxq "$dir" ||
        git config --global --add safe.directory "$dir"
    git -C "$dir" rev-parse HEAD
done
