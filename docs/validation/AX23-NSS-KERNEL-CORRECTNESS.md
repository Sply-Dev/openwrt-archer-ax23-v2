# AX23 v2 NSS: kernel correctness review (Workstream C)

Branch `research/dec15-followup-correctness`. The labels are the campaign's own.
Nothing here is HARDWARE VERIFIED. TARGET COMPILED status is in
`AX23-FOLLOWUP-INTEGRATED-VALIDATION.md`.

## Sources

| Input | Identity |
|---|---|
| nss-drv tarball | `705629dab…`, sha256 `da91403856431c46c197d2c1137bd6b55ba8a39b39ada2435893b24d4a601c67` |
| nss feed | kuncy7/nss-packages `dfbcb50228166ce3d4a4b30ca9716ee48c5f97ab`, 52 patches `0000`..`0154` |
| `nss_n2h.c` fixture (feed-patched) | `tests/fixtures/nss-n2h/nss_n2h.c`, sha256 `96802e4c239206df73494dae1cf0d285e3570630b10de175ba559c6a1334c3b1` |
| ath11k | backports-7.2 with the nss-extra overlay and AX23 ports `999-999-01..05` |

## C1. `nss_n2h_buf_pool_cfg`: extra pbuf pool (patch `nss-drv-ports/0999`)

SOURCE VERIFIED defects in the feed-patched function:

| # | Defect | Consequence |
|---|---|---|
| 1 | The pages of a batch whose send or ACK failed were neither unmapped nor freed | DMA-mapped memory leaked on every failed sysctl write |
| 2 | A timeout freed pages the firmware might still own | The firmware could write into freed memory: use after free |
| 3 | `dma_mapping_error` was not checked | A failed mapping was handed to the firmware |
| 4 | The completion was not re-armed before each send | A late ACK from an earlier batch could complete the next wait |
| 5 | The function returned a positive value on error | Linux 6.18 reports a positive proc-handler return as `write()`'s byte count, so the failure looked like success |
| 6 | There was no single-owner check | Two writers could race on the shared message and completion |

The fix (stage step 3b applies it after the feed patches) works under the
existing semaphore, held for the whole pool:
- It refuses with `-EIO` once an earlier timeout has wedged the core.
- It refuses with `-EPERM` if a pool is already allocated.
- It allocates `GFP_KERNEL` pages and checks every mapping.
- Each batch sends after `reinit_completion`.
- On send failure or NACK it unmaps and frees the batch, then returns `-EIO`.
- On timeout it marks the core wedged and **leaves the pages mapped**,
  because the firmware may own them. That is a bounded leak instead of a use
  after free. It returns `-ETIMEDOUT`.
- If NSS is not ready it returns `-EAGAIN`.
- Every return is 0 or a negative errno.

Results:
- HOST TESTED. `tests/host/test_ax23_nss_n2h_buf_pool.py` compiles the real
  function with gcc against a fixture harness: 12/12 (9 n2h cases, 3
  stage-step cases).
- Negative control: `AX23_N2H_UNPATCHED=1` runs the feed function as shipped,
  and 7 of the 9 n2h cases fail.

## C2. ath11k NSS context teardown (patch `ath11k-ports/999-999-09`)

SOURCE VERIFIED. These are the guards around the review's lines 3624, 3492 and 3162:

- `ath11k_nss_init`: an attach that reached INITIALIZED and then failed returned
  without unregistering. The error path now goes through `unregister`, and
  `ab->nss.ctx` is cleared after it.
- `ath11k_nss_pdev_init` unregister path and `ath11k_nss_pdev_deinit`:
  `ar->nss.ctx` is now cleared after unregister. `pdev_deinit` returns 0 when
  the context is already gone, so a second teardown is a no-op instead of
  using a stale handle.
- `ath11k_nss_reset` returns early with no context and clears it after unregister.

Results:
- HOST TESTED: patch application only. It applies alone, and stacked with
  10 (and 11 on the experiment branch), on the 6.18 base copy.
- There is no unit harness for ath11k. The runtime behaviour is HYPOTHESIS until
  an attach-failure path is exercised on hardware.

## C3. `NSS_MEM_PROFILE_LOW` connection count: 512 vs the 1023 quanta mask

SOURCE VERIFIED. **Not patched:** this is a documentation finding.

- `nss_core.c:1877` calls `nss_ipv4_update_conn_count(512)` (and the ipv6 one)
  for the LOW profile. Those functions reject any count with
  `count & NSS_NUM_CONN_QUANTA_MASK` set (mask 1023), and 512 & 1023 ≠ 0, so the
  call returns `-EINVAL`.
- The return value is ignored, and `nss_warning` compiles to `pr_debug` or
  nothing. The firmware therefore stays at its default of
  `NSS_FW_DEFAULT_NUM_CONN` = 1024 per IP family.
- The boot log line "512 connections per IP family" is misleading.
- ECM's accel limit mode is UNLIMITED, so nothing else enforces 512.

Impact: there are more connection slots than the profile claims, and so
slightly more firmware memory. It is harmless on the measured boots, but a fix
would be either to log the real count or to send 1024 explicitly.
HYPOTHESIS: the firmware rounds sizes to the quanta. Deferred, because
changing the count is a firmware-memory decision that needs a hardware A/B.

## C4. TCL ring slots (finding only)

SOURCE VERIFIED. `DP_TCL_NUM_RING_MAX` = 3, but IPQ5018 and QCN6122 allocate one
TCL data ring. In the NSS ring configuration, slots 1 and 2 carry `ring_id` 0,
so they alias `srng_list[0]` (REO2SW1).

The impact is a HYPOTHESIS. The NSS firmware only uses the slots that
`tcl_ring_num` advertises (still to be confirmed from the firmware side). Not
patched; listed for the maintainers in the handover.

## C5. Patch 10 (RADIO_BUF_CFG length and ACK)

See `AX23-NSS-MESSAGE-ABI-REVIEW.md`. This includes the stale-reply fix,
`d9c4735`.

## Targeted ARM64 build

See `AX23-FOLLOWUP-INTEGRATED-VALIDATION.md` ("Target compile"), which records
the outcome and the module checks: ARM64, vermagic, dependencies, symbols, and
GPL/namespace.
