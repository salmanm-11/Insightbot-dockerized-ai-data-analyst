"""SQL safety validation and in-memory DuckDB query execution for InsightBot."""

import re
import threading
from dataclasses import dataclass

import duckdb
import pandas as pd

from src.config import MAX_RESULT_ROWS, QUERY_TIMEOUT_SECONDS

# Statement types and commands that can mutate data, alter schemas, or change
# engine configuration. Checked as whole words outside quotes/comments.
BLOCKED_KEYWORDS: tuple[str, ...] = (
    "DROP",
    "DELETE",
    "INSERT",
    "UPDATE",
    "ALTER",
    "CREATE",
    "ATTACH",
    "DETACH",
    "COPY",
    "PRAGMA",
    "EXPORT",
    "IMPORT",
    "CALL",
    "LOAD",
    "INSTALL",
    "REPLACE",
    "TRUNCATE",
    "MERGE",
    "VACUUM",
    "GRANT",
    "REVOKE",
    "EXEC",
    "EXECUTE",
    "SET",
    "USE",
    "SHOW",
    "DESCRIBE",
    "EXPLAIN",
    "SUMMARIZE",
)

# DuckDB table/scalar functions that read local files, environment secrets,
# or remote URLs.
BLOCKED_FUNCTIONS: tuple[str, ...] = (
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "read_json",
    "read_json_auto",
    "read_ndjson",
    "read_ndjson_auto",
    "read_text",
    "read_blob",
    "read_xlsx",
    "parquet_scan",
    "csv_scan",
    "json_scan",
    "iceberg_scan",
    "delta_scan",
    "sqlite_scan",
    "postgres_scan",
    "mysql_scan",
    "glob",
    "http_get",
    "http_post",
    "http_put",
    "http_delete",
    "httpfs",
    "duckdb_secrets",
    "duckdb_extensions",
    "getenv",
    "system",
)

_BLOCKED_KEYWORD_RE = re.compile(
    r"\b(" + "|".join(BLOCKED_KEYWORDS) + r")\b",
    re.IGNORECASE,
)
_BLOCKED_FUNCTION_RE = re.compile(
    r"\b(" + "|".join(BLOCKED_FUNCTIONS) + r")\s*\(",
    re.IGNORECASE,
)
# DuckDB supports replacement scans such as `SELECT * FROM 'secret.csv'`.
# Rejecting string literals directly after FROM or JOIN closes that bypass
# while still allowing normal string filters in WHERE clauses.
_DIRECT_FILE_SCAN_RE = re.compile(
    r"\b(FROM|JOIN)\s+''",
    re.IGNORECASE,
)


class SQLValidationError(ValueError):
    """Raised when a generated SQL query fails read-only safety checks."""


class SQLExecutionError(RuntimeError):
    """Raised when safe DuckDB execution fails or times out."""

    def __init__(self, message: str, error_type: str = "execution_error") -> None:
        super().__init__(message)
        self.error_type = error_type


@dataclass(frozen=True)
class QueryExecutionResult:
    """Result DataFrame and metadata returned by execute_query()."""

    df: pd.DataFrame
    sql: str
    row_count: int
    truncated: bool


def _mask_sql_for_inspection(sql: str) -> str:
    """Strip SQL comments and mask string/identifier contents for safe scanning.

    Why a character scanner instead of a simple regex: it prevents attackers or
    malformed LLM output from hiding keywords inside `/*...*/` comments or
    splitting tokens, while keeping semicolons inside `'value;here'` literals
    from triggering false positives.
    """
    out: list[str] = []
    i = 0
    n = len(sql)

    while i < n:
        ch = sql[i]

        # Line comment: -- until newline
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            out.append(" ")
            i += 2
            while i < n and sql[i] != "\n":
                i += 1
            continue

        # Block comment: /* ... */
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            out.append(" ")
            i += 2
            closed = False
            while i + 1 < n:
                if sql[i] == "*" and sql[i + 1] == "/":
                    i += 2
                    closed = True
                    break
                i += 1
            if not closed:
                raise SQLValidationError("Unclosed SQL block comment.")
            continue

        # Single-quoted string literal: mask contents as ''
        if ch == "'":
            i += 1
            closed = False
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                raise SQLValidationError("Unclosed string literal in SQL query.")
            out.append("''")
            continue

        # Double-quoted identifier: mask contents as ""
        if ch == '"':
            i += 1
            closed = False
            while i < n:
                if sql[i] == '"':
                    if i + 1 < n and sql[i + 1] == '"':
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                raise SQLValidationError("Unclosed quoted identifier in SQL query.")
            out.append('""')
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def validate_sql(sql: str) -> str:
    """Validate that SQL is a single, read-only SELECT statement.

    Returns the cleaned SQL (without a trailing semicolon) if valid, or raises
    SQLValidationError if any unsafe construct is detected.
    """
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("SQL query is empty.")

    raw_clean = sql.strip()
    masked = _mask_sql_for_inspection(raw_clean).strip()

    # Allow at most one trailing semicolon at the very end of the query.
    if masked.endswith(";"):
        masked = masked[:-1].strip()
        if raw_clean.endswith(";"):
            raw_clean = raw_clean[:-1].strip()

    if ";" in masked:
        raise SQLValidationError(
            "Multiple SQL statements are not allowed. Only a single SELECT query is permitted."
        )

    if not re.match(r"^(SELECT|WITH)\b", masked, re.IGNORECASE):
        raise SQLValidationError(
            "Only read-only SELECT queries are allowed."
        )

    if re.match(r"^WITH\b", masked, re.IGNORECASE) and not re.search(
        r"\bSELECT\b", masked, re.IGNORECASE
    ):
        raise SQLValidationError("WITH queries must contain a SELECT statement.")

    keyword_match = _BLOCKED_KEYWORD_RE.search(masked)
    if keyword_match:
        raise SQLValidationError(
            f"Blocked SQL keyword detected: {keyword_match.group(1).upper()}."
        )

    func_match = _BLOCKED_FUNCTION_RE.search(masked)
    if func_match:
        raise SQLValidationError(
            f"File or network access function is not allowed: {func_match.group(1)}()."
        )

    if _DIRECT_FILE_SCAN_RE.search(masked):
        raise SQLValidationError(
            "Direct file path scans in FROM/JOIN are not allowed. Query the 'data' table only."
        )

    return raw_clean


def execute_query(
    sql: str,
    df: pd.DataFrame,
    timeout_seconds: int = QUERY_TIMEOUT_SECONDS,
    max_rows: int = MAX_RESULT_ROWS,
) -> QueryExecutionResult:
    """Validate and execute a read-only SQL query against an in-memory DuckDB table.

    The DataFrame is registered as the table named `data` on a fresh `:memory:`
    connection that is closed immediately after execution.
    """
    clean_sql = validate_sql(sql)

    # Wrap the validated SELECT in an outer LIMIT (max_rows + 1) so DuckDB stops
    # early on huge results and we can detect whether truncation occurred.
    bounded_sql = f"SELECT * FROM ({clean_sql}) AS _insightbot_result LIMIT {max_rows + 1}"

    con = duckdb.connect(database=":memory:")
    timer = threading.Timer(timeout_seconds, con.interrupt)
    try:
        con.register("data", df)
        timer.start()
        result_df = con.execute(bounded_sql).fetchdf()
    except duckdb.InterruptException as exc:
        raise SQLExecutionError(
            f"Query timed out after {timeout_seconds} seconds.",
            error_type="timeout_error",
        ) from exc
    except duckdb.Error as exc:
        raise SQLExecutionError(
            f"DuckDB could not execute the query: {exc}",
            error_type="execution_error",
        ) from exc
    finally:
        timer.cancel()
        con.close()

    truncated = len(result_df) > max_rows
    if truncated:
        result_df = result_df.iloc[:max_rows].reset_index(drop=True)

    return QueryExecutionResult(
        df=result_df,
        sql=clean_sql,
        row_count=len(result_df),
        truncated=truncated,
    )
