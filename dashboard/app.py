"""
dashboard/app.py
------------------
Streamlit dashboard over the trace store: latency/error/cost trends,
active alerts, and a trace drill-down table. Run with:
    streamlit run dashboard/app.py
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import streamlit as st
import pandas as pd

from storage.sqlite_store import TraceStore
from anomaly.detectors import run_all_detectors, DEFAULT_THRESHOLDS

st.set_page_config(page_title="LLM Observability", page_icon="📡", layout="wide")

st.title("📡 LLM Observability Dashboard")
st.caption(
    "Distributed tracing, latency/error/cost trends, and threshold-based "
    "anomaly detection for an LLM application's request pipeline."
)

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "traces.db")

if not os.path.exists(DB_PATH):
    st.error(f"No trace data found at {DB_PATH}. Run `python data/generate_traces.py` first.")
    st.stop()

store = TraceStore(DB_PATH)
span_names = [n for n in store.get_span_names() if n != "legal_doc_analysis"]  # exclude the root/request span from per-stage views

with st.sidebar:
    st.header("Settings")
    selected_span = st.selectbox("Span", options=span_names, index=span_names.index("generation") if "generation" in span_names else 0)
    st.divider()
    st.header("Alert thresholds")
    latency_warn = st.slider("Latency relative increase (warning)", 0.1, 2.0, DEFAULT_THRESHOLDS["p95_latency_relative_increase_warning"], 0.1)
    error_warn = st.slider("Error rate (warning)", 0.0, 0.20, DEFAULT_THRESHOLDS["error_rate_absolute_warning"], 0.01)
    cost_warn = st.slider("Cost relative increase (warning)", 0.1, 2.0, DEFAULT_THRESHOLDS["cost_relative_increase_warning"], 0.1)
    thresholds = {
        **DEFAULT_THRESHOLDS,
        "p95_latency_relative_increase_warning": latency_warn,
        "error_rate_absolute_warning": error_warn,
        "cost_relative_increase_warning": cost_warn,
    }

daily = store.daily_metrics(name=selected_span)
df = pd.DataFrame(daily)
alerts = run_all_detectors(daily, thresholds=thresholds)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total requests", int(df["n_requests"].sum()) if not df.empty else 0)
col2.metric("Avg p95 latency", f"{df['p95_latency_ms'].mean():.0f}ms" if not df.empty else "—")
col3.metric("Avg error rate", f"{df['error_rate'].mean():.1%}" if not df.empty else "—")
n_critical = sum(1 for a in alerts if a["severity"] == "critical")
col4.metric("🔴 Critical alerts", n_critical)

st.divider()

st.subheader(f"Trends — `{selected_span}` span")
c1, c2 = st.columns(2)
with c1:
    st.line_chart(df.set_index("day")[["p50_latency_ms", "p95_latency_ms", "p99_latency_ms"]])
    st.caption("Latency percentiles by day")
with c2:
    st.line_chart(df.set_index("day")[["error_rate"]])
    st.caption("Error rate by day")

st.line_chart(df.set_index("day")[["total_cost_usd"]])
st.caption("Total daily cost")

st.divider()

st.subheader("Alerts")
if not alerts:
    st.success("No alerts — all metrics within current thresholds.")
for a in alerts:
    label = f"**[{a['metric']}]** {a['message']}"
    if a["severity"] == "critical":
        st.error(label)
    else:
        st.warning(label)

st.divider()

st.subheader("Recent traces")
recent_spans = store.get_spans(name=selected_span)[-20:]
if recent_spans:
    trace_df = pd.DataFrame(recent_spans)[["start_time", "status", "duration_ms", "model", "cost_usd", "error_message"]]
    st.dataframe(trace_df, use_container_width=True)
else:
    st.info("No spans recorded for this selection yet.")
