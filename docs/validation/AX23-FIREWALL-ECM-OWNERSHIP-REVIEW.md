# AX23 v2 NSS: firewall and ECM ownership review (Workstreams D and E)

## Fixtures

- firewall4 `b6e5157527d361f99ad52eaa6da273cb0f2dfd59`.
- `fw4` git blob `d9ac8a19fb6247661b5b8bc73e8c73fb91c6b826`, at
  `outputs/dec10-final-campaign/build-evidence/firewall4-fw4-b6e5157…`. The
  runner verifies it.
- ECM tarball sha256 `a4d5f4c4…`, from the nss feed `dfbcb502`.
- Linux 6.18.55 `nf_conntrack_ecache.c`.

## D. fw4 ECM flowtable guard: include bypasses (commit `c7a7f4a`)

The guard (`package/patches/firewall4/100-nss-ecm-flowtable-guard.patch`)
refuses an nft flowtable while `/run/nss-ecm-flow-owner` exists. That marker
exists only after an experimental Wi-Fi NSS `flow-arm`. Two bypasses were
SOURCE VERIFIED in the previous version.

**D1. Untyped include.**
- fw4 treats a `firewall.@include` section without `type` as a **script**
  include, which can run `nft add flowtable …`.
- The old check refused only `type=script`, so an untyped include passed.
- Now anything other than `type=nftables` is refused, with the message naming
  the default (`type=script (default)`).
- The matching check in `nss-wifi-experiment script_include_check` was changed
  the same way.

**D2. nft include files.**
- Rulesets from `/etc/nftables.d/*.nft` and typed nftables includes are pulled
  in with `include "…"`. The old check scanned only the generated ruleset text,
  not the included files.
- The new `nss_ecm_include_conflict` refuses:
  - an include line that isn't exactly `include "path"`;
  - an unreadable or non-regular included file;
  - any `flowtable` or nested `include` word in an included file, with
    comments stripped.

The patch is regenerated against the pinned fixture with patience diff, and it
applies cleanly to blob `d9ac8a19`.

Results:
- HOST TESTED: `tests/host/test_fw4_ecm_flowtable_guard.py` 21/21 against the
  real fixture.
- Negative control: the old patch plus the old `flow-arm` fails the 6 new bypass
  tests, and the 3 controls still pass.
- `busybox ash -n` passes on the patched fw4. `dash -n` cannot parse fw4's
  upstream `1000>$LOCK`, and fw4 runs under ash.

Residual (HYPOTHESIS, accepted): this is a text scan. An include that builds a
flowtable from parts the scan doesn't see (for example a `define` expanded
inside a flowtable statement in a file the scan reads) is refused only if the
`flowtable` keyword appears. Since the keyword must appear for nft to create
one, the scan is complete for nft syntax. It does not cover a script include,
which is refused outright.

## E. ECM initialisation in `nss-dwmac-up` (commit `9feb54d`)

SOURCE VERIFIED, on Linux 6.18:
- `nf_ct_ecache_ext_add` adds the event cache to a conntrack only when
  `net.netfilter.nf_conntrack_events` is 1, or when it is 2 and a ctnetlink
  listener exists.
- ECM uses `nf_conntrack_register_notifier` and needs `IPCT_DESTROY`.
- With the 6.18 default of 2 and no ctnetlink listener, conntracks created
  before or without a listener carry no ECACHE. ECM then never sees their
  destroy, so accelerated rules can outlive their connection.

Changes:
1. Before ECM loads, `sysctl -qw net.netfilter.nf_conntrack_events=1`, with a
   readback check. A failure is fatal (`failed_ecm`) in experimental mode and a
   WARN in wired mode.
2. Idempotent load: `[ -d /sys/module/ecm ] || modprobe ecm front_end_selection=1`.
   A bare `modprobe ecm` would have taken the module's default front end.
3. After readiness, experimental mode requires `/sys/kernel/debug/ecm/ecm_nss_ipv4`,
   which proves the NSS front end. Otherwise `failed_ecm` is recorded.
4. After `defunct_all`, `echo f > /proc/net/nf_conntrack` flushes conntracks
   created before the events setting, so none lacks ECACHE.

Ordering: conntrack events → flow-arm (experimental) → ECM load → readiness →
front-end check → defunct/flush.

Results:
- HOST TESTED: `tests/host/test_nss_dwmac_ecm_gate.py` 9/9.
- The old file fails the harness at setUpClass, because the START marker is
  missing.
- `tests/nss-wifi-experiment.test.sh` 100/100 under dash and ash. The
  `failed_ecm` count went from 3 to 5 by design (commit `39e078e`).
- `dash -n` and `busybox ash -n` pass.

Not HARDWARE VERIFIED: the flush happens once at bring-up. Flows open at that
moment are dropped from conntrack and re-learned. That is expected to be
harmless on a boot-time path, but is unobserved.

## F2. Wired-only ECM vs LuCI flow offloading (revisited; commit `2d8492f`)

The earlier decision kept the owner marker experimental-only. That left
Sply's concern open:
- In wired-only mode, ECM loaded even with `flow_offloading=1`.
- A flowtable enabled later from LuCI would take established flows from their
  ingress hook, ahead of the hooks ECM classifies from. ECM then never sees
  those flows, and the firmware exceptions every packet.

The compatibility cost of the experimental guard (it refuses script includes,
stop and flush) was a reason not to reuse it as-is. It was not a reason to
leave the conflict open.

**Correction: one owner per boot, and the firewall config is never rejected
at boot.**

1. **Boot.** If `firewall.@defaults[0].flow_offloading=1`, or an nft flowtable
   is live, wired mode does not load ECM. It prints a WARN, and the flowtable
   owns established flows. Conntrack events, the defunct and the flush are
   skipped with it.
2. **Otherwise ECM loads.** Once its NSS front end exists, `nss-dwmac-up`
   writes `mode=wired-ecm` to `/run/nss-ecm-flow-owner`. It does this under the
   fw4 lock and only while no flowtable is live; if a flowtable appeared, it
   WARNs and writes nothing.
3. **fw4 guard with `mode=wired-ecm`.** It refuses only a ruleset, or an nft
   include, that adds a flowtable, and it keeps the previous firewall state.
   - Script includes, `fw4 stop`, `fw4 flush` and `reload-sets` stay allowed,
     because they do not change flow ownership.
   - The refusal message says the saved setting takes effect after a reboot,
     and step 1 then honours it.
   - Any other or unreadable marker content keeps every strict check
     (experimental mode).

Results:
- HOST TESTED in `test_nss_dwmac_ecm_gate.py`:
  - flow_offloading=1, or a live flowtable → no modprobe, no marker;
  - wired ECM → marker `mode=wired-ecm`;
  - no NSS front end → no marker;
  - experimental mode never writes the wired marker.
- HOST TESTED in `test_fw4_ecm_flowtable_guard.py`:
  - a LuCI reload is refused and the state restored;
  - an nftables.d flowtable is refused;
  - script includes, stop and flush are allowed under wired;
  - an unknown marker stays strict.
- Negative control on the old sources: the ECM harness errors, and 2 wired fw4
  tests fail.

**Script includes that create a flowtable (commit `11877dd`).**

Wired mode keeps script includes, and one can run `nft add flowtable` after
the ruleset check. That is a supported configuration: fw4 runs script includes
after loading the ruleset. Before this commit it left ECM and the flowtable
both accelerating until reboot.

Now, right after the includes run, the guard checks for a live flowtable under
`mode=wired-ecm` and hands ownership over:
- it sets `front_end_ipv4_stop` and, if present, `front_end_ipv6_stop`, so ECM
  takes no new flows;
- it writes `ecm_db/defunct_all`, so ECM's accelerated flows return to the
  host path and the flowtable;
- it removes the marker. Next boot, `nss-dwmac-up` sees the flowtable and
  leaves ECM out.

If ECM cannot be stopped, fw4 exits non-zero, names the conflict and keeps the
marker.

HOST TESTED: 5 tests (the hand-over with and without the IPv6 front end, the
failure report, no flowtable, and experimental mode untouched). The previous
patch fails the 3 hand-over tests.

**Transient limit (HYPOTHESIS, hardware-verify):** between the script's
flowtable and the hand-over (the rest of the includes run), new flows can be
split between the two paths. The datapath argument is that no single flow is
owned by both:
- an ECM-accelerated flow bypasses the host, so the flowtable never sees it;
- a flowtable flow bypasses the hooks ECM classifies from.

The defunct then makes the flowtable the only owner. This is not proven on
hardware, and it stays on the release-blocker list until it is.

**Residual (documented):**
- LuCI shows the refused reload as a firewall error until reboot.
- The guard only exists in builds that carry the fw4 patch. Without it, the
  boot-time choice in step 1 still applies.
- HARDWARE UNVERIFIED.
