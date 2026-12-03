"""Structured file logging and request metrics aggregation for InsightBot."""

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import LOG_FILE


@dataclass(frozen=True)
class MetricsSummary:
    """Aggregated operational metrics computed from request log entries."""

    total_requests: int
    error_count: int
    error_rate_pct: float
    avg_latency_ms: float
    total_tokens: int
    history_df: pd.DataFrame


def _get_request_logger(log_file: Path = LOG_FILE) -> logging.Logger:
    """Return a file-backed Python logger for request telemetry.

    Uses one named logger per resolved log path so tests using temporary log
    files stay isolated from the application's default log file.
    """
    resolved = log_file.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)

    logger_name = f"insightbot.requests.{resolved}"
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.FileHandler(resolved, encoding="utf-8")
        # Write one JSON object per line so logs remain both human-readable and
        # easy to parse for the Metrics dashboard.
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)

    return logger


def log_request(
    question: str,
    generated_sql: str,
    latency_ms: float,
    token_usage: int,
    status: str,
    error_type: str = "",
    log_file: Path = LOG_FILE,
) -> dict[str, Any]:
    """Log one query request to the log file without logging dataset contents."""
    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "question": question,
        "generated_sql": generated_sql,
        "latency_ms": round(float(latency_ms), 2),
        "token_usage": int(token_usage),
        "status": status,
        "error_type": error_type,
    }

    logger = _get_request_logger(log_file)
    serialized = json.dumps(record, ensure_ascii=False)
    if status == "error":
        logger.error(serialized)
    else:
        logger.info(serialized)

    for handler in logger.handlers:
        handler.flush()

    return record


def load_request_logs(log_file: Path = LOG_FILE) -> list[dict[str, Any]]:
    """Read logged request records from a JSON-lines log file."""
    if not log_file.exists():
        return []

    records: list[dict[str, Any]] = []
    with log_file.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                records.append(parsed)
    return records


def calculate_metrics(records: list[dict[str, Any]]) -> MetricsSummary:
    """Compute request totals, average latency, token usage, and error rate."""
    if not records:
        empty_df = pd.DataFrame(
            columns=[
                "timestamp",
                "question",
                "status",
                "error_type",
                "latency_ms",
                "token_usage",
            ]
        )
        return MetricsSummary(
            total_requests=0,
            error_count=0,
            error_rate_pct=0.0,
            avg_latency_ms=0.0,
            total_tokens=0,
            history_df=empty_df,
        )

    total_requests = len(records)
    error_count = sum(1 for r in records if r.get("status") != "success")
    error_rate_pct = round((error_count / total_requests) * 100.0, 2)
    avg_latency_ms = round(
        sum(float(r.get("latency_ms", 0.0) or 0.0) for r in records) / total_requests,
        2,
    )
    total_tokens = sum(int(r.get("token_usage", 0) or 0) for r in records)

    history_df = pd.DataFrame(records)
    if "timestamp" in history_df.columns:
        history_df["timestamp"] = pd.to_datetime(
            history_df["timestamp"], errors="coerce"
        )
        history_df = history_df.sort_values("timestamp")

    return MetricsSummary(
        total_requests=total_requests,
        error_count=error_count,
        error_rate_pct=error_rate_pct,
        avg_latency_ms=avg_latency_ms,
        total_tokens=total_tokens,
        history_df=history_df,
    )
