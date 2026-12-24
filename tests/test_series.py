import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from costanom.cli import EXIT_CLEAN, EXIT_FINDINGS, EXIT_INPUT_ERROR, main
from costanom.series import (
    Record,
    SeriesError,
    build_series,
    daily_total,
    date_grid,
    load_csv,
)

HERE = Path(__file__).resolve().parent.parent


def write(text: str) -> str:
    handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
    handle.write(text)
    handle.close()
    return handle.name


class LoadCsvTests(unittest.TestCase):
    def test_reads_rows_and_sorts_by_service_then_day(self):
        path = write(
            "date,service,amount\n"
            "2026-12-02,compute,4.5\n"
            "2026-12-01,compute,3.0\n"
            "2026-12-01,objectstorage,1.25\n"
        )
        records = load_csv(path)
        self.assertEqual(
            [(r.day, r.service, r.amount) for r in records],
            [
                (date(2026, 12, 1), "compute", 3.0),
                (date(2026, 12, 2), "compute", 4.5),
                (date(2026, 12, 1), "objectstorage", 1.25),
            ],
        )

    def test_header_may_be_any_case_and_extra_columns_are_ignored(self):
        path = write("Date, Service , Amount ,note\n2026-12-01,compute,2,x\n")
        self.assertEqual(len(load_csv(path)), 1)

    def test_rejects_a_missing_column(self):
        path = write("date,amount\n2026-12-01,2\n")
        with self.assertRaisesRegex(SeriesError, "missing column"):
            load_csv(path)

    def test_rejects_a_bad_date(self):
        path = write("date,service,amount\n2026-13-01,compute,2\n")
        with self.assertRaisesRegex(SeriesError, "row 2"):
            load_csv(path)

    def test_rejects_a_non_numeric_amount(self):
        path = write("date,service,amount\n2026-12-01,compute,two\n")
        with self.assertRaisesRegex(SeriesError, "not a number"):
            load_csv(path)

    def test_rejects_a_negative_amount(self):
        path = write("date,service,amount\n2026-12-01,compute,-2\n")
        with self.assertRaisesRegex(SeriesError, "negative"):
            load_csv(path)

    def test_rejects_a_duplicate_day_for_one_service(self):
        path = write(
            "date,service,amount\n2026-12-01,compute,2\n2026-12-01,compute,3\n"
        )
        with self.assertRaisesRegex(SeriesError, "already has a row"):
            load_csv(path)

    def test_rejects_an_empty_file(self):
        with self.assertRaisesRegex(SeriesError, "empty"):
            load_csv(write(""))

    def test_skips_blank_lines(self):
        path = write("date,service,amount\n2026-12-01,compute,2\n\n")
        self.assertEqual(len(load_csv(path)), 1)


class SeriesTests(unittest.TestCase):
    def test_grid_spans_every_day_between_first_and_last(self):
        grid = date_grid(
            [
                Record(date(2026, 12, 1), "compute", 1.0),
                Record(date(2026, 12, 4), "compute", 1.0),
            ]
        )
        self.assertEqual(len(grid), 4)
        self.assertEqual(grid[0], date(2026, 12, 1))
        self.assertEqual(grid[-1], date(2026, 12, 4))

    def test_a_day_with_no_row_becomes_zero_and_is_listed_as_missing(self):
        records = [
            Record(date(2026, 12, 1), "compute", 2.0),
            Record(date(2026, 12, 3), "compute", 4.0),
        ]
        series = build_series(records)[0]
        self.assertEqual(series.amounts, (2.0, 0.0, 4.0))
        self.assertEqual(series.missing_days, (date(2026, 12, 2),))
        self.assertEqual(series.value_on(date(2026, 12, 2)), 0.0)
        self.assertIsNone(series.value_on(date(2026, 12, 9)))

    def test_every_service_shares_one_grid(self):
        records = [
            Record(date(2026, 12, 1), "compute", 2.0),
            Record(date(2026, 12, 2), "compute", 2.0),
            Record(date(2026, 12, 2), "storage", 1.0),
        ]
        series = build_series(records)
        self.assertEqual([item.service for item in series], ["compute", "storage"])
        self.assertEqual(series[1].amounts, (0.0, 1.0))
        self.assertEqual(series[1].missing_days, (date(2026, 12, 1),))

    def test_daily_total_adds_every_service(self):
        records = [
            Record(date(2026, 12, 1), "compute", 2.0),
            Record(date(2026, 12, 1), "storage", 1.5),
            Record(date(2026, 12, 2), "compute", 2.5),
            Record(date(2026, 12, 2), "storage", 0.5),
        ]
        total = daily_total(build_series(records))
        self.assertEqual(total.amounts, (3.5, 3.0))
        self.assertEqual(total.service, "all services")

    def test_series_total_is_rounded(self):
        series = build_series([Record(date(2026, 12, 1), "compute", 0.1 + 0.2)])
        self.assertEqual(series[0].total, 0.3)


class CliTests(unittest.TestCase):
    def test_clean_sample_exits_zero(self):
        code = main([str(HERE / "samples" / "daily_cost_clean.csv"), "--json"])
        self.assertEqual(code, EXIT_CLEAN)

    def test_anomalous_sample_exits_two_with_fail_on(self):
        code = main([str(HERE / "samples" / "daily_cost.csv"), "--fail-on", "high"])
        self.assertEqual(code, EXIT_FINDINGS)

    def test_fail_on_low_reports_on_the_same_file(self):
        code = main([str(HERE / "samples" / "daily_cost.csv"), "--fail-on", "low"])
        self.assertEqual(code, EXIT_FINDINGS)

    def test_a_missing_file_is_an_input_error(self):
        code = main([str(HERE / "samples" / "nope.csv")])
        self.assertEqual(code, EXIT_INPUT_ERROR)

    def test_module_entry_point_prints_json(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "costanom.cli",
                str(HERE / "samples" / "daily_cost.csv"),
                "--json",
            ],
            capture_output=True,
            text=True,
            cwd=str(HERE),
            check=False,
        )
        self.assertEqual(result.returncode, EXIT_CLEAN)
        payload = json.loads(result.stdout)
        self.assertGreaterEqual(payload["days"], 30)
        self.assertIn("findings", payload)


if __name__ == "__main__":
    unittest.main()
