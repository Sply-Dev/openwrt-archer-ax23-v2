# Mixed-Control source lock

Parent: Sply `fbb780022edd2ebef592853b3d7bd8451d0c45d7` (four documentation/LED commits after the hardware-tested v0.7-4 tag).
Selected additions: PR #5 commits `5c6e150324d92651d795fb7b2f1e614b779f1833` and `fe1aded7a7cefad17e28107cd8bc50b56ac7ba55` only. `0028` is intentionally absent. Run `python3 tests/host/check_ax23_mixed_variant.py` before preparation.

OpenWrt: `98b1185d039344553aaf8270d0661cfad4f0a54d`; Linux 6.18.55; mac80211 backports 7.2. Feeds: `configs/v07-feeds.conf`. Diffconfig: `configs/v07-validation.diffconfig`. Apply the branch's `tools/prepare-openwrt.sh` to a new clean OpenWrt checkout at the pinned commit. Supply each unit's authorized board data locally and record its hash; this repository does not contain board data. Run `make defconfig`, then `make -j1 V=s` or a bounded parallel build. The resulting images are engineering candidates until hardware validation.

The baseline's `0019` configures software flow offload and packet steering only when unset, preserving custom UCI values. The control retains the ten Realtek 777 patches, low-memory rings, Q6 recovery, UNIPHY, PAUSE, LEDs, A/B upgrade and factory data paths. It adds no NSS DT node, 802.1Q tag override, NSS reservation, NSS module or AQL capability flag.

Rollback: the two new ath11k patches can be excluded at build time independently. To recover from a kernel-level failure in hardware testing, use the separately retained v0.7-4 image and the tester's verified physical recovery route; no live module switch or automatic boot-slot fallback is assumed.
