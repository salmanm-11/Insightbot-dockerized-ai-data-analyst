"""Unit tests for Gemini SQL generation using mocked API responses."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest
from google.genai import errors

from src.llm import LLMGenerationError, build_schema_context, generate_sql


def _sample_df(rows: int = 10) -> pd.DataFrame:
    """Build a small deterministic DataFrame for LLM context tests."""
    return pd.DataFrame(
        {
            "region": [f"Region-{i}" for i in range(rows)],
            "revenue": [float(i * 10) for i in range(rows)],
        }
    )


def test_schema_context_includes_only_five_sample_rows() -> None:
    """Schema context must send column types and at most 5 rows, never the full table."""
    df = _sample_df(rows=15)
    context = build_schema_context(df, sample_rows=5)

    assert "Table name: data" in context
    assert "region (" in context
    assert "revenue (" in context
    assert "Region-0" in context
    assert "Region-4" in context
    assert "Region-5" not in context
    assert "Region-14" not in context


def test_generate_sql_with_mocked_gemini_client() -> None:
    """Mocked Gemini client returns SQL and token metadata without an API key."""
    fake_response = SimpleNamespace(
        function_calls=[
            SimpleNamespace(
                name="run_sql",
                args={"query": "SELECT region, SUM(revenue) AS total FROM data GROUP BY region"},
            )
        ],
        usage_metadata=SimpleNamespace(
            prompt_token_count=120,
            candidates_token_count=25,
            total_token_count=145,
        ),
    )
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = fake_response

    result = generate_sql(
        question="What is total revenue by region?",
        df=_sample_df(),
        model="gemini-3.5-flash-lite",
        client=mock_client,
    )

    assert result.sql == "SELECT region, SUM(revenue) AS total FROM data GROUP BY region"
    assert result.total_tokens == 145
    assert result.prompt_tokens == 120
    assert result.candidate_tokens == 25
    assert result.model == "gemini-3.5-flash-lite"
    mock_client.models.generate_content.assert_called_once()


def test_generate_sql_handles_rate_limit_gracefully() -> None:
    """Gemini 429 APIError is mapped to a friendly rate_limit LLMGenerationError."""
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = errors.APIError(
        429,
        {"error": {"status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded"}},
    )

    with pytest.raises(LLMGenerationError, match="rate limit") as exc_info:
        generate_sql(
            question="Show top 5 rows",
            df=_sample_df(),
            client=mock_client,
        )
    assert exc_info.value.error_type == "rate_limit"


def test_generate_sql_rejects_missing_tool_call() -> None:
    """If Gemini does not invoke run_sql, raise LLMGenerationError cleanly."""
    fake_response = SimpleNamespace(function_calls=[], usage_metadata=None)
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = fake_response

    with pytest.raises(LLMGenerationError, match="run_sql") as exc_info:
        generate_sql(
            question="Count rows",
            df=_sample_df(),
            client=mock_client,
        )
    assert exc_info.value.error_type == "invalid_tool_call"
