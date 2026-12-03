"""Plotly chart selection and creation utilities for InsightBot."""

from dataclasses import dataclass

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


@dataclass(frozen=True)
class ChartResult:
    """A Plotly figure paired with accessible metadata and text summary."""

    figure: go.Figure
    title: str
    description: str
    chart_type: str


def _humanize_column(name: str) -> str:
    """Convert snake_case column names into readable axis labels."""
    return name.replace("_", " ").strip().title()


def _find_datetime_column(df: pd.DataFrame) -> str | None:
    """Return the first datetime column, or a date-like text column if parseable."""
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            return str(col)

    date_hints = ("date", "time", "month", "year", "day", "week", "quarter")
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]):
            continue
        col_lower = str(col).lower()
        if any(hint in col_lower for hint in date_hints):
            parsed = pd.to_datetime(df[col], errors="coerce")
            if parsed.notna().mean() >= 0.8:
                return str(col)

    return None


def build_chart(df: pd.DataFrame, question: str = "") -> ChartResult | None:
    """Build an appropriate Plotly chart when query results are visualizable.

    Returns None for empty, single-row, or single-column results that are
    clearer as a table or metric.
    """
    if df.empty or len(df) < 2 or len(df.columns) < 2:
        return None

    numeric_cols = [
        str(col)
        for col in df.columns
        if pd.api.types.is_numeric_dtype(df[col])
        and not pd.api.types.is_bool_dtype(df[col])
    ]
    if not numeric_cols:
        return None

    time_col = _find_datetime_column(df)
    y_col = numeric_cols[0]
    y_label = _humanize_column(y_col)

    # 1. Time series -> Line chart with markers (avoids relying on color alone).
    if time_col is not None:
        plot_df = df.copy()
        if not pd.api.types.is_datetime64_any_dtype(plot_df[time_col]):
            plot_df[time_col] = pd.to_datetime(plot_df[time_col], errors="coerce")
        plot_df = plot_df.dropna(subset=[time_col, y_col]).sort_values(time_col)
        if len(plot_df) < 2:
            return None

        x_label = _humanize_column(time_col)
        title = f"{y_label} over {x_label}"
        fig = px.line(
            plot_df,
            x=time_col,
            y=y_col,
            markers=True,
            title=title,
            labels={time_col: x_label, y_col: y_label},
        )
        fig.update_traces(marker={"size": 8}, line={"width": 2.5})
        fig.update_layout(hovermode="x unified")

        min_val = plot_df[y_col].min()
        max_val = plot_df[y_col].max()
        description = (
            f"Line chart of {y_label} across {len(plot_df)} time points "
            f"({x_label}), ranging from {min_val:,.2f} to {max_val:,.2f}."
        )
        return ChartResult(
            figure=fig,
            title=title,
            description=description,
            chart_type="line",
        )

    # 2. Category + Number -> Bar chart with direct text labels.
    categorical_cols = [
        str(col) for col in df.columns if str(col) not in numeric_cols
    ]
    if categorical_cols:
        cat_col = categorical_cols[0]
        plot_df = df[[cat_col, y_col]].dropna().copy()
        plot_df[cat_col] = plot_df[cat_col].astype(str)

        if len(plot_df) < 2:
            return None

        # Cap overly wide bar charts so axis labels stay readable.
        truncated_note = ""
        if len(plot_df) > 20:
            plot_df = plot_df.sort_values(y_col, ascending=False).head(20)
            truncated_note = " (top 20 shown)"

        x_label = _humanize_column(cat_col)
        title = f"{y_label} by {x_label}{truncated_note}"
        fig = px.bar(
            plot_df,
            x=cat_col,
            y=y_col,
            title=title,
            labels={cat_col: x_label, y_col: y_label},
            text_auto=".3s",
        )
        fig.update_traces(textposition="outside", cliponaxis=False)

        top_row = plot_df.loc[plot_df[y_col].idxmax()]
        description = (
            f"Bar chart comparing {y_label} across {len(plot_df)} {x_label} "
            f"categories{truncated_note}; highest is {top_row[cat_col]} "
            f"({top_row[y_col]:,.2f})."
        )
        return ChartResult(
            figure=fig,
            title=title,
            description=description,
            chart_type="bar",
        )

    # 3. Two numeric columns -> Scatter plot.
    if len(numeric_cols) >= 2:
        x_col = numeric_cols[0]
        y_col = numeric_cols[1]
        plot_df = df[[x_col, y_col]].dropna().head(1000)
        if len(plot_df) < 2:
            return None

        x_label = _humanize_column(x_col)
        y_label = _humanize_column(y_col)
        title = f"{y_label} vs. {x_label}"
        fig = px.scatter(
            plot_df,
            x=x_col,
            y=y_col,
            title=title,
            labels={x_col: x_label, y_col: y_label},
        )
        fig.update_traces(marker={"size": 9, "line": {"width": 1}})
        description = (
            f"Scatter plot showing {len(plot_df)} points comparing "
            f"{y_label} against {x_label}."
        )
        return ChartResult(
            figure=fig,
            title=title,
            description=description,
            chart_type="scatter",
        )

    return None
