"""Cross-check each hypothetical success against the full deployment model."""

from dataclasses import replace
import unittest

from renewmargin.model import Scenario, attempts, simulate


LATE = Scenario(64, 60, 5, 24, 0, 48)


class AttemptTests(unittest.TestCase):
    def test_six_daily_attempts_cross_threshold_then_expiry(self):
        rows = attempts(LATE)
        self.assertEqual([r.number for r in rows], [1, 2, 3, 4, 5, 6])
        self.assertEqual([r.hour for r in rows], [day * 24 for day in range(60, 66)])
        self.assertEqual([r.succeeded for r in rows], [False] * 5 + [True])
        self.assertEqual([r.margin_if_success_hours for r in rows], [96, 72, 48, 24, 0, -24])
        self.assertEqual([r.would_pass for r in rows], [True] * 3 + [False] * 3)

    def test_immediate_success_includes_deployment_delay(self):
        row, = attempts(replace(LATE, failures=0, deployment_hours=49))
        self.assertTrue(row.succeeded)
        self.assertEqual(row.margin_if_success_hours, 47)
        self.assertFalse(row.would_pass)

    def test_zero_margin_is_too_late_even_with_zero_threshold(self):
        rows = attempts(replace(LATE, minimum_hours=0, failures=4))
        self.assertTrue(rows[-2].would_pass)
        self.assertFalse(rows[-1].would_pass)

    def test_long_series_keeps_both_sides_of_last_feasible_success(self):
        case = Scenario(100, 0, 10**18 - 1, 1, 5, 48)
        rows = attempts(case)
        self.assertEqual([r.number for r in rows],
                         [1, 2, 3, 2348, 2349, 10**18 - 2, 10**18 - 1, 10**18])
        self.assertEqual([r.would_pass for r in rows[3:5]], [True, False])
        self.assertEqual(rows[-1].hour, simulate(case).success_hour)

    def test_every_visible_row_matches_an_independent_simulation(self):
        for start in (0, "two_thirds", 64, 100):
            for failures in range(31):
                case = Scenario(64, start, failures, 7, 11, 48)
                with self.subTest(case=case):
                    rows = attempts(case)
                    numbers = [r.number for r in rows]
                    self.assertEqual(numbers, sorted(set(numbers)))
                    self.assertLessEqual(len(rows), 8)
                    self.assertEqual(numbers[0], 1)
                    self.assertEqual(numbers[-1], failures + 1)
                    # Check even the omitted attempts to find the actual transition.
                    passing = [n for n in range(failures + 1)
                               if simulate(replace(case, failures=n)).passed]
                    if passing and passing[-1] < failures:
                        self.assertIn(passing[-1] + 1, numbers)
                        self.assertIn(passing[-1] + 2, numbers)
                    for row in rows:
                        result = simulate(replace(case, failures=row.number - 1))
                        self.assertEqual(row.succeeded, row.number == failures + 1)
                        self.assertEqual(row.hour, result.success_hour)
                        self.assertEqual(row.margin_if_success_hours, result.margin_hours)
                        self.assertEqual(row.would_pass, result.passed)
