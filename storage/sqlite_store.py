"""
storage/sqlite_store.py
--------------------------
Persists spans to SQLite and provides the aggregate queries the anomaly
detectors and dashboard need: latency percentiles, error rates, and cost
totals bucketed by time window and span name.
"""

import sqlite3
import json
from datetime import datetime
from tracer.span import Span

SCHEMA = """
CREATE TABLE IF NOT EXISTS spans (
    trace_id TEXT NOT NULL,
    span_id TEXT NOT NULL PRIMARY KEY,
    parent_span_id TEXT,
    name TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT,
    duration_ms REAL,
    status TEXT NOT NULL,
    error_message TEXT,
    model TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    attributes TEXT
);
CREATE INDEX IF NOT EXISTS idx_spans_trace_id ON spans(trace_id);
CREATE INDEX IF NOT EXISTS idx_spans_name ON spans(name);
CREATE INDEX IF NOT EXISTS idx_spans_start_time ON spans(start_time);
"""


class SqliteExporter:
    """Tracer exporter that writes each span to SQLite as it completes."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def export(self, span: Span):
        with self._connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO spans
                   (trace_id, span_id, parent_span_id, name, start_time, end_time,
                    duration_ms, status, error_message, model, input_tokens,
                    output_tokens, cost_usd, attributes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    span.trace_id, span.span_id, span.parent_span_id, span.name,
                    span.start_time, span.end_time, span.duration_ms, span.status,
                    span.error_message, span.model, span.input_tokens,
                    span.output_tokens, span.cost_usd, json.dumps(span.attributes),
                ),
            )


class TraceStore:
    """Read-side queries over the same SQLite file -- used by the anomaly
    detectors and dashboard, kept separate from SqliteExporter (write side)
    so read and write concerns don't tangle."""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def get_span_names(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT DISTINCT name FROM spans ORDER BY name").fetchall()
        return [r["name"] for r in rows]

    def get_spans(self, name: str = None, start: str = None, end: str = None) -> list[dict]:
        query = "SELECT * FROM spans WHERE 1=1"
        params = []
        if name:
            query += " AND name = ?"
            params.append(name)
        if start:
            query += " AND start_time >= ?"
            params.append(start)
        if end:
            query += " AND start_time < ?"
            params.append(end)
        query += " ORDER BY start_time"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def daily_metrics(self, name: str = None) -> list[dict]:
        """Aggregates spans into daily buckets: p50/p95/p99 latency, error
        rate, and total cost. This is what the anomaly detectors and
        dashboard time-series charts are built on."""
        spans = self.get_spans(name=name)
        from collections import defaultdict

        by_day = defaultdict(list)
        for s in spans:
            day = s["start_time"][:10]  # YYYY-MM-DD prefix of ISO timestamp
            by_day[day].append(s)

        results = []
        for day in sorted(by_day.keys()):
            day_spans = by_day[day]
            durations = sorted(s["duration_ms"] for s in day_spans if s["duration_ms"] is not None)
            n = len(day_spans)
            n_errors = sum(1 for s in day_spans if s["status"] == "error")
            total_cost = sum(s["cost_usd"] or 0 for s in day_spans)

            results.append({
                "day": day,
                "n_requests": n,
                "p50_latency_ms": _percentile(durations, 0.50),
                "p95_latency_ms": _percentile(durations, 0.95),
                "p99_latency_ms": _percentile(durations, 0.99),
                "error_rate": round(n_errors / n, 4) if n else 0.0,
                "total_cost_usd": round(total_cost, 4),
            })
        return results


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Nearest-rank percentile -- simple and dependency-free (no numpy
    needed for this module), which matters since storage/ is meant to be
    usable with nothing beyond the standard library."""
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, int(round(pct * (len(sorted_values) - 1))))
    return round(sorted_values[idx], 2)
