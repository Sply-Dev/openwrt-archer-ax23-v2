# AX23 v2 NSS: message ABI review (Workstream H)

## H1. `NSS_WIFILI_RADIO_BUF_CFG`: length 8 vs 12, NULL callback

SOURCE VERIFIED, in ath11k (nss-extra) `ath11k_nss_radio_buf_cfg` as shipped:

| Item | Shipped | Correct |
|---|---|---|
| `nss_cmn_msg_init` length | 8 (`sizeof` of a 2-field subset) | `sizeof(struct nss_wifili_radio_cfg_msg)` = 12 |
| callback | NULL | `ath11k_nss_wifili_event_receive` |
| wait | none: fire and forget | `reinit_completion`, wait `ATH11K_NSS_MSG_TIMEOUT_MS` (5000), check the response |

Consequences:
- The firmware received a message that declared 4 bytes less than the struct it
  parses. Whether the firmware reads the declared length or the struct size is
  HYPOTHESIS. Either way the last field rode outside the declared message.
- `nss_wifili_handler` drops a response whose `cm.cb` is NULL, because only
  NOTIFY responses use the registered callback. A NACK was therefore invisible,
  and the radio carried on with unconfirmed buffer counts while the host
  believed its values were set.

Patch `ath11k-ports/999-999-10`:
- Uses the full length and the event callback.
- Adds `NSS_WIFILI_RADIO_BUF_CFG` to the `event_receive` completion cases.
- Waits for the ACK and fails the range on NACK or timeout.

**Reply correlation (final form; `d9c4735` was not enough):**

The firmware reply carries no request id, so correlation rests on these points.
- **Per SoC.** The callback context is the `ab` registered for the SoC's
  wifili interface (`subsys_dp_register[if].ndev`). IPQ5018 and QCN6122 are
  separate `ab`s, each with one pdev, and pdev init on an `ab` is serial.
- **Own completion.** RADIO_BUF_CFG uses `buf_cfg_complete` and
  `buf_cfg_response`. Its reply can never satisfy PDEV_INIT, START or any other
  wait, even if the callback runs while the requester is timing out (the
  window `d9c4735`'s flag left open).
- **Timeout, then no further request.** A timeout sets `buf_cfg_wedged`, which
  is kept across recovery, and the sender refuses before sending. Every request
  was therefore either answered before the next one, or was the last request
  on that SoC. A late ACK or NACK has no newer request to answer.
- **State after a timeout is uncertain.** The firmware may or may not have
  applied the request; the host only stops sending on that SoC.
- **Teardown.** After `nss_unregister_wifili_if` the context is NULL and NSS
  drops the reply. That is the same lifetime rule as every other wifili
  message.
- **Test.** `tests/host/test_ath11k_radio_buf_cfg_patch.py` pins these
  invariants on the patch: 6/6, and the `d9c4735` patch is rejected. There is
  no ath11k runtime harness.

**Risk (hardware-verify item):** a firmware that never answers costs one 5 s
wait per radio at attach. Firmware
12.2-156 is expected to answer, because the message has a response type in the
wifili interface, but this is not observed yet.

Results:
- HOST TESTED: patch application only.
- TARGET COMPILED: see the integrated validation doc.
- HARDWARE VERIFIED: no.

## H2. Other wifili messages reviewed

- The `nss_wifili_handler` dispatch and the NULL-callback drop apply to every
  message sent without a callback. On the AX23 attach path, the other
  ath11k-sent messages already pass a callback and wait.
- The new `extra pbuf` sysctl path (C1) uses n2h, not wifili. It returns errno
  values instead of the byte count; see `AX23-NSS-KERNEL-CORRECTNESS.md` C1.

## Not changed

- No NSS firmware or `nss-radio-priority` change.
- No IPQ807x patch was transplanted.
