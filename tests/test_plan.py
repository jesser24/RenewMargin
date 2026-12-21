"""Cross-check analytical limits against the forward simulation."""

import unittest
from dataclasses import replace
from itertools import product

from renewmargin.model import Scenario, plan, simulate


BASE = Scenario(validity_days=64, first_attempt=60, failures=5,
                interval_hours=24, deployment_hours=0, minimum_hours=48)


class PlanTests(unittest.TestCase):
    def test_late_schedule(self):
        limits = plan(BASE)
        self.assertEqual(limits.latest_start_day, 57)
        self.assertEqual(limits.max_failures, 2)
        self.assertEqual(limits.max_interval_hours, 9)
        self.assertEqual(limits.min_validity_days, 67)
        self.assertEqual(simulate(replace(BASE, interval_hours=9)).margin_hours, 51)
        self.assertEqual(simulate(replace(BASE, interval_hours=10)).margin_hours, 46)

    def test_adjusted_schedule(self):
        limits = plan(replace(BASE, first_attempt="two_thirds"))
        self.assertEqual(limits.latest_start_day, 57)
        self.assertEqual(limits.max_failures, 19)
        self.assertEqual(limits.max_interval_hours, 91)
        self.assertEqual(limits.min_validity_days, 21)

    def test_just_enough_time_at_issuance(self):
        limits = plan(Scenario(2, 0, 0, 24, 0, 48))
        self.assertEqual(limits.latest_start_day, 0)
        self.assertEqual(limits.max_failures, 0)

    def test_minimum_zero_still_requires_positive_margin(self):
        limits = plan(Scenario(1, 0, 0, 1, 0, 0))
        self.assertEqual(limits.latest_start_day, 0)
        self.assertEqual(limits.max_failures, 23)
        self.assertEqual(limits.latest_success_hour, 23)
        self.assertEqual(limits.latest_deployment_hour, 23)
        self.assertIsNone(limits.max_interval_hours)
        self.assertEqual(limits.min_validity_days, 1)
        self.assertEqual(plan(Scenario(1, "two_thirds", 0, 1, 0, 0)).min_validity_days, 3)
        for failures, maximum in ((1, 23), (23, 1), (24, None)):
            with self.subTest(failures=failures):
                case = Scenario(1, 0, failures, 1, 0, 0)
                self.assertEqual(plan(case).max_interval_hours, maximum)

    def test_infeasible_even_with_immediate_success(self):
        limits = plan(Scenario(1, 0, 0, 1, 24, 0))
        self.assertIsNone(limits.latest_start_day)
        self.assertIsNone(limits.max_failures)
        self.assertIsNone(limits.latest_success_hour)
        self.assertEqual(limits.latest_deployment_hour, 23)

    def test_no_start_for_given_failures_but_success_possible(self):
        limits = plan(Scenario(1, 0, 1, 24, 0, 1))
        self.assertIsNone(limits.latest_start_day)
        self.assertEqual(limits.max_failures, 0)

    def test_only_earlier_start_can_work(self):
        limits = plan(Scenario(3, 3, 1, 12, 1, 1))
        self.assertEqual(limits.latest_start_day, 2)
        self.assertIsNone(limits.max_failures)

    def test_limits_match_exhaustive_search(self):
        cases = product((1, 2, 4), (0, 1, "two_thirds"), (0, 1, 4),
                        (7, 24, 30), (0, 5, 24), (0, 1, 23, 48))
        for values in cases:
            case = Scenario(*values)
            with self.subTest(case=case):
                limits = plan(case)
                days = range(case.validity_days + 1)
                counts = range(case.validity_days * 24 // case.interval_hours + 1)
                latest = max((d for d in days if simulate(
                    replace(case, first_attempt=d)).passed), default=None)
                most = max((n for n in counts if simulate(
                    replace(case, failures=n)).passed), default=None)
                self.assertEqual(limits.latest_start_day, latest)
                self.assertEqual(limits.max_failures, most)
                result = simulate(case)
                self.assertEqual(result.success_hour <= case.success_deadline, result.passed)
                self.assertEqual(result.deployed_hour <= case.deployment_deadline, result.passed)
                # This grid needs at most 8 full days after the first try.
                shortest = next(d for d in range(1, 25) if simulate(
                    replace(case, validity_days=d)).passed)
                self.assertEqual(limits.min_validity_days, shortest)
                self.assertEqual(case.validity_days >= shortest, simulate(case).passed)
                if case.failures:
                    intervals = range(1, case.validity_days * 24 + 1)
                    longest = max((h for h in intervals if simulate(
                        replace(case, interval_hours=h)).passed), default=None)
                    self.assertEqual(limits.max_interval_hours, longest)
                else:
                    self.assertIsNone(limits.max_interval_hours)

    def test_expired_is_not_the_same_as_short_of_target(self):
        self.assertEqual(simulate(BASE).late_hours, 24)
        self.assertEqual(plan(BASE).shortfall_hours, 72)
        self.assertIsNone(plan(BASE).max_deployment_hours)

    def test_deployment_can_be_too_long_before_expiry(self):
        case = replace(BASE, failures=0, deployment_hours=49)
        self.assertEqual(case.success_deadline, 59 * 24 + 23)
        self.assertEqual(case.deployment_deadline, 62 * 24)
        self.assertEqual(simulate(case).late_hours, 0)
        self.assertEqual(plan(case).shortfall_hours, 1)
        self.assertEqual(plan(case).max_deployment_hours, 48)

    def test_immediate_deployment_is_feasible_at_the_limit(self):
        limits = plan(replace(BASE, failures=2))
        self.assertEqual(limits.max_deployment_hours, 0)
        self.assertEqual(limits.shortfall_hours, 0)

    def test_zero_threshold_requires_one_hour_even_at_expiry(self):
        limits = plan(Scenario(1, 0, 0, 1, 24, 0))
        self.assertEqual(limits.max_deployment_hours, 23)
        self.assertEqual(limits.shortfall_hours, 1)

    def test_deployment_limit_holds_for_non_daily_intervals(self):
        # A success at the cutoff works, but one more hour breaks the threshold.
        for days, threshold, delay in product((1, 2, 64), (0, 1, 24, 48, 49), (0, 1, 7, 24)):
            probe = Scenario(days, 0, 0, 1, delay, threshold)
            hour = probe.success_deadline
            with self.subTest(probe=probe):
                if hour >= 0:
                    self.assertTrue(simulate(replace(probe, failures=hour)).passed)
                self.assertFalse(simulate(replace(probe, failures=max(0, hour + 1))).passed)
        for day, failures, interval, threshold in product(
                (0, 1, "two_thirds"), (0, 1, 3), (1, 7, 24), (0, 1, 12, 48)):
            case = Scenario(3, day, failures, interval, 13, threshold)
            with self.subTest(case=case):
                limits = plan(case)
                longest = max((h for h in range(73)
                               if simulate(replace(case, deployment_hours=h)).passed),
                              default=None)
                self.assertEqual(limits.max_deployment_hours, longest)
                expected = max(0, case.required_hours - simulate(case).margin_hours)
                self.assertEqual(limits.shortfall_hours, expected)
