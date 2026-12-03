"""Unit tests for request logging and metrics calculation."""

from pathlib import Path

from src.logger import calculate_metrics, load_request_logs, log_request


def test_calculate_metrics_empty() -> None:
    """Empty log history yields zero counts, zero latency, and zero error rate."""
    summary = calculate_metrics([])
    assert summary.total_requests == 0
    assert summary.error_count == 0
    assert summary.error_rate_pct == 0.0
    assert summary.avg_latency_ms == 0.0
    assert summary.total_tokens == 0
    assert summary.history_df.empty


def test_calculate_metrics_mixed_records() -> None:
    """Metrics calculation computes exact averages, totals, and error rates."""
    records = [
        {
            "timestamp": "2026-12-01T10:00:00+00:00",
            "question": "Total sales?",
            "generated_sql": "SELECT SUM(total_sales) FROM data",
            "latency_ms": 100.0,
            "token_usage": 150,
            "status": "success",
            "error_type": "",
        },
        {
            "timestamp": "2026-12-01T10:01:00+00:00",
            "question": "Sales by region?",
            "generated_sql": "SELECT region, SUM(total_sales) FROM data GROUP BY region",
            "latency_ms": 200.0,
            "token_usage": 250,
            "status": "success",
            "error_type": "",
        },
        {
            "timestamp": "2026-12-01T10:02:00+00:00",
            "question": "Bad query",
            "generated_sql": "",
            "latency_ms": 300.0,
            "token_usage": 0,
            "status": "error",
            "error_type": "rate_limit",
        },
    ]

    summary = calculate_metrics(records)
    assert summary.total_requests == 3
    assert summary.error_count == 1
    assert summary.error_rate_pct == 33.33
    assert summary.avg_latency_ms == 200.0
    assert summary.total_tokens == 400
    assert len(summary.history_df) == 3


def test_log_request_and_reload_roundtrip(tmp_path: Path) -> None:
    """Logging to a temporary file writes JSONL entries without dataset contents."""
    log_file = tmp_path / "insightbot.log"
    log_request(
        question="Count orders",
        generated_sql="SELECT COUNT(*) FROM data",
        latency_ms=123.45,
        token_usage=90,
        status="success",
        log_file=log_file,
    )
    log_request(
        question="Broken query",
        generated_sql="DROP TABLE data",
        latency_ms=45.55,
        token_usage=50,
        status="error",
        error_type="sql_validation_error",
        log_file=log_file,
    )

    records = load_request_logs(log_file)
    assert len(records) == 2
    summary = calculate_metrics(records)
    assert summary.total_requests == 2
    assert summary.error_count == 1
    assert summary.error_rate_pct == 50.0
    assert summary.total_tokens == 140
