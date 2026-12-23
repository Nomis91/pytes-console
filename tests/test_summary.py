"""Verify stack summaries and module deviation detection."""

import importlib.util
from pathlib import Path
import sys
import unittest

SOURCE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "pytes_summary_under_test",
    SOURCE / "custom_components" / "pytes_console" / "summary.py",
)
summary = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = summary
SPEC.loader.exec_module(summary)


class StackSummaryTest(unittest.TestCase):
    def test_summary_prefers_direct_soh_and_caps_capacity_ratio(self):
        result = summary.summarize({
            1: {"voltage": 52.1, "soc": 70, "current": 3, "soh": 90,
                "capacity_actual": 10, "capacity_nominal": 100},
            2: {"voltage": 52.6, "soc": 80, "current": -1,
                "capacity_actual": 104, "capacity_nominal": 100},
        })

        self.assertAlmostEqual(result.average_voltage, 52.35)
        self.assertEqual(result.average_soc, 75)
        self.assertEqual(result.average_soh, 95)
        self.assertEqual(result.charge_status, "charging")
        self.assertEqual(result.compared, {"voltage", "soc", "soh"})
        self.assertEqual(result.deviations, {
            "voltage": (1, 2), "soc": (1, 2), "soh": (1, 2),
        })

    def test_missing_and_invalid_metrics_are_excluded_independently(self):
        result = summary.summarize({
            2: {"voltage": 52.4, "soc": 104, "current": -3,
                "capacity_actual": 50, "capacity_nominal": 100},
            3: {"voltage": 52.2, "soc": 31, "capacity_actual": 98, "capacity_nominal": 0},
        })

        self.assertAlmostEqual(result.average_voltage, 52.3)
        self.assertIsNone(result.average_soc)
        self.assertIsNone(result.average_soh)
        self.assertIsNone(result.charge_status)
        self.assertEqual(result.compared, {"voltage"})
        self.assertFalse(result.deviations)

    def test_single_module_has_means_without_cross_module_comparison(self):
        result = summary.summarize({1: {"soc": 44, "current": -0.1}})

        self.assertEqual(result.average_soc, 44)
        self.assertEqual(result.charge_status, "idle")
        self.assertFalse(result.compared)
        self.assertFalse(result.deviations)

