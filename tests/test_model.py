import unittest
from dataclasses import replace

from renewmargin.model import Scenario, simulate


BASE = Scenario(validity_days=64, first_attempt=60, failures=5,
                interval_hours=24, deployment_hours=0, minimum_hours=48)


class ScheduleTests(unittest.TestCase):
    def test_control_90_days(self):
        result = simulate(replace(BASE, validity_days=90))
        self.assertEqual((result.success_hour, result.margin_hours), (65 * 24, 600))
        self.assertTrue(result.passed)

    def test_fixed_64_days(self):
        result = simulate(BASE)
        self.assertEqual(result.margin_hours, -24)
        self.assertEqual(result.late_hours, 24)
        self.assertFalse(result.passed)

    def test_two_thirds_64_days(self):
        result = simulate(replace(BASE, first_attempt="two_thirds"))
        self.assertEqual(result.first_hour, 43 * 24)
        self.assertEqual(result.deployed_hour, 48 * 24)
        self.assertEqual(result.margin_hours, 384)
        self.assertEqual(result.margin_hours - simulate(BASE).margin_hours, 17 * 24)
        self.assertTrue(result.passed)

    def test_exact_thirds_45_days(self):
        result = simulate(replace(BASE, validity_days=45, first_attempt="two_thirds"))
        self.assertEqual((result.first_hour, result.margin_hours), (720, 240))
        self.assertTrue(result.passed)

    def test_threshold_inclusive(self):
        result = simulate(replace(BASE, failures=0, deployment_hours=48))
        self.assertEqual(result.margin_hours, 48)
        self.assertTrue(result.passed)

    def test_one_hour_short(self):
        result = simulate(replace(BASE, failures=0, deployment_hours=49))
        self.assertEqual((result.margin_hours, result.late_hours), (47, 0))
        self.assertFalse(result.passed)

    def test_expiry_always_fails(self):
        result = simulate(replace(BASE, failures=4, minimum_hours=0))
        self.assertEqual(result.margin_hours, 0)
        self.assertFalse(result.passed)

    def test_non_daily_retries(self):
        result = simulate(replace(BASE, interval_hours=7, deployment_hours=3))
        self.assertEqual(result.margin_hours, 58)

    def test_rounding_is_first_whole_day_at_or_after_fraction(self):
        for days in range(1, 367):
            hour = simulate(replace(BASE, validity_days=days,
                                    first_attempt="two_thirds")).first_hour
            self.assertEqual(hour % 24, 0)
            self.assertLess(hour - 24, days * 16)
            self.assertGreaterEqual(hour, days * 16)

    def test_negative_deployment_invalid(self):
        with self.assertRaises(ValueError):
            replace(BASE, deployment_hours=-1)

    def test_expired_before_first_attempt(self):
        result = simulate(replace(BASE, first_attempt=66, failures=0))
        self.assertEqual(result.late_hours, 48)
        self.assertFalse(result.passed)

    def test_zero_threshold_still_requires_time(self):
        result = simulate(replace(BASE, failures=0, deployment_hours=95, minimum_hours=0))
        self.assertEqual(result.margin_hours, 1)
        self.assertTrue(result.passed)
