import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracer.tracer import Tracer
from storage.sqlite_store import SqliteExporter, TraceStore, _percentile


def test_percentile_empty_list():
    assert _percentile([], 0.5) == 0.0


def test_percentile_single_value():
    assert _percentile([10.0], 0.99) == 10.0


def test_percentile_known_values():
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    assert _percentile(values, 0.5) in (5.0, 6.0)  # nearest-rank median for n=10
    assert _percentile(values, 1.0) == 10.0
    assert _percentile(values, 0.0) == 1.0


def test_exporter_persists_and_store_reads_back(tmp_path):
    db_path = str(tmp_path / "test.db")
    exporter = SqliteExporter(db_path)
    tracer = Tracer(exporter=exporter)

    with tracer.start_trace("req"):
        with tracer.start_span("retrieval"):
            pass
        with tracer.start_span("generation", model="gpt-4o") as span:
            span.cost_usd = 0.01

    store = TraceStore(db_path)
    names = store.get_span_names()
    assert set(names) == {"req", "retrieval", "generation"}


def test_get_spans_filters_by_name(tmp_path):
    db_path = str(tmp_path / "test.db")
    exporter = SqliteExporter(db_path)
    tracer = Tracer(exporter=exporter)

    with tracer.start_trace("req"):
        with tracer.start_span("retrieval"):
            pass
        with tracer.start_span("generation"):
            pass

    store = TraceStore(db_path)
    retrieval_spans = store.get_spans(name="retrieval")
    assert len(retrieval_spans) == 1
    assert retrieval_spans[0]["name"] == "retrieval"


def test_daily_metrics_computes_error_rate(tmp_path):
    db_path = str(tmp_path / "test.db")
    exporter = SqliteExporter(db_path)
    tracer = Tracer(exporter=exporter)

    # 3 successful, 1 failed generation span, all same (real, uncontrolled)
    # day -- good enough since this test only checks the error_rate math,
    # not date bucketing (that's covered by the incident-detection tests
    # against the real generated dataset).
    for _ in range(3):
        with tracer.start_trace("req"):
            with tracer.start_span("generation"):
                pass
    try:
        with tracer.start_trace("req"):
            with tracer.start_span("generation"):
                raise ValueError("fail")
    except ValueError:
        pass

    store = TraceStore(db_path)
    daily = store.daily_metrics(name="generation")
    assert len(daily) == 1
    assert daily[0]["n_requests"] == 4
    assert daily[0]["error_rate"] == 0.25


def test_daily_metrics_sums_cost(tmp_path):
    db_path = str(tmp_path / "test.db")
    exporter = SqliteExporter(db_path)
    tracer = Tracer(exporter=exporter)

    for cost in (0.01, 0.02, 0.03):
        with tracer.start_trace("req"):
            with tracer.start_span("generation") as span:
                span.cost_usd = cost

    store = TraceStore(db_path)
    daily = store.daily_metrics(name="generation")
    assert daily[0]["total_cost_usd"] == 0.06
