import math
import unittest
from sentinel.sensitivity import (cm360, convert_hipfire, calculate, measured_gain, monitor_ratio, slider)

class SensTests(unittest.TestCase):
    def test_user_hipfire(self):
        self.assertAlmostEqual(cm360(800, 6), 33.2489, places=3)

    def test_dpi_conversion(self):
        self.assertEqual(convert_hipfire(800, 6, 1600), 3)
        self.assertAlmostEqual(convert_hipfire(800, 6, 800, .02, .002), 60)

    def test_default_center(self):
        hip, pitch, hfov, rows = calculate(800, 6, 6, 90, "4:3")
        self.assertAlmostEqual(hip, pitch)
        self.assertAlmostEqual(hfov, 106.2602, places=3)
        for row in rows:
            self.assertAlmostEqual(row.visual, 50)
            self.assertGreater(row.angular, row.edge)
            self.assertGreater(row.edge, row.visual)

    def test_angular(self):
        _, _, _, rows = calculate(800, 6, 6, 90, "4:3")
        self.assertAlmostEqual(rows[0].angular, 58.5425, places=3)
        self.assertAlmostEqual(rows[1].angular, 146.038, places=2)

    def test_multiplier(self):
        _, _, _, rows = calculate(800, 6, 6, 90, "4:3", .02, .01)
        self.assertAlmostEqual(rows[0].visual, 100)

    def test_calibrate(self):
        measured=measured_gain(30, 90, 50, .02)
        self.assertAlmostEqual(1/(measured*.02), 150)
        _, _, _, rows = calculate(800, 6, 6, 90, "4:3", calibrated_gains={"2.5x":measured})
        self.assertAlmostEqual(rows[1].angular, 150)

    def test_aspect_changes_edge_not_center(self):
        _, _, _, rows_a = calculate(800,6,6,90,"4:3")
        _, _, _, rows_b = calculate(800,6,6,90,"16:9")
        self.assertAlmostEqual(rows_a[1].visual, rows_b[1].visual)
        self.assertNotAlmostEqual(rows_a[1].edge, rows_b[1].edge)

    def test_invalid(self):
        for bad in (0,-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                cm360(bad,6)
        with self.assertRaises(ValueError):
            calculate(800,6,6,100,"4:3")

    def test_rounding_not_clamped(self):
        self.assertEqual(slider(146.2), "146.20 (nearest 146)")
