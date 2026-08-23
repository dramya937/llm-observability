import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

fig, ax = plt.subplots(figsize=(10, 9.5))
ax.set_xlim(0, 11)
ax.set_ylim(0.3, 10.5)
ax.axis("off")
fig.patch.set_facecolor("white")

MAIN_FILL = "#EEF2FF"
MAIN_EDGE = "#4C51BF"
STORE_FILL = "#E6FFFA"
STORE_EDGE = "#2C7A7B"
ALERT_FILL = "#FDEDED"
ALERT_EDGE = "#C0392B"
TEXT_DARK = "#1A202C"
TEXT_SUB = "#4A5568"

def box(x, y, w, h, title, subtitle, fill=MAIN_FILL, edge=MAIN_EDGE, fontsize=11):
    rect = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.02,rounding_size=0.08",
        linewidth=1.4, edgecolor=edge, facecolor=fill, zorder=2,
    )
    ax.add_patch(rect)
    ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center",
             fontsize=fontsize, fontweight="bold", color=TEXT_DARK, zorder=3)
    ax.text(x + w / 2, y + h * 0.28, subtitle, ha="center", va="center",
             fontsize=8.5, color=TEXT_SUB, zorder=3)

def arrow(x1, y1, x2, y2, color="#718096"):
    ax.add_patch(FancyArrowPatch(
        (x1, y1), (x2, y2),
        arrowstyle="-|>", mutation_scale=13,
        linewidth=1.2, color=color, zorder=1,
    ))

ax.text(5.5, 10.15, "llm-observability-toolkit — architecture", ha="center", fontsize=15,
        fontweight="bold", color=TEXT_DARK)
ax.text(5.5, 9.82, "Span-based tracer -> SQLite -> anomaly detection -> dashboard",
        ha="center", fontsize=10, color=TEXT_SUB)

# App with nested spans
box(3.5, 8.5, 4.0, 0.85, "Your LLM app", "with tracer.start_trace(...): / start_span(...)", fontsize=10.5)
arrow(5.5, 8.5, 5.5, 7.85)

# Tracer
box(3.5, 7.0, 4.0, 0.85, "Tracer", "nested spans via contextvars (tracer.py)", fontsize=10.5)
arrow(5.5, 7.0, 5.5, 6.35)

# SQLite store
box(3.5, 5.5, 4.0, 0.85, "SQLite trace store", "SqliteExporter (write) + TraceStore (read)", fill=STORE_FILL, edge=STORE_EDGE, fontsize=10.5)
arrow(5.5, 5.5, 5.5, 4.85)

# daily_metrics
box(3.5, 4.0, 4.0, 0.85, "daily_metrics()", "p50/p95/p99 latency, error rate, cost -- by day", fill=STORE_FILL, edge=STORE_EDGE, fontsize=10.5)

# Split to anomaly detectors and dashboard
arrow(4.5, 4.0, 2.3, 3.15, color=ALERT_EDGE)
arrow(6.5, 4.0, 8.3, 3.15, color=MAIN_EDGE)

box(0.5, 2.3, 3.6, 0.85, "Anomaly detectors", "baseline + relative-change alerts (detectors.py)", fill=ALERT_FILL, edge=ALERT_EDGE, fontsize=10)
box(6.9, 2.3, 3.6, 0.85, "Streamlit dashboard", "trends, alerts, trace drill-down", fontsize=10)

arrow(2.3, 2.3, 5.0, 1.5, color=ALERT_EDGE)
box(3.5, 0.7, 4.0, 0.75, "Alerts surfaced", "console + dashboard, warning/critical", fill=ALERT_FILL, edge=ALERT_EDGE, fontsize=10)

plt.tight_layout()
plt.savefig("assets/architecture_diagram.png", dpi=200, bbox_inches="tight")
print("saved")
