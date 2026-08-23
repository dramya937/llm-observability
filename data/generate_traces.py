"""
data/generate_traces.py
--------------------------
Simulates 21 days of traffic through a hypothetical LLM application (an
analogue of LegalDocGPT: retrieval -> generation -> parse pipeline), with
THREE deliberately injected incidents so the anomaly detectors have
something real to catch -- same design philosophy as the fraud-monitoring
project's drift/decay data:

  Days 1-6:   normal baseline traffic
  Days 7-9:   LATENCY INCIDENT -- retrieval span duration roughly triples
              (simulating a vector DB slowdown)
  Days 10-13: back to normal
  Days 14-16: ERROR RATE INCIDENT -- generation span error rate jumps to
              ~12% (simulating a bad prompt-template deploy)
  Days 17-18: back to normal
  Days 19-21: COST INCIDENT -- generation switches to a pricier model
              (simulating an accidental model-tier upgrade)
"""

import sys
import os
import random
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tracer.tracer import Tracer
from storage.sqlite_store import SqliteExporter

RNG = random.Random(7)

START_DATE = datetime(2026, 7, 1, tzinfo=timezone.utc)
N_DAYS = 21
REQUESTS_PER_DAY = 200  # raised from 40: at 40/day, a baseline ~1% error rate produces
                          # enough sampling noise (0 or 1 error -> 0% or 2.5%) to spuriously
                          # cross a 2% warning threshold on clean days. 200/day stabilizes the
                          # daily estimate enough that the threshold reflects real signal, not noise.

CHEAP_MODEL_COST_PER_CALL = (0.003, 0.008)     # (min, max) simulated $ per generation call
EXPENSIVE_MODEL_COST_PER_CALL = (0.025, 0.045)  # ~5-8x pricier -- the injected cost incident


def simulate_request(tracer: Tracer, day_index: int, request_index: int) -> tuple[str, bool]:
    """Returns (trace_id, had_error) -- always returns the trace_id even on
    a simulated failure, so the caller can reliably backdate every trace's
    timestamps without needing to reconstruct which trace_id corresponds
    to which request after the fact."""
    is_latency_incident = 7 <= day_index <= 9
    is_error_incident = 14 <= day_index <= 16
    is_cost_incident = 19 <= day_index <= 21
    had_error = False

    with tracer.start_trace("legal_doc_analysis") as trace_id:
        with tracer.start_span("retrieval") as span:
            base_latency = RNG.uniform(80, 150)
            if is_latency_incident:
                base_latency *= RNG.uniform(2.5, 3.5)
            _sleep_ms(base_latency)
            span.set_attribute("chunks_retrieved", RNG.randint(3, 8))

        try:
            with tracer.start_span("generation") as span:
                if is_cost_incident:
                    span.model = "gpt-4-legacy"
                    cost = RNG.uniform(*EXPENSIVE_MODEL_COST_PER_CALL)
                else:
                    span.model = "gpt-4o"
                    cost = RNG.uniform(*CHEAP_MODEL_COST_PER_CALL)
                span.input_tokens = RNG.randint(800, 2000)
                span.output_tokens = RNG.randint(150, 500)
                span.cost_usd = round(cost, 5)

                error_chance = 0.12 if is_error_incident else 0.01
                if RNG.random() < error_chance:
                    _sleep_ms(RNG.uniform(200, 400))
                    raise RuntimeError("generation_failed: upstream model API error")
                _sleep_ms(RNG.uniform(300, 900))
        except RuntimeError:
            # The span itself already recorded status="error" (start_span's
            # except clause does that before re-raising) -- caught here so
            # the simulation loop continues and trace_id is still returned.
            had_error = True

        if not had_error:
            with tracer.start_span("parse_output") as span:
                _sleep_ms(RNG.uniform(2, 8))

    return trace_id, had_error


def _sleep_ms(ms: float):
    """Busy-ish wait scaled down so generating thousands of traces doesn't
    take real minutes -- the RELATIVE differences between normal/incident
    periods are what matter for the anomaly detectors, not absolute
    real-world timing, so we compress everything by 1000x."""
    import time
    time.sleep(ms / 1000 / 1000)  # 1000x compression


def main(db_path: str = "data/traces.db"):
    if os.path.exists(db_path):
        os.remove(db_path)

    exporter = SqliteExporter(db_path)
    tracer = Tracer(exporter=exporter)

    n_errors = 0
    n_requests = 0
    trace_day_map = []  # authoritative (trace_id, day_index) pairs, built at generation time
    for day_index in range(N_DAYS):
        for request_index in range(REQUESTS_PER_DAY):
            trace_id, had_error = simulate_request(tracer, day_index, request_index)
            trace_day_map.append((trace_id, day_index))
            if had_error:
                n_errors += 1
            n_requests += 1

    # Backdate using the exact (trace_id, day_index) pairs recorded during
    # generation -- NOT by re-deriving order from the DB afterward, which
    # is the bug this replaced: `SELECT DISTINCT trace_id` sorts by the
    # random hex trace_id string, silently scrambling which day each trace
    # was meant to represent and making every injected incident land on
    # the wrong days.
    _backdate_timestamps(db_path, trace_day_map)

    print(f"Generated {n_requests} simulated requests ({n_errors} errors) across {N_DAYS} days -> {db_path}")


def _backdate_timestamps(db_path: str, trace_day_map: list[tuple[str, int]]):
    """Rewrites each trace's spans to have start_time/end_time distributed
    across the simulated N_DAYS window instead of clustered at the actual
    (compressed) generation time. Uses the authoritative trace_id ->
    day_index mapping built during generation, not a re-derived order."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    rng = random.Random(11)
    for trace_id, day_index in trace_day_map:
        sim_time = START_DATE + timedelta(days=day_index, hours=rng.uniform(0, 23), minutes=rng.uniform(0, 59))
        iso_time = sim_time.isoformat()
        cur.execute("UPDATE spans SET start_time = ?, end_time = ? WHERE trace_id = ?",
                    (iso_time, iso_time, trace_id))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
