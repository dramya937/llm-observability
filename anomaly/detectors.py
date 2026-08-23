"""
anomaly/detectors.py
-----------------------
Threshold + relative-change anomaly detection over the daily_metrics()
output from storage.sqlite_store. Same design pattern as the alerting
module in the fraud-monitoring project: pure functions, no I/O, baseline
established from the earliest data rather than hardcoded, so this is
fully unit-testable with synthetic metric series.
"""

from dataclasses import dataclass, asdict
from typing import Optional


@dataclass
class Alert:
    severity: str       # "critical" | "warning"
    metric: str          # "p95_latency_ms" | "error_rate" | "total_cost_usd"
    day: str
    message: str


DEFAULT_THRESHOLDS = {
    "p95_latency_relative_increase_warning": 0.50,   # +50% vs baseline -> warning
    "p95_latency_relative_increase_critical": 1.50,   # +150% vs baseline -> critical
    "error_rate_absolute_warning": 0.02,               # 2% error rate -> warning
    "error_rate_absolute_critical": 0.08,               # 8% error rate -> critical
    "cost_relative_increase_warning": 0.40,             # +40% daily cost vs baseline -> warning
    "cost_relative_increase_critical": 1.00,             # +100% -> critical
    "baseline_window_days": 3,                            # first N days establish the baseline
}


def _baseline(daily: list[dict], metric: str, window: int) -> float:
    """Average of `metric` over the first `window` days -- the
    'known-good' period every later day is compared against."""
    early = daily[:window]
    values = [d[metric] for d in early if d[metric] is not None]
    return sum(values) / len(values) if values else 0.0


def detect_latency_anomalies(daily: list[dict], thresholds: dict = None) -> list[Alert]:
    thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    if len(daily) <= thresholds["baseline_window_days"]:
        return []  # not enough history to establish a baseline yet

    baseline = _baseline(daily, "p95_latency_ms", thresholds["baseline_window_days"])
    alerts = []
    if baseline <= 0:
        return alerts

    for d in daily[thresholds["baseline_window_days"]:]:
        relative_increase = (d["p95_latency_ms"] - baseline) / baseline
        if relative_increase >= thresholds["p95_latency_relative_increase_critical"]:
            alerts.append(Alert(
                severity="critical", metric="p95_latency_ms", day=d["day"],
                message=f"{d['day']}: p95 latency {d['p95_latency_ms']:.0f}ms is "
                        f"{relative_increase:.0%} above the {baseline:.0f}ms baseline.",
            ))
        elif relative_increase >= thresholds["p95_latency_relative_increase_warning"]:
            alerts.append(Alert(
                severity="warning", metric="p95_latency_ms", day=d["day"],
                message=f"{d['day']}: p95 latency {d['p95_latency_ms']:.0f}ms is "
                        f"{relative_increase:.0%} above the {baseline:.0f}ms baseline.",
            ))
    return alerts


def detect_error_rate_anomalies(daily: list[dict], thresholds: dict = None) -> list[Alert]:
    thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    alerts = []
    for d in daily:
        if d["error_rate"] >= thresholds["error_rate_absolute_critical"]:
            alerts.append(Alert(
                severity="critical", metric="error_rate", day=d["day"],
                message=f"{d['day']}: error rate {d['error_rate']:.1%} exceeds the "
                        f"{thresholds['error_rate_absolute_critical']:.0%} critical threshold.",
            ))
        elif d["error_rate"] >= thresholds["error_rate_absolute_warning"]:
            alerts.append(Alert(
                severity="warning", metric="error_rate", day=d["day"],
                message=f"{d['day']}: error rate {d['error_rate']:.1%} exceeds the "
                        f"{thresholds['error_rate_absolute_warning']:.0%} warning threshold.",
            ))
    return alerts


def detect_cost_anomalies(daily: list[dict], thresholds: dict = None) -> list[Alert]:
    thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    if len(daily) <= thresholds["baseline_window_days"]:
        return []

    baseline = _baseline(daily, "total_cost_usd", thresholds["baseline_window_days"])
    alerts = []
    if baseline <= 0:
        return alerts

    for d in daily[thresholds["baseline_window_days"]:]:
        relative_increase = (d["total_cost_usd"] - baseline) / baseline
        if relative_increase >= thresholds["cost_relative_increase_critical"]:
            alerts.append(Alert(
                severity="critical", metric="total_cost_usd", day=d["day"],
                message=f"{d['day']}: daily cost ${d['total_cost_usd']:.2f} is "
                        f"{relative_increase:.0%} above the ${baseline:.2f} baseline.",
            ))
        elif relative_increase >= thresholds["cost_relative_increase_warning"]:
            alerts.append(Alert(
                severity="warning", metric="total_cost_usd", day=d["day"],
                message=f"{d['day']}: daily cost ${d['total_cost_usd']:.2f} is "
                        f"{relative_increase:.0%} above the ${baseline:.2f} baseline.",
            ))
    return alerts


def run_all_detectors(daily: list[dict], thresholds: dict = None) -> list[dict]:
    alerts = (
        detect_latency_anomalies(daily, thresholds)
        + detect_error_rate_anomalies(daily, thresholds)
        + detect_cost_anomalies(daily, thresholds)
    )
    severity_order = {"critical": 0, "warning": 1}
    alerts.sort(key=lambda a: (a.day, severity_order.get(a.severity, 2)))
    return [asdict(a) for a in alerts]
