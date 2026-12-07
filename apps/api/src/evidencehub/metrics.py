"""Prometheus metrics. Exposed at GET /metrics."""

from __future__ import annotations

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "evidencehub_http_requests_total",
    "HTTP requests",
    ["method", "route", "status"],
)
HTTP_LATENCY = Histogram(
    "evidencehub_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
RETRIEVAL_LATENCY = Histogram(
    "evidencehub_retrieval_duration_seconds",
    "End-to-end retrieval latency (embed + search + fuse + rerank)",
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
CHAT_ANSWERS = Counter(
    "evidencehub_chat_answers_total",
    "Chat answers by grounding outcome and provider",
    ["grounding", "provider"],
)
INGESTION_JOBS = Counter(
    "evidencehub_ingestion_jobs_total",
    "Document ingestion jobs by outcome",
    ["outcome"],
)
INGESTION_LATENCY = Histogram(
    "evidencehub_ingestion_duration_seconds",
    "Document ingestion latency",
    buckets=(0.5, 1, 2.5, 5, 10, 30, 60, 120, 300),
)
