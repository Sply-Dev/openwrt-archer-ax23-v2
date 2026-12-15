# AX23 v2 NSS: wired-only pbuf and topology review (Workstream F)

## F1. pbuf sizing on a wired-only boot (commit `2bf5321`)

SOURCE VERIFIED. `files-patches/0002-ax23-pbuf.patch` sizes the AX23 pools in
`qca-nss-pbuf`'s `apply_nss_config`. The pinned init exits 1 before that point
whenever `nss_offload` is unreadable or not 1. On a wired-only boot
(`wifi_offload=0`) the AX23 therefore never got its sizes.

Now the AX23 board skips that early exit, and other boards keep it unchanged:

```sh
if [ "$(board_name)" = tplink,archer-ax23-v2 ]; then : # wired too
elif [ ! -r .../nss_offload ]; then ... exit 1
elif [ "$(cat .../nss_offload)" -ne "1" ]; then ... exit 1
fi
```

The values it preserves:
- `extra_pbuf_core0` 802816.
- n2h high water 16336.
- `wifi=unchanged`: the Wi-Fi pool is left at the firmware default.

The runner greps all three.

Results:
- HOST TESTED: `research/wifi-nss-ref-b/tests/ax23-pbuf.test.sh`, 16/16 in
  dash and in BusyBox ash (the 10 old cases plus 6 wired cases).
- Negative control: the old `0002` returns rc 1 at the first wired case.
- The pinned reference init `qca-nss-pbuf.init` has sha256 `5e3721c7…`.

## F2. Owner marker scope

This was revisited and corrected in `2d8492f`: one flow owner per boot, and
wired ECM now records `mode=wired-ecm` for the fw4 guard. See
`AX23-FIREWALL-ECM-OWNERSHIP-REVIEW.md`, section F2.

## F3. `99-nss-topology` (`nss-dwmac.defaults`, commit `aa00ec7`)

SOURCE VERIFIED defects:

1. **Early exit before disable.** `[ -n "$topology" ] && exit 0` ran before
   `/etc/init.d/qca-nss-drv disable`. On the second and later boots, the
   ipq807x init stayed enabled whenever the first run had been interrupted
   after it wrote the topology. Now the disable runs first, once, with its
   comment. The two later duplicate disables are removed.
2. **AX23 is DSA-only.**
   - AX23 v2 units carry either an RTL8367S (family C, switch ID 0x6367) or an
     RTL8367S-VB (family D, chip 0x6642). The rule applies to both. The Dec 15
     captures are family D only (Sply: AX21 v5 hardware).
   - The `vlan-trunk` fallback migrates the network to a trunk that
     `nss-dwmac.init` later refuses on family C (`identify=1`, switch ID 0x6367
     per Sply). That refusal comes after the network has already been migrated.
   - For the AX23, the defaults script now logs and exits 1 when DSA isn't
     present. The network stays untouched, and the script reruns next boot
     instead of migrating to a topology the board can't use.

On S94 ordering: the script runs from `uci-defaults` before S94 `nss-dwmac`.
The topology choice therefore has to be final before `nss-dwmac.init` runs.
The fix keeps that true.

Results:
- HOST TESTED: `package/nss/nss-tools/tests/nss-dwmac-defaults.test.py` PASS
  under sh, dash and the ash shim.
- Negative control: the old defaults fail with
  `AssertionError: ('AX23 without DSA must keep the script', 0)`.

## Not changed

- No DTS, switch driver or bootloader change.
- No network config is applied to any device.
