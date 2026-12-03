"""InsightBot Streamlit entry point and page navigation."""

import time

import plotly.express as px
import streamlit as st

from src.charts import build_chart
from src.config import MAX_RESULT_ROWS, MAX_UPLOAD_MB
from src.data_loader import CSVValidationError, build_data_profile, validate_and_load_csv
from src.executor import SQLExecutionError, SQLValidationError, execute_query
from src.llm import LLMGenerationError, generate_sql
from src.logger import calculate_metrics, load_request_logs, log_request


def _clear_query_state() -> None:
    """Clear stored SQL and query result state when the dataset changes."""
    st.session_state.pop("last_question", None)
    st.session_state.pop("last_sql_result", None)
    st.session_state.pop("last_exec_result", None)


def render_analyst_page() -> None:
    """Render the CSV upload, data profile, and natural-language SQL analyst UI."""
    st.title("InsightBot", anchor=False)
    st.caption(
        "Upload a CSV file to inspect its structure and ask questions in plain English."
    )

    uploaded_file = st.file_uploader(
        "Upload a CSV dataset",
        type=["csv"],
        accept_multiple_files=False,
        help=f"Maximum file size: {MAX_UPLOAD_MB} MB. Only .csv files are supported.",
        key="csv_uploader",
    )

    if uploaded_file is not None:
        try:
            df = validate_and_load_csv(uploaded_file)
        except CSVValidationError as exc:
            st.session_state.pop("df", None)
            st.session_state.pop("uploaded_filename", None)
            _clear_query_state()
            st.error(str(exc), title="Invalid CSV file", icon=":material/error:")
            return

        if st.session_state.get("uploaded_filename") != uploaded_file.name:
            _clear_query_state()

        st.session_state["df"] = df
        st.session_state["uploaded_filename"] = uploaded_file.name

    df = st.session_state.get("df")
    if df is None:
        st.info(
            f"Select a `.csv` file (up to {MAX_UPLOAD_MB} MB) above to view its data profile.",
            icon=":material/upload_file:",
        )
        return

    filename = st.session_state.get("uploaded_filename", "uploaded.csv")
    st.caption(f"Active dataset: `{filename}`")

    profile = build_data_profile(df)

    st.subheader("Data profile")
    rows_col, cols_col = st.columns(2)
    rows_col.metric("Total rows", f"{profile.row_count:,}", border=True, height="stretch")
    cols_col.metric(
        "Total columns", f"{profile.column_count:,}", border=True, height="stretch"
    )

    st.subheader("Columns, data types, and missing values")
    st.dataframe(
        profile.columns_summary,
        hide_index=True,
        alt="Table of column names, data types, and missing value counts for the uploaded CSV",
    )

    st.subheader("Preview (first 10 rows)")
    st.dataframe(
        profile.preview,
        hide_index=True,
        alt="Preview of the first 10 rows from the uploaded CSV dataset",
    )

    st.divider()
    st.subheader("Ask a question")

    with st.form("question_form"):
        question = st.text_input(
            "Ask a question about your data",
            placeholder="e.g., What is the total revenue by category?",
            key="user_question",
        )
        submitted = st.form_submit_button(
            "Run analysis",
            type="primary",
            icon=":material/query_stats:",
        )

    if submitted:
        start_time = time.perf_counter()
        generated_sql = ""
        token_usage = 0
        status = "success"
        error_type = ""

        with st.spinner("Generating and running safe SQL query..."):
            try:
                sql_result = generate_sql(question=question, df=df)
                generated_sql = sql_result.sql
                token_usage = sql_result.total_tokens

                st.session_state["last_question"] = question
                st.session_state["last_sql_result"] = sql_result

                exec_result = execute_query(sql_result.sql, df)
                st.session_state["last_exec_result"] = exec_result
            except LLMGenerationError as exc:
                status = "error"
                error_type = exc.error_type
                _clear_query_state()
                st.error(
                    str(exc),
                    title="Could not generate SQL",
                    icon=":material/error:",
                )
            except SQLValidationError as exc:
                status = "error"
                error_type = "sql_validation_error"
                st.session_state.pop("last_exec_result", None)
                st.error(
                    str(exc),
                    title="Query blocked by safety check",
                    icon=":material/error:",
                )
            except SQLExecutionError as exc:
                status = "error"
                error_type = exc.error_type
                st.session_state.pop("last_exec_result", None)
                st.error(
                    str(exc),
                    title="Query execution failed",
                    icon=":material/error:",
                )
            finally:
                latency_ms = (time.perf_counter() - start_time) * 1000.0
                log_request(
                    question=question,
                    generated_sql=generated_sql,
                    latency_ms=latency_ms,
                    token_usage=token_usage,
                    status=status,
                    error_type=error_type,
                )

    last_sql_result = st.session_state.get("last_sql_result")
    last_exec_result = st.session_state.get("last_exec_result")

    if last_exec_result is not None:
        st.subheader("Results")

        if last_exec_result.truncated:
            st.warning(
                f"Results were capped at {MAX_RESULT_ROWS:,} rows.",
                title="Row limit reached",
                icon=":material/warning:",
            )

        st.dataframe(
            last_exec_result.df,
            hide_index=True,
            alt=f"Query result table with {last_exec_result.row_count} rows",
        )

        chart = build_chart(
            last_exec_result.df,
            question=st.session_state.get("last_question", ""),
        )
        if chart is not None:
            st.plotly_chart(chart.figure, width="stretch", alt=chart.description)
            st.markdown(f"**Chart summary:** {chart.description}")

    if last_sql_result is not None:
        with st.expander("Generated SQL query", expanded=False):
            st.code(last_sql_result.sql, language="sql")
            st.caption(
                f"Model: `{last_sql_result.model}` · Tokens used: {last_sql_result.total_tokens:,}"
            )


def render_metrics_page() -> None:
    """Render the operational logging metrics dashboard page."""
    st.title("Metrics", anchor=False)
    st.caption(
        "Request volume, latency, token usage, and error rates recorded in logs/insightbot.log."
    )

    records = load_request_logs()
    summary = calculate_metrics(records)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric(
        "Total requests",
        f"{summary.total_requests:,}",
        border=True,
        height="stretch",
    )
    col2.metric(
        "Average latency",
        f"{summary.avg_latency_ms:,.1f} ms",
        border=True,
        height="stretch",
    )
    col3.metric(
        "Total tokens used",
        f"{summary.total_tokens:,}",
        border=True,
        height="stretch",
    )
    col4.metric(
        "Error rate",
        f"{summary.error_rate_pct:.1f}%",
        border=True,
        height="stretch",
    )

    if summary.total_requests == 0:
        st.info(
            "No requests logged yet. Run a question on the Data Analyst page to see metrics here.",
            icon=":material/monitoring:",
        )
        return

    st.subheader("Latency over time")
    latency_fig = px.line(
        summary.history_df,
        x="timestamp",
        y="latency_ms",
        markers=True,
        title="Request latency over time (ms)",
        labels={"timestamp": "Timestamp (UTC)", "latency_ms": "Latency (ms)"},
    )
    latency_fig.update_traces(marker={"size": 8}, line={"width": 2.5})

    min_latency = float(summary.history_df["latency_ms"].min())
    max_latency = float(summary.history_df["latency_ms"].max())
    latency_summary = (
        f"Line chart of request latency across {summary.total_requests} requests, "
        f"averaging {summary.avg_latency_ms:,.1f} ms "
        f"(min {min_latency:,.1f} ms, max {max_latency:,.1f} ms)."
    )
    st.plotly_chart(latency_fig, width="stretch", alt=latency_summary)
    st.markdown(f"**Chart summary:** {latency_summary}")

    st.subheader("Recent requests")
    display_cols = [
        col
        for col in ("timestamp", "question", "status", "error_type", "latency_ms", "token_usage")
        if col in summary.history_df.columns
    ]
    recent_df = summary.history_df[display_cols].sort_values("timestamp", ascending=False).copy()
    if "status" in recent_df.columns:
        recent_df["status"] = recent_df["status"].map(
            lambda value: "Success" if value == "success" else "Error"
        )
    if "error_type" in recent_df.columns:
        recent_df["error_type"] = recent_df["error_type"].replace("", "-")

    st.dataframe(
        recent_df,
        hide_index=True,
        alt="Log table of recent query requests showing status, latency, and token usage",
    )


def main() -> None:
    """Configure page navigation between the Data Analyst and Metrics pages."""
    st.set_page_config(layout="wide")

    page = st.navigation(
        [
            st.Page(
                render_analyst_page,
                title="InsightBot — Data Analyst",
                icon=":material/analytics:",
                url_path="analyst",
                default=True,
                help=(
                    "Upload a CSV, inspect its profile, and ask plain-English "
                    "questions answered with safe DuckDB SQL and charts."
                ),
            ),
            st.Page(
                render_metrics_page,
                title="InsightBot — Metrics",
                icon=":material/monitoring:",
                url_path="metrics",
                help=(
                    "View request counts, average latency, total tokens used, "
                    "error rate, and latency over time."
                ),
            ),
        ],
        position="top",
    )
    page.run()


if __name__ == "__main__":
    main()
