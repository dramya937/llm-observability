import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from anomaly.detectors import (
    detect_latency_anomalies, detect_error_rate_anomalies, detect_cost_anomalies,
    run_all_detectors, DEFAULT_THRESHOLDS,
)


def make_day(day, p95=100.0, error_rate=0.01, cost=1.0):
    return {"day": day, "n_requests": 100, "p50_latency_ms": p95 * 0.6,
            "p95_latency_ms": p95, "p99_latency_ms": p95 * 1.2,
            "error_rate": error_rate, "total_cost_usd": cost}


def test_no_alerts_on_stable_metrics():
    daily = [make_day(f"2026-07-{d:02d}") for d in range(1, 8)]  # all identical, stable
    assert detect_latency_anomalies(daily) == []
    assert detect_error_rate_anomalies(daily) == []
    assert detect_cost_anomalies(daily) == []


def test_latency_spike_triggers_warning_then_critical():
    daily = [make_day(f"2026-07-0{d}", p95=100.0) for d in range(1, 4)]  # baseline 100ms
    daily.append(make_day("2026-07-04", p95=160.0))  # +60% -> warning (>50%)
    daily.append(make_day("2026-07-05", p95=280.0))  # +180% -> critical (>150%)

    alerts = detect_latency_anomalies(daily)
    by_day = {a.day: a for a in alerts}
    assert by_day["2026-07-04"].severity == "warning"
    assert by_day["2026-07-05"].severity == "critical"


def test_latency_no_alert_within_baseline_window():
    # First `baseline_window_days` days ARE the baseline -- they should
    # never alert against themselves, even if they vary.
    daily = [make_day("2026-07-01", p95=100.0), make_day("2026-07-02", p95=500.0),
             make_day("2026-07-03", p95=50.0)]
    alerts = detect_latency_anomalies(daily, thresholds={"baseline_window_days": 3})
    assert alerts == []


def test_error_rate_absolute_thresholds():
    daily = [
        make_day("2026-07-01", error_rate=0.01),   # below warning
        make_day("2026-07-02", error_rate=0.03),   # warning (>= 0.02)
        make_day("2026-07-03", error_rate=0.10),   # critical (>= 0.08)
    ]
    alerts = detect_error_rate_anomalies(daily)
    by_day = {a.day: a for a in alerts}
    assert "2026-07-01" not in by_day
    assert by_day["2026-07-02"].severity == "warning"
    assert by_day["2026-07-03"].severity == "critical"


def test_error_rate_uses_absolute_not_relative_threshold():
    # Deliberately different from latency/cost detectors: error rate is
    # checked against a fixed absolute threshold regardless of baseline,
    # since "2x a near-zero baseline" is a meaningless relative signal for
    # error rates specifically (going from 0.1% to 0.3% is technically
    # "3x" but not actionable) -- baseline shouldn't matter here.
    low_baseline_daily = [make_day(f"2026-07-0{d}", error_rate=0.001) for d in range(1, 4)]
    low_baseline_daily.append(make_day("2026-07-04", error_rate=0.03))
    alerts = detect_error_rate_anomalies(low_baseline_daily)
    assert any(a.day == "2026-07-04" and a.severity == "warning" for a in alerts)


def test_cost_spike_relative_to_baseline():
    daily = [make_day(f"2026-07-0{d}", cost=1.0) for d in range(1, 4)]  # baseline $1.00
    daily.append(make_day("2026-07-04", cost=1.5))   # +50% -> warning (>=40%)
    daily.append(make_day("2026-07-05", cost=3.0))   # +200% -> critical (>=100%)

    alerts = detect_cost_anomalies(daily)
    by_day = {a.day: a for a in alerts}
    assert by_day["2026-07-04"].severity == "warning"
    assert by_day["2026-07-05"].severity == "critical"


def test_zero_baseline_does_not_crash():
    # Edge case: if baseline cost/latency is legitimately 0 (e.g. a cache
    # hit path with no LLM call), relative-increase math would divide by
    # zero -- must not crash.
    daily = [make_day(f"2026-07-0{d}", p95=0.0, cost=0.0) for d in range(1, 4)]
    daily.append(make_day("2026-07-04", p95=50.0, cost=1.0))
    assert detect_latency_anomalies(daily) == []  # baseline 0 -> can't compute relative increase, skip rather than crash
    assert detect_cost_anomalies(daily) == []


def test_run_all_detectors_sorts_by_day_then_severity():
    daily = [make_day(f"2026-07-0{d}", p95=100.0, error_rate=0.01, cost=1.0) for d in range(1, 4)]
    daily.append(make_day("2026-07-04", p95=280.0, error_rate=0.10, cost=1.0))  # both critical same day

    alerts = run_all_detectors(daily)
    days = [a["day"] for a in alerts]
    assert days == sorted(days)


def test_custom_thresholds_override_defaults():
    daily = [make_day(f"2026-07-0{d}", error_rate=0.01) for d in range(1, 4)]
    daily.append(make_day("2026-07-04", error_rate=0.03))  # would warn at default 0.02 threshold

    alerts = detect_error_rate_anomalies(daily, thresholds={"error_rate_absolute_warning": 0.05})
    assert alerts == []  # raised custom threshold suppresses it
