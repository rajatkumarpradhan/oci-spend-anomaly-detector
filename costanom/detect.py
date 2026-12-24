"""Score each day against a robust baseline and group the breaks into findings."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from statistics import median
from typing import Sequence

from .series import Record, Series, build_series, daily_total

# Scales a median absolute deviation to a standard deviation for normal data.
MAD_SCALE = 1.4826

SEVERITIES = ("low", "medium", "high")
_RANK = {name: position for position, name in enumerate(SEVERITIES)}


@dataclass(frozen=True)
class Baseline:
    """Where a series sat before the day being scored."""

    median: float
    spread: float
    sample_size: int

    @property
    def usable(self) -> bool:
        """A baseline needs enough days and a non-zero centre to mean anything."""

        return self.sample_size >= 7 and self.median > 0

    @property
    def floor(self) -> float:
        """Smallest spread used for scoring, so a flat series still has a scale."""

        return max(self.spread, self.median * 0.02, 0.01)


def baseline_for(values: Sequence[float], window: int = 21) -> Baseline:
    """Baseline over the ``window`` days before the day being scored."""

    if window < 3:
        raise ValueError("the baseline window needs at least three days")
    sample = list(values[-window:])
    if not sample:
        return Baseline(median=0.0, spread=0.0, sample_size=0)
    centre = median(sample)
    deviations = [abs(value - centre) for value in sample]
    return Baseline(
        median=round(centre, 6),
        spread=round(median(deviations) * MAD_SCALE, 6),
        sample_size=len(sample),
    )


def robust_z(value: float, baseline: Baseline) -> float:
    """How many scaled deviations ``value`` sits from the baseline centre."""

    return round((value - baseline.median) / baseline.floor, 4)


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    service: str
    start: date
    end: date
    days: int
    actual: float
    expected: float
    z: float
    message: str

    @property
    def delta(self) -> float:
        return round(self.actual - self.expected, 4)

    @property
    def delta_pct(self) -> float:
        if self.expected <= 0:
            return 0.0
        return round(100.0 * self.delta / self.expected, 2)

    def as_row(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "service": self.service,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "days": self.days,
            "actual": round(self.actual, 2),
            "expected": round(self.expected, 2),
            "delta": round(self.delta, 2),
            "delta_pct": self.delta_pct,
            "z": self.z,
            "message": self.message,
        }


@dataclass(frozen=True)
class Report:
    days: int
    services: int
    rows: int
    total: float
    findings: tuple[Finding, ...]
    window: int
    z_threshold: float

    @property
    def counts(self) -> dict[str, int]:
        counts = {name: 0 for name in SEVERITIES}
        for finding in self.findings:
            counts[finding.severity] += 1
        return counts

    def at_or_above(self, severity: str) -> list[Finding]:
        floor = _RANK[severity]
        return [item for item in self.findings if _RANK[item.severity] >= floor]

    def as_dict(self) -> dict:
        return {
            "days": self.days,
            "services": self.services,
            "rows": self.rows,
            "total": round(self.total, 2),
            "window": self.window,
            "z_threshold": self.z_threshold,
            "counts": self.counts,
            "findings": [finding.as_row() for finding in self.findings],
        }


def _severity_for(delta: float, expected: float) -> str:
    """Severity follows how much money moved, not the score alone.

    A flat series gives every jump a huge score, so a 45% rise on a steady
    service would otherwise read as urgent. The relative jump is the honest
    measure of how far the day broke from habit.
    """

    relative = (delta / expected) if expected > 0 else 0.0
    if delta >= 50.0 or relative >= 0.5:
        return "high"
    if delta >= 15.0 or relative >= 0.25:
        return "medium"
    return "low"


def _scan_series(
    series: Series,
    window: int,
    z_threshold: float,
    min_delta: float,
    min_pct: float,
) -> list[Finding]:
    """Score every day, then merge runs of breaks into one finding per run."""

    findings: list[Finding] = []
    run: list[tuple[date, float, float, float]] = []

    def flush() -> None:
        if not run:
            return
        start, end = run[0][0], run[-1][0]
        actual = sum(item[1] for item in run)
        expected = sum(item[2] for item in run)
        peak_z = max(item[3] for item in run)
        days = len(run)
        if days == 1:
            code = "COST001"
            message = (
                f"{series.service} spent {actual:.2f} on {start.isoformat()}, "
                f"{peak_z:.1f} scaled deviations above a {expected:.2f} baseline"
            )
        else:
            code = "COST002"
            message = (
                f"{series.service} ran {days} days above baseline, "
                f"{start.isoformat()} to {end.isoformat()}: {actual:.2f} against "
                f"{expected:.2f} expected"
            )
        findings.append(
            Finding(
                code=code,
                severity=_severity_for(actual - expected, expected),
                service=series.service,
                start=start,
                end=end,
                days=days,
                actual=round(actual, 6),
                expected=round(expected, 6),
                z=round(peak_z, 2),
                message=message,
            )
        )
        run.clear()

    for position, day in enumerate(series.days):
        history = series.amounts[:position]
        value = series.amounts[position]
        if len(history) < 7:
            flush()
            continue
        baseline = baseline_for(history, window=window)
        if not baseline.usable:
            flush()
            continue
        z = robust_z(value, baseline)
        delta = value - baseline.median
        big_enough = delta >= min_delta and delta >= min_pct * baseline.median
        if z >= z_threshold and big_enough:
            run.append((day, value, baseline.median, z))
            continue
        flush()
    flush()
    return findings


def _silent_runs(series: Series, window: int, min_days: int = 3) -> list[Finding]:
    """A service that reported spend and then went to zero for several days."""

    findings: list[Finding] = []
    position = 0
    days = series.days
    amounts = series.amounts
    while position < len(days):
        if amounts[position] != 0.0:
            position += 1
            continue
        start = position
        while position < len(days) and amounts[position] == 0.0:
            position += 1
        length = position - start
        if length < min_days or start < 7:
            continue
        baseline = baseline_for(amounts[:start], window=window)
        if not baseline.usable:
            continue
        findings.append(
            Finding(
                code="COST004",
                severity="medium" if baseline.median >= 5.0 else "low",
                service=series.service,
                start=days[start],
                end=days[position - 1],
                days=length,
                actual=0.0,
                expected=round(baseline.median * length, 6),
                z=round(-baseline.median / baseline.floor, 2),
                message=(
                    f"{series.service} reported zero for {length} days from "
                    f"{days[start].isoformat()} after a {baseline.median:.2f} daily baseline"
                ),
            )
        )
    return findings


def _new_service(series: Series, min_delta: float, min_offset: int = 7) -> list[Finding]:
    """A service that only starts reporting spend part way through the window."""

    for position, amount in enumerate(series.amounts):
        if amount <= 0:
            continue
        if position < min_offset or amount < min_delta:
            return []
        return [
            Finding(
                code="COST003",
                severity="low",
                service=series.service,
                start=series.days[position],
                end=series.days[position],
                days=1,
                actual=round(amount, 6),
                expected=0.0,
                z=0.0,
                message=(
                    f"{series.service} started reporting spend on "
                    f"{series.days[position].isoformat()} after {position} days of nothing: "
                    f"{amount:.2f}"
                ),
            )
        ]
    return []


def analyse(
    records: Sequence[Record],
    window: int = 21,
    z_threshold: float = 3.5,
    min_delta: float = 1.0,
    min_pct: float = 0.20,
) -> Report:
    """Run every rule over every service and return one sorted report."""

    if not records:
        raise ValueError("no cost records to analyse")
    if z_threshold <= 0:
        raise ValueError("the z threshold must be positive")
    series = build_series(records)
    findings: list[Finding] = []
    for item in series:
        findings.extend(
            _scan_series(
                item,
                window=window,
                z_threshold=z_threshold,
                min_delta=min_delta,
                min_pct=min_pct,
            )
        )
        findings.extend(_silent_runs(item, window=window))
        findings.extend(_new_service(item, min_delta=min_delta))
    findings.sort(key=lambda finding: (-_RANK[finding.severity], -abs(finding.delta), finding.service))
    portfolio = daily_total(series)
    return Report(
        days=len(series[0].days),
        services=len(series),
        rows=len(records),
        total=portfolio.total,
        findings=tuple(findings),
        window=window,
        z_threshold=z_threshold,
    )
