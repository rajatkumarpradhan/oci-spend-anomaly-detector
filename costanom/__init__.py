"""Detect cost anomalies in a daily OCI spend series.

The package reads a daily cost file, builds a robust baseline for every
service, and reports the days that break away from it. Nothing here talks to
the OCI APIs: the input is a file the reader exports from Cost Analysis.
"""

from .series import Record, Series, SeriesError, build_series, daily_total, load_csv
from .detect import Baseline, Finding, Report, analyse, baseline_for, robust_z

__all__ = [
    "Baseline",
    "Finding",
    "Record",
    "Report",
    "Series",
    "SeriesError",
    "analyse",
    "baseline_for",
    "build_series",
    "daily_total",
    "load_csv",
    "robust_z",
]
