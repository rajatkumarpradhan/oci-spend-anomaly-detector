import unittest
from datetime import date, timedelta

from costanom.detect import (
    Baseline,
    analyse,
    baseline_for,
    robust_z,
)
from costanom.series import Record

START = date(2026, 11, 1)


def series_of(values, service="compute"):
    return [
        Record(START + timedelta(days=offset), service, float(value))
        for offset, value in enumerate(values)
    ]


def flat(days, value=10.0):
    return [value for _ in range(days)]


class BaselineTests(unittest.TestCase):
    def test_median_and_scaled_mad(self):
        baseline = baseline_for([8.0, 9.0, 10.0, 11.0, 12.0])
        self.assertEqual(baseline.median, 10.0)
        self.assertEqual(baseline.spread, 1.4826)
        self.assertEqual(baseline.sample_size, 5)
        self.assertFalse(baseline.usable)

    def test_a_window_keeps_only_the_days_it_is_given(self):
        values = flat(30, 100.0) + [1.0, 1.0, 1.0]
        baseline = baseline_for(values, window=3)
        self.assertEqual(baseline.median, 1.0)
        self.assertEqual(baseline.sample_size, 3)

    def test_a_flat_series_still_has_a_scale(self):
        baseline = baseline_for(flat(21, 50.0))
        self.assertEqual(baseline.spread, 0.0)
        self.assertAlmostEqual(baseline.floor, 1.0)
        self.assertGreater(robust_z(55.0, baseline), 4.0)

    def test_a_window_shorter_than_three_days_is_refused(self):
        with self.assertRaises(ValueError):
            baseline_for(flat(10), window=2)

    def test_an_empty_sample_is_not_usable(self):
        baseline = baseline_for([])
        self.assertEqual(baseline.sample_size, 0)
        self.assertFalse(baseline.usable)

    def test_a_zero_baseline_is_not_usable(self):
        self.assertFalse(baseline_for(flat(21, 0.0)).usable)


class RobustZTests(unittest.TestCase):
    def test_a_point_on_the_median_scores_zero(self):
        self.assertEqual(robust_z(10.0, Baseline(10.0, 2.0, 21)), 0.0)

    def test_a_point_below_the_median_scores_negative(self):
        self.assertLess(robust_z(6.0, Baseline(10.0, 2.0, 21)), 0.0)

    def test_the_score_uses_the_floor_when_the_spread_is_tiny(self):
        baseline = Baseline(median=10.0, spread=0.0, sample_size=21)
        # A 2% floor on the centre keeps a flat series from scoring infinity.
        self.assertAlmostEqual(robust_z(12.0, baseline), 10.0)


class AnalyseTests(unittest.TestCase):
    def test_a_quiet_series_has_no_findings(self):
        report = analyse(series_of(flat(40, 10.0)))
        self.assertEqual(report.findings, ())
        self.assertEqual(report.services, 1)
        self.assertEqual(report.days, 40)

    def test_one_loud_day_is_a_single_day_finding(self):
        values = flat(30, 10.0)
        values[25] = 90.0
        report = analyse(series_of(values))
        self.assertEqual(len(report.findings), 1)
        finding = report.findings[0]
        self.assertEqual(finding.code, "COST001")
        self.assertEqual(finding.days, 1)
        self.assertEqual(finding.start, finding.end)
        self.assertEqual(finding.severity, "high")
        self.assertGreater(finding.z, 20)
        self.assertIn("compute", finding.message)

    def test_consecutive_loud_days_merge_into_one_shift(self):
        values = flat(30, 10.0)
        values[25] = 40.0
        values[26] = 44.0
        values[27] = 46.0
        report = analyse(series_of(values))
        self.assertEqual(len(report.findings), 1)
        finding = report.findings[0]
        self.assertEqual(finding.code, "COST002")
        self.assertEqual(finding.days, 3)
        self.assertEqual(finding.start, START + timedelta(days=25))
        self.assertEqual(finding.end, START + timedelta(days=27))
        self.assertAlmostEqual(finding.actual, 130.0)
        self.assertAlmostEqual(finding.expected, 30.0)

    def test_a_small_jump_under_the_absolute_floor_is_ignored(self):
        values = flat(30, 0.2)
        values[25] = 0.6
        report = analyse(series_of(values), min_delta=5.0)
        self.assertEqual(report.findings, ())

    def test_a_small_relative_jump_is_ignored(self):
        values = flat(30, 100.0)
        values[25] = 110.0
        report = analyse(series_of(values), min_pct=0.5)
        self.assertEqual(report.findings, ())

    def test_a_service_that_goes_quiet_is_reported(self):
        values = flat(30, 8.0)
        for offset in (24, 25, 26):
            values[offset] = 0.0
        report = analyse(series_of(values))
        codes = [finding.code for finding in report.findings]
        self.assertIn("COST004", codes)
        silent = [item for item in report.findings if item.code == "COST004"][0]
        self.assertEqual(silent.days, 3)
        self.assertEqual(silent.actual, 0.0)

    def test_a_service_that_starts_mid_window_is_reported(self):
        records = series_of(flat(20, 10.0))
        records += series_of([0.0] * 12 + [14.0] * 8, "storage")
        report = analyse(records)
        codes = [item.code for item in report.findings]
        self.assertIn("COST003", codes)
        new = [item for item in report.findings if item.code == "COST003"][0]
        self.assertEqual(new.service, "storage")
        self.assertEqual(new.start, START + timedelta(days=12))
        self.assertEqual(new.severity, "low")

    def test_a_service_present_from_the_first_day_is_not_new(self):
        report = analyse(series_of(flat(30, 10.0)) + series_of(flat(30, 4.0), "storage"))
        self.assertNotIn("COST003", [item.code for item in report.findings])

    def test_a_short_history_cannot_produce_a_finding(self):
        values = flat(5, 10.0)
        values[4] = 500.0
        report = analyse(series_of(values))
        self.assertEqual(report.findings, ())

    def test_severity_follows_the_size_of_the_jump(self):
        small = flat(30, 10.0)
        small[25] = 12.2
        self.assertEqual(analyse(series_of(small)).findings[0].severity, "low")

        medium = flat(30, 100.0)
        medium[25] = 130.0
        self.assertEqual(analyse(series_of(medium)).findings[0].severity, "medium")

        large = flat(30, 100.0)
        large[25] = 180.0
        self.assertEqual(analyse(series_of(large)).findings[0].severity, "high")

    def test_findings_are_sorted_by_severity_then_size(self):
        quiet = flat(30, 100.0)
        quiet[25] = 130.0
        loud = flat(30, 100.0)
        loud[25] = 400.0
        report = analyse(series_of(loud, "storage") + series_of(quiet, "compute"))
        self.assertEqual([item.service for item in report.findings], ["storage", "compute"])

    def test_counts_and_threshold_filtering(self):
        values = flat(30, 100.0)
        values[25] = 130.0
        report = analyse(series_of(values))
        self.assertEqual(report.counts["medium"], 1)
        self.assertEqual(report.counts["high"], 0)
        self.assertEqual(len(report.at_or_above("low")), 1)
        self.assertEqual(report.at_or_above("high"), [])

    def test_report_serialises_to_plain_types(self):
        values = flat(30, 100.0)
        values[25] = 400.0
        payload = analyse(series_of(values)).as_dict()
        self.assertEqual(payload["findings"][0]["start"], (START + timedelta(days=25)).isoformat())
        self.assertIsInstance(payload["findings"][0]["delta"], float)
        self.assertEqual(payload["counts"]["high"], 1)

    def test_a_negative_threshold_is_refused(self):
        with self.assertRaises(ValueError):
            analyse(series_of(flat(10)), z_threshold=0)

    def test_no_records_is_refused(self):
        with self.assertRaises(ValueError):
            analyse([])

    def test_two_services_are_scored_independently(self):
        one = flat(30, 10.0)
        one[25] = 90.0
        two = flat(30, 500.0)
        report = analyse(series_of(one, "compute") + series_of(two, "storage"))
        self.assertEqual([item.service for item in report.findings], ["compute"])
        self.assertEqual(report.services, 2)


if __name__ == "__main__":
    unittest.main()
