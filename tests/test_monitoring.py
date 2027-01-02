"""Regression cases for derived metrics, history, and recovery without a live battery."""

import importlib.util
import sys
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "pytes_monitoring_under_test",
    SOURCE / "custom_components" / "pytes_console" / "monitoring.py",
)
monitor = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = monitor
SPEC.loader.exec_module(monitor)


def pack(**changes):
    return {**dict.fromkeys(monitor.CELLS, 3.25), "soc": 60, "current": -10,
            "power": -520, "voltage": 52, "capacity_actual": 100, "temperature": 23,
            **changes}


class MonitoringTest(unittest.TestCase):
    def test_stack_uses_each_modules_capacity_and_power(self):
        modules = {1: pack(), 2: pack(capacity_actual=0, capacity_nominal=50)}
        result = monitor.stack_metrics(modules, 10, 98)
        self.assertEqual(result["total_power"], -1040)
        self.assertEqual(result["total_current"], -20)
        self.assertEqual(result["usable_energy"], 3.9)
        self.assertEqual(result["free_energy"], 3.12)
        self.assertEqual(result["time_to_limit"], 225)
        self.assertEqual(result["health_score"], 98)
        charging = monitor.stack_metrics({1: pack(current=10, power=520)}, 70, 99)
        self.assertEqual(charging["time_to_limit"], 240)
        self.assertEqual(charging["usable_energy"], 0)

    def test_missing_and_idle_readings(self):
        result = monitor.stack_metrics({1: pack(), 2: {}}, 10, 98)
        self.assertEqual(result, {})
        self.assertNotIn("time_to_limit", monitor.stack_metrics({1: pack(power=49)}, 10, 98))
        self.assertIsNone(monitor.load_imbalance({1: pack(), 2: {}}))
        self.assertEqual(monitor.load_imbalance({1: pack(current=-1), 2: pack(current=0)}), ())

    def test_jump_and_cell_sum_boundaries(self):
        new = {1: pack(voltage=52.1, soc=65, temperature=18)}
        self.assertEqual(monitor.suspicious(new, {1: pack()}), {(1, "soc"), (1, "temperature")})
        new = {1: pack(voltage=53)}
        self.assertEqual(monitor.suspicious(new, {1: pack()}), {(1, "voltage"), (1, "sum")})
        self.assertNotIn("health_score", monitor.stack_metrics(new, 10, 98))
        del new[1][monitor.CELLS[0]]
        self.assertFalse(monitor.suspicious(new, {}))

    def test_replacement_still_checks_its_own_cell_sum(self):
        previous = {1: pack(serial_number="old")}
        replacement = {1: pack(serial_number="new", soc=90, voltage=53)}
        self.assertEqual(monitor.suspicious(replacement, previous), {(1, "sum")})

    def test_health_penalties_and_reversed_load(self):
        modules = {1: pack(), 2: pack(current=1, cell_01_voltage=3.29)}
        self.assertEqual(monitor.load_imbalance(modules), (2,))
        result = monitor.stack_metrics(modules, 10, 98)
        self.assertEqual(result["health_score"], 78)
        self.assertEqual(result["health_details"]["uneven_load"], 10)

    def test_polling_is_opt_in(self):
        opts = {"scan_interval": 30}
        self.assertEqual(monitor.poll_delay(opts, 500), 30)
        opts["adaptive_polling"] = True
        for power, expected in ((None, 30), (49, 60), (50, 30), (-500, 10), (1000, 10)):
            self.assertEqual(monitor.poll_delay(opts, power), expected)

    def test_fallback_requires_two_clean_overviews(self):
        r = monitor.Recovery()
        for _ in range(3):
            r.finish(False, True)
        self.assertEqual(r.basics, 2)
        r.finish(True, True)
        self.assertEqual(r.basics, 1)
        r.finish(False, True)
        self.assertEqual(r.basics, 2)
        for _ in range(3):
            r.finish(True, True)
        self.assertEqual((r.failures, r.basics), (0, 0))

    def test_link_history_survives_reload_and_expires(self):
        history = monitor.History()
        history.record(0, False, 300)
        stats = history.record(60, True, 100)
        self.assertEqual(stats, {
            "link_quality": 50, "attempts": 2, "errors": 1, "mean_ms": 200, "max_ms": 300,
        })
        saved = {"link": {**history.link, "2": [1, 2, 1, 0], "invalid": []}}
        other = monitor.History()
        self.assertEqual(other.restore(saved, 120), stats)
        self.assertEqual(other.quality(86400)["link_quality"], 100)
        self.assertEqual(other.quality(86460), {})

    def test_daily_pattern_is_scoped_to_serial(self):
        history = monitor.History()
        module = pack(cell_01_voltage=3.28, serial_number="first")
        for day in (0, 86400):
            for _ in range(4):
                self.assertFalse(history.observe(day, {1: module}))
            findings = history.observe(day, {1: module})
        self.assertEqual(findings, ["M1 · Z01 (2 d)"])
        self.assertFalse(history.observe(86400, {1: dict(module, serial_number="new")}))
        self.assertFalse(history.observe(7 * 86400, {1: module}))
