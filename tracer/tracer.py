"""
tracer/tracer.py
------------------
Context-manager-based tracer. Spans nest automatically via a contextvar
stack (so a "generation" span started inside a "request" span picks up the
right parent without threading an explicit parent argument through every
call site) -- the same ergonomic pattern OpenTelemetry's SDK uses.

Usage:
    tracer = Tracer(exporter=SqliteExporter("traces.db"))

    with tracer.start_trace("legal_doc_analysis") as trace_id:
        with tracer.start_span("retrieval") as span:
            ...
        with tracer.start_span("generation", model="gpt-4o") as span:
            span.input_tokens = 1200
            span.output_tokens = 340
            span.cost_usd = 0.006
"""

import time
import contextvars
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

from tracer.span import Span, new_id

_current_trace_id: contextvars.ContextVar = contextvars.ContextVar("current_trace_id", default=None)
_current_span_id: contextvars.ContextVar = contextvars.ContextVar("current_span_id", default=None)


class SpanHandle:
    """Returned by start_span() -- lets the caller set attributes (tokens,
    cost, model) and mark errors while the span is still open."""

    def __init__(self, span: Span):
        self._span = span

    def set_error(self, message: str):
        self._span.status = "error"
        self._span.error_message = message

    def set_attribute(self, key: str, value):
        self._span.attributes[key] = value

    def __setattr__(self, key, value):
        # allow span.input_tokens = 123 style direct assignment for the
        # fixed LLM fields, falling back to normal attribute assignment
        # for _span itself
        if key == "_span":
            super().__setattr__(key, value)
        elif hasattr(self._span, key):
            setattr(self._span, key, value)
        else:
            super().__setattr__(key, value)

    def __getattr__(self, key):
        return getattr(self._span, key)


class Tracer:
    def __init__(self, exporter=None):
        self.exporter = exporter
        self._spans_by_trace: dict[str, list[Span]] = {}

    @contextmanager
    def start_trace(self, name: str):
        trace_id = new_id()
        token = _current_trace_id.set(trace_id)
        span_token = _current_span_id.set(None)
        self._spans_by_trace[trace_id] = []
        try:
            with self.start_span(name):
                yield trace_id
        finally:
            if self.exporter:
                for span in self._spans_by_trace.get(trace_id, []):
                    self.exporter.export(span)
            _current_trace_id.reset(token)
            _current_span_id.reset(span_token)

    @contextmanager
    def start_span(self, name: str, **attributes):
        trace_id = _current_trace_id.get()
        if trace_id is None:
            raise RuntimeError("start_span() called outside of a start_trace() context.")
        parent_span_id = _current_span_id.get()

        # Known LLM fields go into their dedicated Span fields; anything
        # else falls through to the free-form attributes dict.
        known_fields = {"model", "input_tokens", "output_tokens", "cost_usd"}
        span_kwargs = {k: v for k, v in attributes.items() if k in known_fields}
        extra_attrs = {k: v for k, v in attributes.items() if k not in known_fields}

        span = Span(
            trace_id=trace_id,
            span_id=new_id(),
            parent_span_id=parent_span_id,
            name=name,
            start_time=datetime.now(timezone.utc).isoformat(),
            attributes=extra_attrs,
            **span_kwargs,
        )
        start_perf = time.perf_counter()
        token = _current_span_id.set(span.span_id)
        handle = SpanHandle(span)
        try:
            yield handle
        except Exception as e:
            handle.set_error(str(e))
            raise
        finally:
            elapsed_ms = (time.perf_counter() - start_perf) * 1000
            span.duration_ms = round(elapsed_ms, 3)
            span.end_time = datetime.now(timezone.utc).isoformat()
            self._spans_by_trace.setdefault(trace_id, []).append(span)
            _current_span_id.reset(token)
