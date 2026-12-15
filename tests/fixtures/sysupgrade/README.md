# Pinned sysupgrade scripts (test fixture)

Byte copies of the scripts installed in the accepted `ax23-ramtest3b-on.itb`
initramfs (OpenWrt `98b1185d039344553aaf8270d0661cfad4f0a54d` plus this
repository's `patches/0021`; `git apply -R` of 0021 succeeds on the copied
`platform.sh`, and 0029's `index 72e263d` is 0021's post-image blob).
Extracted from the FIT's embedded initramfs on 2026-12-14; `SHA256SUMS` lists
them. GPL-2.0 OpenWrt files, kept unmodified so
`tests/host/test_ax23_ab_sysupgrade.py` can apply `patches/0029` and `0030`
to them and run `platform_do_upgrade` against a simulated MTD/UBI tree.
