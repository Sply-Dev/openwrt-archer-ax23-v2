# Reproducing the mixed host-control candidates

Use the branch's existing `tools/prepare-openwrt.sh` in a separate clean checkout of OpenWrt `98b1185d039344553aaf8270d0661cfad4f0a54d`. Pin feeds to packages `a16d10144dd3f854a57d9a512dfa84f990b45d65`, LuCI `4bc2f85da82894c6a5d28ab1b610ca6e6ffc29ba`, and routing `4b9891b9136259f93294a424507ed24c5e8c1cbd`. Use `configs/v07-validation.diffconfig` and `make defconfig`. The tested toolchain was OpenWrt AArch64 GCC 14.4.0 with Linux 6.18.55 and mac80211 backports 7.2.

The upstream board-data package expects two authorized, local **model-level** `board-2.bin` inputs for IPQ5018 and QCN6122. Supply them through Sply's existing local board-data setup; keep these proprietary files out of Git and public build outputs. Record hashes privately. Per-unit ART is read at runtime from the test router and must never be copied from another unit. The images must fail the board-data payload gate if either file is absent. The historical EU-template inputs used for our local build were recorded as RSA-verified at extraction time, but the original signed archive was unavailable for an independent signature replay. Hardware calibration acceptance is pending.

If the checkout/feed directories have a different owner from the build user, Git may reject `getver.sh` and LuCI may fall back to a wall-clock version. In an isolated build account, run `tools/ensure-build-git-trust.sh OPENWRT_TREE FEED_TREE...` with **only directories you trust**, then verify `git -C FEED_TREE rev-parse HEAD`. This changes that account's global Git `safe.directory` list; it does not change firmware source. Avoid granting trust to arbitrary paths.

Build the selected target as in `docs/BUILD.md`; use a separate prepared tree for Control and TXQ. The completed local builds produced bit-identical six-file output sets on **two consecutive builds in each same prepared tree**, after correcting Git trust. This proves same-tree build determinism in that environment, **not** independent clean-environment byte reproduction. Record the full image and package hashes for a new build; do not reuse our hashes as evidence of a maintainer build.

For a RAM-only test, generate a separate protected FIT with:

```sh
bash tools/ramtest/make_ramtest_fit.sh OPENWRT_TREE INPUT_INITRAMFS.itb OUTPUT_RAMTEST.itb
python3 -I tools/ramtest/validate_ramtest_fit.py INPUT_INITRAMFS.itb OUTPUT_RAMTEST.itb
sha256sum INPUT_INITRAMFS.itb OUTPUT_RAMTEST.itb
```

The generator is **not** a generic flashing image maker: it adds `read-only` to all 16 AX23 NAND partitions and a DT marker, then runs the validator. Confirm its exit status and inspect the resulting hashes. The resulting FIT must be used only for the attended 1.8 V UART TFTP RAM test; never flash it. Linux MTD/UBI write protection does not constrain stock U-Boot. The hardware gates and measurements are in `reports/AX23-MIXED-HARDWARE-TEST-REQUEST.md`; an operator should stop if the live board or bootloader does not match those gates.

No proprietary firmware, board data, ART, credentials, personal identifiers, local build paths or binary images are included in this branch.
