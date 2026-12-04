"""Gemini function-calling module that converts natural language into DuckDB SQL."""

import json
from dataclasses import dataclass
from typing import Any

import pandas as pd
from google import genai
from google.genai import errors, types

from src.config import get_setting

SYSTEM_INSTRUCTION = """You are a careful data analyst assistant that writes DuckDB SQL queries.
Follow these rules strictly:
1. The uploaded dataset is available as a single table named data.
2. Use ONLY the column names listed in the schema. Wrap column names containing spaces or special characters in double quotes.
3. Return a single read-only DuckDB SELECT query (a WITH CTE followed by SELECT is allowed).
4. NEVER generate DROP, DELETE, INSERT, UPDATE, ALTER, CREATE, ATTACH, COPY, PRAGMA, or multiple SQL statements.
5. Always respond by calling the run_sql tool with your SQL query."""


class LLMGenerationError(Exception):
    """Raised when SQL generation via Gemini fails."""

    def __init__(self, message: str, error_type: str = "llm_error") -> None:
        super().__init__(message)
        self.error_type = error_type


@dataclass(frozen=True)
class SQLGenerationResult:
    """Output returned from a successful Gemini SQL generation call."""

    sql: str
    total_tokens: int
    prompt_tokens: int
    candidate_tokens: int
    model: str


def build_schema_context(df: pd.DataFrame, sample_rows: int = 5) -> str:
    """Build a compact prompt context with only column metadata and 5 sample rows.

    Privacy and token-budget guard: we never serialize or send the full dataset
    to the LLM, only column names/types and at most 5 sample rows.
    """
    schema_lines = [f"- {col} ({dtype})" for col, dtype in df.dtypes.items()]
    sample_records = df.head(sample_rows).to_dict(orient="records")
    sample_json = json.dumps(sample_records, default=str, indent=2)

    return (
        "Table name: data\n"
        "Columns:\n"
        + "\n".join(schema_lines)
        + f"\n\nSample rows (up to {sample_rows}):\n"
        + sample_json
    )


def _build_run_sql_tool() -> types.Tool:
    """Define the single run_sql(query) function declaration for Gemini."""
    declaration = types.FunctionDeclaration(
        name="run_sql",
        description=(
            "Return a single read-only DuckDB SELECT query against the 'data' "
            "table to answer the user's question."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "A single read-only DuckDB SELECT SQL query.",
                }
            },
            "required": ["query"],
        },
    )
    return types.Tool(function_declarations=[declaration])


def generate_sql(
    question: str,
    df: pd.DataFrame,
    api_key: str | None = None,
    model: str | None = None,
    client: Any | None = None,
) -> SQLGenerationResult:
    """Convert a plain-English question into a DuckDB SELECT query using Gemini.

    Accepts an optional pre-configured client so unit tests can mock Gemini
    calls without requiring an API key.
    """
    clean_question = question.strip()
    if not clean_question:
        raise LLMGenerationError(
            "Please enter a question about your dataset.",
            error_type="validation_error",
        )

    resolved_key = (
        api_key if api_key is not None else get_setting("GEMINI_API_KEY", "")
    ).strip()
    resolved_model = (
        (model if model is not None else get_setting("GEMINI_MODEL", "gemini-3.5-flash-lite"))
        .strip()
        or "gemini-3.5-flash-lite"
    )

    if client is None:
        if not resolved_key or resolved_key == "your_gemini_api_key_here":
            raise LLMGenerationError(
                "AI service is not configured. Set GEMINI_API_KEY in server environment variables or .env.",
                error_type="config_error",
            )
        client = genai.Client(api_key=resolved_key)

    schema_context = build_schema_context(df, sample_rows=5)
    prompt = f"{schema_context}\n\nUser question: {clean_question}"

    # Force FunctionCallingConfigMode.ANY with allowed_function_names=["run_sql"]
    # so the model always returns structured SQL via the tool instead of free text.
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        temperature=0.0,
        tools=[_build_run_sql_tool()],
        tool_config=types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(
                mode=types.FunctionCallingConfigMode.ANY,
                allowed_function_names=["run_sql"],
            )
        ),
    )

    try:
        response = client.models.generate_content(
            model=resolved_model,
            contents=prompt,
            config=config,
        )
    except errors.APIError as exc:
        status_text = str(exc.status or "").upper()
        if exc.code == 429 or "RESOURCE_EXHAUSTED" in status_text:
            raise LLMGenerationError(
                "Gemini API rate limit reached. Please wait a moment and try again.",
                error_type="rate_limit",
            ) from exc
        if exc.code in (401, 403):
            raise LLMGenerationError(
                "Gemini API authentication failed. Please verify your GEMINI_API_KEY.",
                error_type="auth_error",
            ) from exc
        raise LLMGenerationError(
            f"Gemini API error ({exc.code}): {exc.message or 'Request failed.'}",
            error_type="api_error",
        ) from exc
    except Exception as exc:
        raise LLMGenerationError(
            f"Could not reach Gemini API: {exc}",
            error_type="api_error",
        ) from exc

    function_calls = getattr(response, "function_calls", None) or []
    sql_query = ""
    for call in function_calls:
        if getattr(call, "name", None) == "run_sql":
            args = getattr(call, "args", None) or {}
            sql_query = str(args.get("query", "")).strip()
            if sql_query:
                break

    if not sql_query:
        raise LLMGenerationError(
            "The model did not return a valid SQL query via run_sql(). Please rephrase your question.",
            error_type="invalid_tool_call",
        )

    usage = getattr(response, "usage_metadata", None)
    prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    candidate_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
    total_tokens = int(getattr(usage, "total_token_count", 0) or (prompt_tokens + candidate_tokens))

    return SQLGenerationResult(
        sql=sql_query,
        total_tokens=total_tokens,
        prompt_tokens=prompt_tokens,
        candidate_tokens=candidate_tokens,
        model=resolved_model,
    )
