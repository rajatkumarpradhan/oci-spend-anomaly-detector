"""Command line entry point: read a cost file, print the anomalies."""

from __future__ import annotations

import argparse
import json
import sys

from .detect import SEVERITIES, analyse
from .series import SeriesError, load_csv

EXIT_CLEAN = 0
EXIT_INPUT_ERROR = 1
EXIT_FINDINGS = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="costanom",
        description="Report daily OCI cost anomalies from an exported cost file.",
    )
    parser.add_argument("cost_file", help="CSV with date,service,amount columns")
    parser.add_argument(
        "--window",
        type=int,
        default=21,
        help="days of history behind each baseline (default 21)",
    )
    parser.add_argument(
        "--z",
        type=float,
        default=3.5,
        help="scaled-deviation threshold for a single day (default 3.5)",
    )
    parser.add_argument(
        "--min-delta",
        type=float,
        default=1.0,
        help="smallest absolute jump worth reporting, in currency (default 1.0)",
    )
    parser.add_argument(
        "--min-pct",
        type=float,
        default=0.20,
        help="smallest relative jump worth reporting (default 0.20)",
    )
    parser.add_argument(
        "--fail-on",
        choices=SEVERITIES,
        help="exit 2 when a finding at or above this severity exists",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the report as JSON instead of a table",
    )
    return parser


def render(report) -> str:
    lines = [
        f"days {report.days}  services {report.services}  rows {report.rows}  "
        f"total {report.total:.2f}",
        f"baseline window {report.window} days, single-day threshold z >= {report.z_threshold}",
        "",
    ]
    if not report.findings:
        lines.append("no anomalies: every service stayed inside its baseline")
        return "\n".join(lines)
    header = f"{'SEVERITY':8} {'CODE':8} {'SERVICE':15} {'WINDOW':24} {'DAYS':>4} {'ACTUAL':>9} {'EXPECTED':>9} {'DELTA':>9} {'DELTA%':>7} {'Z':>7}"
    lines.append(header)
    lines.append("-" * len(header))
    for finding in report.findings:
        window = f"{finding.start.isoformat()}..{finding.end.isoformat()}"
        lines.append(
            f"{finding.severity:8} {finding.code:8} {finding.service:15} {window:24} "
            f"{finding.days:4d} {finding.actual:9.2f} {finding.expected:9.2f} "
            f"{finding.delta:9.2f} {finding.delta_pct:6.1f}% {finding.z:7.2f}"
        )
    counts = report.counts
    lines.append("")
    lines.append(
        f"{len(report.findings)} finding(s): "
        f"{counts['high']} high, {counts['medium']} medium, {counts['low']} low"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        records = load_csv(args.cost_file)
        report = analyse(
            records,
            window=args.window,
            z_threshold=args.z,
            min_delta=args.min_delta,
            min_pct=args.min_pct,
        )
    except (SeriesError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(render(report))

    if args.fail_on and report.at_or_above(args.fail_on):
        return EXIT_FINDINGS
    return EXIT_CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
