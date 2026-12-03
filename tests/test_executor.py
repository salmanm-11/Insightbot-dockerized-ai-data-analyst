"""Unit tests for SQL safety validation and in-memory DuckDB execution."""

import pandas as pd
import pytest

from src.executor import SQLValidationError, execute_query, validate_sql


@pytest.mark.parametrize(
    "unsafe_sql",
    [
        "DROP TABLE data",
        "DELETE FROM data WHERE id = 1",
        "INSERT INTO data VALUES (1, 'x')",
        "UPDATE data SET amount = 0",
        "ALTER TABLE data ADD COLUMN extra INT",
        "CREATE TABLE evil (id INT)",
        "ATTACH 'other.db' AS other",
        "COPY data TO 'out.csv'",
        "PRAGMA show_tables",
    ],
)
def test_blocked_statement_types_rejected(unsafe_sql: str) -> None:
    """Each mutating or administrative SQL statement must be rejected."""
    with pytest.raises(SQLValidationError):
        validate_sql(unsafe_sql)


@pytest.mark.parametrize(
    "multi_sql",
    [
        "SELECT * FROM data; DROP TABLE data",
        "SELECT 1; SELECT 2",
        "WITH c AS (SELECT * FROM data) SELECT * FROM c; DELETE FROM data",
    ],
)
def test_multiple_statements_rejected(multi_sql: str) -> None:
    """Chained SQL statements separated by semicolons must be rejected."""
    with pytest.raises(SQLValidationError):
        validate_sql(multi_sql)


@pytest.mark.parametrize(
    "external_sql",
    [
        "SELECT * FROM read_csv('secret.csv')",
        "SELECT * FROM read_csv_auto('secret.csv')",
        "SELECT * FROM read_parquet('secret.parquet')",
        "SELECT * FROM read_json('secret.json')",
        "SELECT * FROM glob('*')",
        "SELECT http_get('https://example.com')",
        "SELECT * FROM 'secret.csv'",
    ],
)
def test_file_and_network_access_rejected(external_sql: str) -> None:
    """DuckDB file/network functions and direct path scans must be rejected."""
    with pytest.raises(SQLValidationError):
        validate_sql(external_sql)


def test_comment_obfuscated_keyword_rejected() -> None:
    """Block comments cannot bypass keyword or multi-statement checks."""
    with pytest.raises(SQLValidationError):
        validate_sql("SELECT * FROM data; /* harmless */ DROP TABLE data")


def test_valid_select_passes_and_executes() -> None:
    """A valid read-only SELECT query passes validation and returns exact rows."""
    df = pd.DataFrame(
        {
            "category": ["Books", "Books", "Games"],
            "revenue": [10.0, 15.0, 40.0],
        }
    )
    sql = "SELECT category, SUM(revenue) AS total FROM data GROUP BY category ORDER BY total DESC;"
    cleaned = validate_sql(sql)
    assert not cleaned.endswith(";")

    result = execute_query(sql, df)
    assert result.row_count == 2
    assert result.truncated is False
    assert list(result.df["category"]) == ["Games", "Books"]
    assert list(result.df["total"]) == [40.0, 25.0]


def test_valid_cte_and_semicolon_in_string_literal_allowed() -> None:
    """A WITH...SELECT CTE and semicolons inside string literals are valid."""
    df = pd.DataFrame({"note": ["a;b", "c"], "val": [1, 2]})
    sql = "WITH filtered AS (SELECT * FROM data WHERE note = 'a;b') SELECT val FROM filtered"
    result = execute_query(sql, df)
    assert result.row_count == 1
    assert int(result.df["val"].iloc[0]) == 1


def test_result_row_limit_enforced() -> None:
    """Queries returning more than max_rows are truncated safely."""
    df = pd.DataFrame({"n": list(range(10))})
    result = execute_query("SELECT n FROM data ORDER BY n", df, max_rows=4)
    assert result.row_count == 4
    assert result.truncated is True
    assert list(result.df["n"]) == [0, 1, 2, 3]
