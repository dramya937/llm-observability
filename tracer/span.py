"""
tracer/span.py
----------------
A Span is one traced unit of work (e.g. "retrieval", "generation",
"parse_output") within a request. Spans nest via parent_span_id, so a
single request forms a tree -- the same model OpenTelemetry uses, kept
minimal here rather than depending on the full OTel SDK.
"""

import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional


def new_id() -> str:
    return uuid.uuid4().hex[:16]


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_span_id: Optional[str]
    name: str                        # e.g. "retrieval", "generation", "parse_output"
    start_time: str
    end_time: Optional[str] = None
    duration_ms: Optional[float] = None
    status: str = "ok"               # "ok" | "error"
    error_message: Optional[str] = None
    # LLM-specific attributes -- optional, populated only for spans that
    # actually made a model call.
    model: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cost_usd: Optional[float] = None
    # Free-form extra attributes as a JSON-serializable dict, for anything
    # not covered by the fixed fields above (e.g. retrieved_chunk_count).
    attributes: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)
