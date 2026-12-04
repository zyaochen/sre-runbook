"""Tests for arith.py against the worked examples in the book: python3 -m unittest discover -s tools"""

import contextlib
import io
import unittest

import arith


class ArithTest(unittest.TestCase):
    def test_budget_and_burn(self):
        self.assertAlmostEqual(arith.budget_minutes(0.999), 43.2)  # SRE-02, SRE-06
        self.assertAlmostEqual(arith.burn_rate(0.0144, 0.999), 14.4)  # SRE-02 §4
        self.assertAlmostEqual(arith.burn_rate(0.036, 0.999), 36)  # SRE-06

    def test_series_parallel(self):
        self.assertAlmostEqual(
            arith.series([0.999] * 10), 0.99004, places=5
        )  # SRE-02, SRE-03
        self.assertAlmostEqual(arith.series([0.9995] * 5), 0.99750, places=5)  # SRE-03
        self.assertAlmostEqual(arith.parallel([0.99, 0.99]), 0.9999)
        self.assertAlmostEqual(
            arith.k_of_n(3, 2, 0.99), 0.999702, places=6
        )  # SRE-03 §2.1
        self.assertAlmostEqual(arith.k_of_n(4, 3, 0.99), 0.999408, places=6)
        self.assertAlmostEqual(arith.k_of_n(5, 3, 0.99), 0.999990, places=6)
        self.assertAlmostEqual(
            arith.common_cause(2, 0.01, 0.005), 0.005025, places=6
        )  # SRE-03 §2.2
        self.assertAlmostEqual(arith.series([0.999] * 1024), 0.3590, places=4)  # SRE-23

    def test_fanout(self):
        self.assertAlmostEqual(
            arith.fanout(0.01, 100), 0.634, places=3
        )  # SRE-02, SRE-04
        self.assertAlmostEqual(arith.fanout(1e-4, 2000), 0.181, places=3)  # SRE-04
        self.assertAlmostEqual(arith.fanout(0.01, 50), 0.395, places=3)

    def test_queueing_and_overload(self):
        self.assertAlmostEqual(arith.mm1_response(10, 0.9), 100)  # SRE-10 §3
        self.assertAlmostEqual(arith.mm1_response(10, 0.99), 1000)
        with self.assertRaises(ValueError):
            arith.mm1_response(10, 1.0)
        self.assertAlmostEqual(arith.headroom(3), 2 / 3)  # SRE-10, SRE-12
        self.assertEqual(arith.retry_amplification(3, 3), 64)  # SRE-10, SRE-15
        self.assertAlmostEqual(arith.uniform_wait(120, 180), 76)  # SRE-20
        self.assertAlmostEqual(arith.client_reject(1000, 400), 200 / 1001)  # SRE-10
        self.assertEqual(arith.client_reject(1000, 600), 0)

    def test_statistics(self):
        self.assertAlmostEqual(
            arith.poisson_z(6000, 0.001, 0.002), 2.45, places=2
        )  # SRE-09 §3.5
        self.assertAlmostEqual(arith.poisson_z(60000, 0.001, 0.002), 7.75, places=2)
        self.assertAlmostEqual(
            arith.two_sample_z(12, 6000, 594, 594000), 2.43, places=2
        )  # SRE-09 §3.6
        self.assertEqual(round(arith.sample_size(0.001, 0.002)), 23127)
        self.assertEqual(round(arith.sample_size(0.001, 0.005)), 2144)
        self.assertEqual(round(arith.sample_size(0.001, 0.0015)), 83425)
        exact, rule = arith.zero_failure_bound(300)
        self.assertAlmostEqual(exact, 0.00994, places=5)
        self.assertAlmostEqual(rule, 0.01)
        fp, share = arith.precision(1_440_000, 0.001, 4.5)  # SRE-24 §2
        self.assertAlmostEqual(fp, 1440)
        self.assertAlmostEqual(share, 0.0031, places=4)
        self.assertAlmostEqual(
            arith.sampling_rel_error(0.01, 1000), 0.315, places=3
        )  # SRE-05 §7.4

    def test_dr(self):
        self.assertAlmostEqual(
            arith.quorum_loss(3, 0.01), 2.98e-4, places=6
        )  # SRE-14 §3.3
        self.assertAlmostEqual(arith.quorum_loss(4, 0.01), 5.92e-4, places=6)
        self.assertAlmostEqual(arith.quorum_loss(5, 0.01), 9.85e-6, places=8)
        self.assertAlmostEqual(
            arith.mttr_half_width(316, 100), 73.5, places=1
        )  # SRE-17 §9.3
        self.assertAlmostEqual(
            arith.availability(500, 0.5), 0.999, places=3
        )  # SRE-11 §1.4
        self.assertAlmostEqual(arith.conflict(0.1, 1), 0.0952, places=4)  # SRE-12

    def test_cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(arith.main(["samplesize", "0.1", "0.2"]), 0)
            self.assertEqual(arith.main(["nope"]), 2)
            self.assertEqual(arith.main(["mm1", "10", "100"]), 2)
        self.assertIn("23,127", out.getvalue())


if __name__ == "__main__":
    unittest.main()
