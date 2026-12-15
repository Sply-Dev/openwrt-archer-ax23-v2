"""Invariants of ath11k port 999-999-10 (RADIO_BUF_CFG reply correlation).

The firmware reply has no request id, so correctness rests on three
properties of the patch, checked on its added lines: the reply only touches
RADIO_BUF_CFG's own completion, a timeout wedges the SoC before any later
request, and the wedge is checked before every send. (No ath11k runtime
harness exists; d9c4735's shared-completion version fails these checks.)
"""
import re
import unittest
from pathlib import Path

PATCH = Path(__file__).resolve().parents[2] / \
    "research/wifi-nss-ref-b/ath11k-ports/999-999-10-ax23-ath11k-nss-radio-buf-cfg-length-and-ack.patch"


def post_patch(text):
    """The post-patch text of all hunks, in file order (context and added lines)."""
    return "\n".join(l[1:] for l in text.splitlines()
                     if l[:1] in (" ", "+") and not l.startswith("+++"))


class RadioBufCfgReplyCorrelation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PATCH.read_text()
        cls.case = cls.text[cls.text.index("case NSS_WIFILI_RADIO_BUF_CFG:"):]
        cls.case = cls.case[:cls.case.index("break;")]
        src = post_patch(cls.text)
        # From the RADIO_BUF_CFG sender's entry check to its return.
        start = src.index("buf_sz = min(buf_sz, ATH11K_NSS_256M_TX_DESC_LIMIT)")
        start = src.rindex("if (ath11k_nss_256m_enabled(ar->ab))", 0, start)
        start = src.rindex("\n\n", 0, start - 2)  # include the entry check above it
        cls.fn = src[start:src.index("acked", start)]

    def test_full_message_length_and_callback(self):
        self.assertIn("sizeof(struct nss_wifili_radio_cfg_msg)", self.fn)
        self.assertIn("ath11k_nss_wifili_event_receive", self.fn)

    def test_reply_never_touches_the_shared_completion(self):
        self.assertIn("complete(&ab->nss.buf_cfg_complete)", self.case)
        self.assertNotRegex(self.case, r"&ab->nss\.complete\b")
        self.assertNotRegex(self.case, r"ab->nss\.response\b")

    def test_request_waits_on_its_own_completion(self):
        self.assertIn("reinit_completion(&ar->ab->nss.buf_cfg_complete)", self.fn)
        self.assertIn("wait_for_completion_timeout(&ar->ab->nss.buf_cfg_complete", self.fn)
        self.assertNotRegex(self.fn, r"&ar->ab->nss\.complete\b")

    def test_timeout_wedges_before_any_later_request(self):
        wedge_check = self.fn.index("if (ar->ab->nss.buf_cfg_wedged)")
        send = self.fn.index("nss_wifili_tx_msg(")
        self.assertLess(wedge_check, send)
        timeout = self.fn[self.fn.index("wait_for_completion_timeout"):]
        timeout = timeout[:timeout.index("ret = -ETIMEDOUT;")]
        self.assertIn("buf_cfg_wedged = true;", timeout)

    def test_completion_initialised_with_the_soc(self):
        self.assertIn("+\tinit_completion(&ab->nss.buf_cfg_complete);", self.text)

    def test_timeout_stops_the_remaining_ranges(self):
        self.assertRegex(self.text, r"\+\s+if \(ret == -ETIMEDOUT\)\n\+\s+break;")


if __name__ == "__main__":
    unittest.main()
