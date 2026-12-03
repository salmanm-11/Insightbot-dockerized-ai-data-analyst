"""End-to-end evaluation script for InsightBot's NL-to-SQL pipeline."""

import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

# Ensure `src` is importable when invoked as `python eval/run_eval.py`.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.executor import SQLExecutionError, SQLValidationError, execute_query  # noqa: E402
from src.llm import LLMGenerationError, generate_sql  # noqa: E402


def _extract_answer(result_df: pd.DataFrame, expected_type: str) -> Any:
    """Extract the primary answer value from the first row of a query result."""
    if result_df.empty:
        return None

    first_row = result_df.iloc[0]
    if len(result_df.columns) == 1:
        return first_row.iloc[0]

    # When a query selects both a label and an aggregate (e.g. region, total),
    # pick the column matching the expected answer type.
    if expected_type == "number":
        for col in result_df.columns:
            if pd.api.types.is_numeric_dtype(result_df[col]):
                return first_row[col]
    else:
        for col in result_df.columns:
            if not pd.api.types.is_numeric_dtype(result_df[col]):
                return first_row[col]

    return first_row.iloc[0]


def _answers_match(actual: Any, expected: Any, expected_type: str) -> bool:
    """Compare actual DuckDB output against the expected ground-truth answer."""
    if actual is None or pd.isna(actual):
        return False

    if expected_type == "number":
        try:
            return abs(float(actual) - float(expected)) <= 0.05
        except (TypeError, ValueError):
            return False

    actual_str = str(actual).strip()
    expected_str = str(expected).strip()

    # Handle DATE_TRUNC('month', ...) returning 'YYYY-MM-01' when 'YYYY-MM' is expected.
    if len(expected_str) == 7 and actual_str.startswith(expected_str):
        return True

    return actual_str.lower() == expected_str.lower()


def main() -> None:
    """Run every question in eval/questions.json through Gemini + DuckDB."""
    eval_dir = Path(__file__).resolve().parent
    sample_csv = eval_dir / "sample.csv"
    questions_file = eval_dir / "questions.json"

    df = pd.read_csv(sample_csv)
    questions = json.loads(questions_file.read_text(encoding="utf-8"))

    passed = 0
    failures: list[dict[str, Any]] = []

    print(f"Running InsightBot evaluation on {len(questions)} questions...\n")

    for item in questions:
        qid = item["id"]
        question = item["question"]
        expected = item["expected"]
        expected_type = item["type"]

        generated_sql = ""
        actual_value: Any = None
        error_msg = ""

        try:
            sql_result = generate_sql(question=question, df=df)
            generated_sql = sql_result.sql
            exec_result = execute_query(generated_sql, df)
            actual_value = _extract_answer(exec_result.df, expected_type)
            is_correct = _answers_match(actual_value, expected, expected_type)
        except (LLMGenerationError, SQLValidationError, SQLExecutionError) as exc:
            is_correct = False
            error_msg = str(exc)

        if is_correct:
            passed += 1
            print(f"[PASS] Q{qid}: {question} -> {actual_value}")
        else:
            print(f"[FAIL] Q{qid}: {question}")
            failures.append(
                {
                    "id": qid,
                    "question": question,
                    "expected": expected,
                    "actual": actual_value,
                    "error": error_msg,
                    "sql": generated_sql,
                }
            )

        # Brief pause to avoid hitting free-tier burst rate limits.
        time.sleep(0.5)

    total = len(questions)
    accuracy = (passed / total * 100.0) if total else 0.0
    print(f"\nAccuracy: {passed}/{total} ({accuracy:.1f}%)")

    if failures:
        print("\nFailures:")
        for fail in failures:
            print(f"- Q{fail['id']}: {fail['question']}")
            print(f"  Expected: {fail['expected']} | Actual: {fail['actual']}")
            if fail["error"]:
                print(f"  Error: {fail['error']}")
            if fail["sql"]:
                print(f"  SQL: {fail['sql']}")


if __name__ == "__main__":
    main()
