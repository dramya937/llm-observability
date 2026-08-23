# 📡 llm-observability-toolkit

A span-based distributed tracer, SQLite trace store, and threshold-based
anomaly detection for LLM applications — built to plug into a real
pipeline (like [LegalDocGPT](https://github.com/dramya937/LegalDocGPT)'s
retrieve → generate → parse flow) and catch the three things that
actually break in production: **latency regressions, error rate spikes,
and cost blowouts**.

[![Tests](https://img.shields.io/badge/tests-27%2F27%20passing-brightgreen)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](requirements.txt)

---

## 🏗️ Architecture

![llm-observability-toolkit architecture](assets/architecture_diagram.png)

The core library (`tracer/`, `storage/`, `anomaly/`) has **zero
third-party dependencies** — pure Python plus the standard library's
`sqlite3`. `streamlit`/`pandas` are only needed for the dashboard, and
`pytest` only for running the test suite.

---

## 🎯 Why build this instead of just using LangSmith/Phoenix/Datadog

Those are real tools and worth knowing — but understanding what a tracer,
a metrics store, and an anomaly detector actually have to do underneath a
polished UI is what this project demonstrates. It's the same reasoning as
building the MCP server from scratch in
[dealer-ops-agent](https://github.com/dramya937/dealer-ops-agent) rather
than only consuming one: using a tool and understanding its internals are
different, provable skills.

---

## 📊 Proof it actually catches real incidents

`data/generate_traces.py` simulates 21 days of traffic through a
LegalDocGPT-style pipeline (retrieval → generation → parse) with **three
deliberately injected incidents**, the same honest-data-design approach
used in the
[fraud-monitoring project](https://github.com/dramya937/Monitoring-a-Financial-Fraud-Detection-Model):

| Days | Incident | Simulated cause |
|---|---|---|
| 8–10 | Retrieval p95 latency ~2.5x baseline | vector DB slowdown |
| 15–17 | Generation error rate jumps to 10–16% | bad prompt-template deploy |
| 20–21 | Generation cost jumps ~6x | accidental model-tier upgrade (gpt-4o → legacy gpt-4 pricing) |

Running the real detectors against this real (simulated) data:

```
=== retrieval: latency incident ===
[warning]  2026-07-08: p95 latency 148% above baseline
[critical] 2026-07-10: p95 latency 157% above baseline

=== generation: error rate incident ===
[critical] 2026-07-15: error rate 11.5% exceeds the 8% critical threshold
[critical] 2026-07-16: error rate 16.5% exceeds the 8% critical threshold
[critical] 2026-07-17: error rate 14.5% exceeds the 8% critical threshold

=== generation: cost incident ===
[critical] 2026-07-20: daily cost $7.03 is 537% above the $1.10 baseline
[critical] 2026-07-21: daily cost $7.03 is 537% above the $1.10 baseline
```

**Zero missed incidents, zero false-positive criticals.** There is a small
amount of warning-level noise on a few clean days (error rate crossing the
2% warning threshold by chance at ~1% baseline with 200 requests/day) —
documented rather than hidden, because it's a real and useful lesson: the
warning tier is inherently noisier than the critical tier at a fixed
sample size, which is exactly why a two-tier system exists instead of one
threshold.

Reproduce this yourself:
```bash
python data/generate_traces.py
python -c "
from storage.sqlite_store import TraceStore
from anomaly.detectors import run_all_detectors
store = TraceStore('data/traces.db')
for a in run_all_detectors(store.daily_metrics(name='generation')):
    print(f\"[{a['severity']}] {a['message']}\")
"
```

---

## 🐛 A real bug this caught during development

Worth stating plainly rather than pretending everything worked first try:
the initial version of the trace generator backdated timestamps by
re-deriving day order from `SELECT DISTINCT trace_id` — which silently
sorts by the random hex trace_id string, not generation order, scrambling
every injected incident onto the wrong days. Fixed by tracking the
authoritative `(trace_id, day_index)` mapping at generation time instead
of reconstructing it from a query afterward. See the comment in
`data/generate_traces.py` and `tests/test_tracer.py`'s
`test_known_llm_fields_populate_dedicated_span_fields_not_attributes` for
another regression test written after catching a similar real bug (a
`model=` kwarg landing in the generic attributes dict instead of the
dedicated `Span.model` field).

---

## 🚀 Getting Started

```bash
pip install -r requirements.txt

python data/generate_traces.py      # generates the simulated dataset
streamlit run dashboard/app.py       # interactive dashboard
```

### Instrumenting your own code

```python
from tracer.tracer import Tracer
from storage.sqlite_store import SqliteExporter

tracer = Tracer(exporter=SqliteExporter("traces.db"))

with tracer.start_trace("legal_doc_analysis"):
    with tracer.start_span("retrieval") as span:
        chunks = retriever.invoke(query)
        span.set_attribute("chunks_retrieved", len(chunks))

    with tracer.start_span("generation", model="gpt-4o") as span:
        response = llm.invoke(prompt)
        span.input_tokens = response.usage.prompt_tokens
        span.output_tokens = response.usage.completion_tokens
        span.cost_usd = compute_cost(response.usage)
```

This is a drop-in fit for the cost-tracking pattern already used in
[LegalDocGPT](https://github.com/dramya937/LegalDocGPT) and
[dealer-ops-agent](https://github.com/dramya937/dealer-ops-agent) — those
track cost/latency per-run in memory; this project is what a persistent,
queryable, alerting version of that looks like.

---

## 🗂️ Project Structure

```
llm-observability-toolkit/
│
├── tracer/
│   ├── span.py            # Span dataclass
│   └── tracer.py           # context-manager tracer, nested spans via contextvars
│
├── storage/
│   └── sqlite_store.py     # SqliteExporter (write) + TraceStore (read, aggregates)
│
├── anomaly/
│   └── detectors.py        # baseline + relative-change alerting (latency/error/cost)
│
├── data/
│   └── generate_traces.py  # 21-day simulated dataset with 3 injected incidents
│
├── dashboard/
│   └── app.py               # Streamlit: trends, alerts, trace drill-down
│
├── tests/                   # 27 tests, all offline, zero dependencies beyond pytest
│   ├── test_tracer.py
│   ├── test_storage.py
│   └── test_anomaly_detectors.py
│
├── assets/
│   └── architecture_diagram.png
│
├── requirements.txt
├── LICENSE
└── README.md
```

---

## 🧪 Testing

```bash
pip install -r requirements.txt
pytest tests/ -v
```

27/27 pass, fully offline. Coverage includes: span nesting and parent-ID
correctness, the exact regression case where `model=` was landing in the
wrong field, exception propagation through nested spans, SQLite
persistence round-trips, and every anomaly detector's threshold logic
(including zero-baseline and custom-threshold edge cases) against
hand-built synthetic metric series — not just the one generated dataset.

---

## 🛠️ Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.10+ (core library: stdlib only) |
| Tracing | Custom span-based tracer (contextvars) |
| Storage | SQLite |
| Dashboard | Streamlit |
| Testing | pytest |

---

## 📌 Future Improvements

- [ ] OpenTelemetry-compatible export (OTLP) so this can feed a real backend (Jaeger, Honeycomb) instead of only SQLite
- [ ] Statistical (not just threshold) drift detection on latency distributions, reusing the KS-test approach from the fraud-monitoring project
- [ ] Real integration: wire this tracer directly into LegalDocGPT's pipeline for genuine production traces instead of simulated ones
- [ ] Alert delivery (Slack/email) instead of console + dashboard only
- [ ] Async span support for concurrent request handling

---

## 📄 License

[MIT License](LICENSE)
