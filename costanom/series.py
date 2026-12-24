"""Load a daily cost file and shape it into one series per service."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable, Sequence

REQUIRED_COLUMNS = ("date", "service", "amount")


class SeriesError(ValueError):
    """Raised when the cost file cannot be read as a daily series."""


@dataclass(frozen=True)
class Record:
    """One day of spend for one service."""

    day: date
    service: str
    amount: float


@dataclass(frozen=True)
class Series:
    """A service's spend on every day of the reporting grid.

    Days the service did not report are kept as zero with the date listed in
    ``missing_days``, so a service that stops reporting is visible instead of
    silently shortening the series.
    """

    service: str
    days: tuple[date, ...]
    amounts: tuple[float, ...]
    missing_days: tuple[date, ...]

    def __len__(self) -> int:
        return len(self.days)

    def value_on(self, day: date) -> float | None:
        try:
            return self.amounts[self.days.index(day)]
        except ValueError:
            return None

    @property
    def total(self) -> float:
        return round(sum(self.amounts), 6)


def _parse_day(raw: str, row: int) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise SeriesError(f"row {row}: date {raw!r} is not YYYY-MM-DD") from exc


def load_csv(path: str | Path) -> list[Record]:
    """Read ``date,service,amount`` rows, rejecting anything ambiguous."""

    rows: list[Record] = []
    seen: set[tuple[date, str]] = set()
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise SeriesError("the cost file is empty") from exc
        columns = [cell.strip().lower() for cell in header]
        missing = [name for name in REQUIRED_COLUMNS if name not in columns]
        if missing:
            raise SeriesError("missing column(s): " + ", ".join(missing))
        index = {name: columns.index(name) for name in REQUIRED_COLUMNS}
        for row_number, row in enumerate(reader, start=2):
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) < len(columns):
                raise SeriesError(
                    f"row {row_number}: expected {len(columns)} values, found {len(row)}"
                )
            day = _parse_day(row[index["date"]], row_number)
            service = row[index["service"]].strip()
            if not service:
                raise SeriesError(f"row {row_number}: service is empty")
            raw_amount = row[index["amount"]].strip()
            try:
                amount = float(raw_amount)
            except ValueError as exc:
                raise SeriesError(
                    f"row {row_number}: amount {raw_amount!r} is not a number"
                ) from exc
            if amount < 0:
                raise SeriesError(f"row {row_number}: amount {amount} is negative")
            key = (day, service)
            if key in seen:
                raise SeriesError(f"row {row_number}: {service} already has a row for {day}")
            seen.add(key)
            rows.append(Record(day=day, service=service, amount=amount))
    if not rows:
        raise SeriesError("the cost file has no cost rows")
    return sorted(rows, key=lambda record: (record.service, record.day))


def date_grid(records: Iterable[Record]) -> tuple[date, ...]:
    """Every day between the first and last day in the file."""

    days = [record.day for record in records]
    if not days:
        raise SeriesError("cannot build a date grid without records")
    first, last = min(days), max(days)
    span = (last - first).days
    return tuple(first + timedelta(days=offset) for offset in range(span + 1))


def build_series(records: Sequence[Record]) -> list[Series]:
    """One :class:`Series` per service, all on the same date grid."""

    if not records:
        raise SeriesError("cannot build series without records")
    grid = date_grid(records)
    by_service: dict[str, dict[date, float]] = {}
    for record in records:
        by_service.setdefault(record.service, {})[record.day] = record.amount
    series: list[Series] = []
    for service in sorted(by_service):
        points = by_service[service]
        amounts = tuple(points.get(day, 0.0) for day in grid)
        missing = tuple(day for day in grid if day not in points)
        series.append(
            Series(service=service, days=grid, amounts=amounts, missing_days=missing)
        )
    return series


def daily_total(series: Sequence[Series]) -> Series:
    """Sum every service into one portfolio-wide series."""

    if not series:
        raise SeriesError("cannot total an empty series list")
    grid = series[0].days
    totals = []
    for position in range(len(grid)):
        totals.append(round(sum(item.amounts[position] for item in series), 6))
    return Series(service="all services", days=grid, amounts=tuple(totals), missing_days=())
