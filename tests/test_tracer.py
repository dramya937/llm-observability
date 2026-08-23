import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracer.tracer import Tracer


class ListExporter:
    def __init__(self):
        self.exported = []

    def export(self, span):
        self.exported.append(span)


def test_start_span_outside_trace_raises():
    tracer = Tracer()
    with pytest.raises(RuntimeError, match="start_trace"):
        with tracer.start_span("orphan"):
            pass


def test_single_trace_produces_root_span():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("my_request") as trace_id:
        pass
    assert len(exp.exported) == 1
    root = exp.exported[0]
    assert root.name == "my_request"
    assert root.trace_id == trace_id
    assert root.parent_span_id is None
    assert root.status == "ok"


def test_nested_spans_have_correct_parent_ids():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request") as trace_id:
        with tracer.start_span("child"):
            pass

    by_name = {s.name: s for s in exp.exported}
    assert by_name["child"].parent_span_id == by_name["request"].span_id
    assert by_name["request"].parent_span_id is None


def test_sibling_spans_share_the_same_parent():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request"):
        with tracer.start_span("step_a"):
            pass
        with tracer.start_span("step_b"):
            pass

    by_name = {s.name: s for s in exp.exported}
    assert by_name["step_a"].parent_span_id == by_name["step_b"].parent_span_id


def test_known_llm_fields_populate_dedicated_span_fields_not_attributes():
    """Regression test for a real bug caught during development: model=
    passed as a start_span kwarg was landing in the generic attributes
    dict instead of Span.model."""
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request"):
        with tracer.start_span("generation", model="gpt-4o"):
            pass

    gen_span = next(s for s in exp.exported if s.name == "generation")
    assert gen_span.model == "gpt-4o"
    assert "model" not in gen_span.attributes


def test_unknown_kwargs_land_in_attributes_dict():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request"):
        with tracer.start_span("retrieval", vector_db="pinecone"):
            pass

    span = next(s for s in exp.exported if s.name == "retrieval")
    assert span.attributes["vector_db"] == "pinecone"


def test_set_attribute_after_span_starts():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request"):
        with tracer.start_span("retrieval") as span:
            span.set_attribute("chunks_retrieved", 5)

    s = next(s for s in exp.exported if s.name == "retrieval")
    assert s.attributes["chunks_retrieved"] == 5


def test_direct_field_assignment_on_span_handle():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request"):
        with tracer.start_span("generation") as span:
            span.input_tokens = 1200
            span.output_tokens = 340
            span.cost_usd = 0.006

    s = next(s for s in exp.exported if s.name == "generation")
    assert s.input_tokens == 1200
    assert s.output_tokens == 340
    assert s.cost_usd == 0.006


def test_exception_marks_span_error_and_still_propagates():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with pytest.raises(ValueError, match="boom"):
        with tracer.start_trace("request"):
            with tracer.start_span("risky"):
                raise ValueError("boom")

    span = next(s for s in exp.exported if s.name == "risky")
    assert span.status == "error"
    assert span.error_message == "boom"


def test_duration_is_recorded_and_nonnegative():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request"):
        with tracer.start_span("step"):
            pass

    span = next(s for s in exp.exported if s.name == "step")
    assert span.duration_ms is not None
    assert span.duration_ms >= 0


def test_multiple_traces_do_not_leak_spans_into_each_other():
    exp = ListExporter()
    tracer = Tracer(exporter=exp)
    with tracer.start_trace("request_a") as trace_a:
        with tracer.start_span("step"):
            pass
    with tracer.start_trace("request_b") as trace_b:
        with tracer.start_span("step"):
            pass

    trace_a_spans = [s for s in exp.exported if s.trace_id == trace_a]
    trace_b_spans = [s for s in exp.exported if s.trace_id == trace_b]
    assert len(trace_a_spans) == 2  # root + step
    assert len(trace_b_spans) == 2
    assert trace_a != trace_b
