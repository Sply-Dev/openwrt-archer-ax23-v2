import importlib.util
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "tools/validation/ax23_report.py"
spec = importlib.util.spec_from_file_location("ax23_report", MODULE)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class R1TelemetryTests(unittest.TestCase):
    def test_radio_and_pdev_identities_are_not_flattened(self):
        text = ("capture_schema_version=2\nboard=ax23\nsource_revision=rev\nfit_sha256=abc\n"
                "uptime_s=10\n[/sys/kernel/debug/qca-nss-drv/stats/wifili]\n"
                "<<+ INTERNAL: IPQ5018\n<<+ PDEV 0 radio=internal-0\ntx_sent_count = 11\n"
                "<<+ ATTACH 1: QCN6122\n<<+ PDEV 0 radio=attached-0\ntx_sent_count = 22\n")
        _, counters = report.r1_snapshot(text)
        self.assertIn("/sys/kernel/debug/qca-nss-drv/stats/wifili|INTERNAL IPQ5018 / PDEV 0 radio=internal-0|tx_sent_count", counters)
        self.assertIn("/sys/kernel/debug/qca-nss-drv/stats/wifili|ATTACH 1 QCN6122 / PDEV 0 radio=attached-0|tx_sent_count", counters)
        self.assertEqual(len(counters), 2)

    def test_missing_values_are_unavailable_not_zero(self):
        before = "board=ax23\nsource_revision=r\nuptime_s=10\n"
        after = "board=ax23\nsource_revision=r\nuptime_s=11\n"
        verdict, _, rows = report.r1_pair(before, after)
        self.assertEqual(verdict, "INCONCLUSIVE")
        self.assertTrue(any("UNAVAILABLE" in row for row in rows))
        self.assertEqual(report.r1_snapshot(before)[1], {})

    def test_operator_missing_marker_is_not_a_valid_matching_identity(self):
        text = "fit_sha256=OPERATOR-SUPPLIED-MISSING\nuptime_s=10\n"
        meta, _ = report.r1_snapshot(text)
        self.assertNotIn("fit_sha256", meta)

    def test_late_attached_radio_block_survives_old_40_line_cutoff(self):
        text = ("[/sys/kernel/debug/qca-nss-drv/stats/wifili]\n" + "ignored = 0\n" * 45 +
                "<<+ ATTACH 1: QCN6122\n<<+ PDEV 2 radio=remote-2\ntx_sent_count = 73\n")
        _, counters = report.r1_snapshot(text)
        self.assertIn("/sys/kernel/debug/qca-nss-drv/stats/wifili|ATTACH 1 QCN6122 / PDEV 2 radio=remote-2|tx_sent_count", counters)

    def test_reset_and_schema_mismatch_are_conservative(self):
        a = ("capture_schema_version=2\nboard=ax23\nsource_revision=r\nfit_sha256=f\nuptime_s=2\n"
             "[/sys/kernel/debug/qca-nss-drv/stats/wifili]\n<<+ PDEV 0 radio=x\ntx_sent_count=30\n")
        b = a.replace("capture_schema_version=2", "capture_schema_version=3").replace("uptime_s=2", "uptime_s=3").replace("=30", "=4")
        verdict, why, rows = report.r1_pair(a, b)
        self.assertEqual(verdict, "INCONCLUSIVE")
        self.assertIn("schema mismatch", why)
        self.assertTrue(any("WITHHELD" in row for row in rows))

    def test_counter_reset_is_not_a_negative_delta(self):
        a = ("board=ax23\nsource_revision=r\nfit_sha256=f\nuptime_s=2\n"
             "[/sys/kernel/debug/qca-nss-drv/stats/wifili]\n<<+ PDEV 0 radio=x\ntx_sent_count=30\n")
        b = a.replace("uptime_s=2", "uptime_s=3").replace("=30", "=4")
        verdict, why, rows = report.r1_pair(a, b)
        self.assertEqual(verdict, "INCONCLUSIVE")
        self.assertIn("aggregate counters", why)
        self.assertTrue(any("COUNTER-RESET" in row for row in rows))

    # The headers exactly as qca-nss-drv prints them (REfgZqHG), where both
    # SoCs label their first PDEV wifili[0]_...
    DRIVER = ("capture_schema_version=2\nboard=ax23\nsource_revision=r\nfit_sha256=f\nuptime_s=10\n"
              "[/sys/kernel/debug/qca-nss-drv/stats/wifili]\n"
              "<<<<<<<<<<<<<<<<<<<<<<<<<<<<<< INTERNAL: IPQ5018 >>>>>>>>>>>>>>>>>>>>>>>>>>>>>>\n"
              "<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<< PDEV 0 >>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>\n"
              "\twifili[0]_tx_desc_alloc_fail        = 0               special\n"
              "<<<<<<<<<<<<<<<<<<<<<<<<<<<<<< ATTACH 0: QCN6122 >>>>>>>>>>>>>>>>>>>>>>>>>>>>>>\n"
              "<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<< PDEV 0 >>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>\n"
              "\twifili[0]_tx_desc_alloc_fail        = 182283          special\n"
              "\twifili[0]_tx_enqueue                    = 678018          special\n"
              "[/sys/kernel/debug/qca-nss-drv/stats/cpu_load_ubi]\n"
              "CPU Utilization:\nNote: Averaged over 1 second\n\nCore 0:\nMin\tAvg\tMax\n 1%\t 9%\t 30%\n"
              "[ethtool -S wan]\nNIC statistics:\n     dot3OutPauseFrames: 4097\n"
              "[ethtool -S lan1]\nNIC statistics:\n     dot3OutPauseFrames: 445260\n")

    def test_driver_block_headers_keep_the_two_socs_apart(self):
        _, c = report.r1_snapshot(self.DRIVER)
        w = "/sys/kernel/debug/qca-nss-drv/stats/wifili"
        self.assertEqual(c[f"{w}|INTERNAL IPQ5018 / PDEV 0|wifili[0]_tx_desc_alloc_fail"], 0)
        self.assertEqual(c[f"{w}|ATTACH 0 QCN6122 / PDEV 0|wifili[0]_tx_desc_alloc_fail"], 182283)
        flat = report.counters(self.DRIVER)
        self.assertEqual(flat["wifili.internal.pdev0.tx_desc_alloc_fail"], 0)
        self.assertEqual(flat["wifili.attach0.pdev0.tx_desc_alloc_fail"], 182283)

    def test_per_port_switch_counters_and_ubi_load_do_not_collide(self):
        _, c = report.r1_snapshot(self.DRIVER)
        self.assertEqual(c["ethtool -S wan|dot3OutPauseFrames"], 4097)
        self.assertEqual(c["ethtool -S lan1|dot3OutPauseFrames"], 445260)
        u = "/sys/kernel/debug/qca-nss-drv/stats/cpu_load_ubi"
        self.assertEqual((c[f"{u}|core0|min_percent"], c[f"{u}|core0|avg_percent"], c[f"{u}|core0|max_percent"]), (1, 9, 30))
        flat = report.counters(self.DRIVER)
        self.assertEqual((flat["ethtool -S wan.dot3OutPauseFrames"], flat["ethtool -S lan1.dot3OutPauseFrames"]), (4097, 445260))

    def test_driver_format_pair_reports_the_descriptor_delta(self):
        after = (self.DRIVER.replace("uptime_s=10", "uptime_s=20")
                 .replace("= 182283", "= 736703").replace("= 678018", "= 1435051"))
        verdict, _, rows = report.r1_pair(self.DRIVER, after)
        self.assertEqual(verdict, "INCONCLUSIVE")
        self.assertIn("/sys/kernel/debug/qca-nss-drv/stats/wifili|ATTACH 0 QCN6122 / PDEV 0|"
                      "wifili[0]_tx_desc_alloc_fail: 182283 -> 736703 (+554420)", rows)
        v, why, _ = report.offload_verdict(self.DRIVER, after + "[/sys/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count]\n3\n")
        self.assertIn("COUNTERS-MISSING", why)  # no ECM gauge in the before capture: never inferred


if __name__ == "__main__":
    unittest.main()
