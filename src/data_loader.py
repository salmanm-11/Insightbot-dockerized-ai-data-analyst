"""CSV upload validation and data profiling utilities for InsightBot."""

import io
from dataclasses import dataclass
from typing import Any

import pandas as pd

from src.config import MAX_UPLOAD_BYTES, MAX_UPLOAD_MB


class CSVValidationError(ValueError):
    """Raised when an uploaded file fails CSV validation checks."""


@dataclass(frozen=True)
class DataProfile:
    """Summary metrics and preview tables for a validated DataFrame."""

    row_count: int
    column_count: int
    preview: pd.DataFrame
    columns_summary: pd.DataFrame


def _read_uploaded_bytes(uploaded_file: Any) -> bytes:
    """Extract raw bytes from a Streamlit UploadedFile or file-like object."""
    if hasattr(uploaded_file, "getvalue"):
        data = uploaded_file.getvalue()
    elif hasattr(uploaded_file, "read"):
        # Reset cursor if possible so repeated reads do not see an empty buffer.
        if hasattr(uploaded_file, "seek"):
            uploaded_file.seek(0)
        data = uploaded_file.read()
    else:
        raise CSVValidationError("Unsupported file object provided.")

    if isinstance(data, str):
        return data.encode("utf-8")
    return bytes(data)


def validate_and_load_csv(
    uploaded_file: Any,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> pd.DataFrame:
    """Validate an uploaded CSV file and load it into a pandas DataFrame.

    Checks:
    1. A file was provided and its filename ends with '.csv'.
    2. File size is greater than 0 bytes and within max_bytes.
    3. Contents parse cleanly as CSV with at least one column and one row.
    """
    if uploaded_file is None:
        raise CSVValidationError("Please upload a CSV file.")

    filename = str(getattr(uploaded_file, "name", "")).strip()
    if not filename.lower().endswith(".csv"):
        raise CSVValidationError(
            "Invalid file type. Only .csv files are accepted."
        )

    raw_bytes = _read_uploaded_bytes(uploaded_file)

    # Check reported size and actual byte length so oversized uploads are caught
    # even when a file-like object does not expose a .size attribute.
    reported_size = getattr(uploaded_file, "size", len(raw_bytes))
    actual_size = max(int(reported_size), len(raw_bytes))

    if len(raw_bytes) == 0 or raw_bytes.strip() == b"":
        raise CSVValidationError(
            "The uploaded CSV file is empty. Please upload a file with headers and rows."
        )

    if actual_size > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        actual_mb = actual_size / (1024 * 1024)
        raise CSVValidationError(
            f"File size ({actual_mb:.2f} MB) exceeds the {max_mb:g} MB limit."
        )

    try:
        df = pd.read_csv(io.BytesIO(raw_bytes))
    except pd.errors.EmptyDataError as exc:
        raise CSVValidationError(
            "The CSV file has no readable columns or data."
        ) from exc
    except UnicodeDecodeError as exc:
        raise CSVValidationError(
            "Could not decode the file as UTF-8 text. Please save it as a standard UTF-8 CSV."
        ) from exc
    except (pd.errors.ParserError, ValueError) as exc:
        raise CSVValidationError(
            f"Could not parse the CSV file: {exc}"
        ) from exc

    if len(df.columns) == 0:
        raise CSVValidationError("The CSV file does not contain any columns.")

    if df.empty:
        raise CSVValidationError(
            "The CSV file contains column headers but no data rows."
        )

    return df


def build_data_profile(df: pd.DataFrame) -> DataProfile:
    """Create a concise profile with counts, preview rows, types, and missing counts."""
    row_count = int(len(df))
    column_count = int(len(df.columns))

    missing_counts = df.isna().sum()
    missing_pct = (missing_counts / row_count * 100).round(2) if row_count > 0 else 0.0

    columns_summary = pd.DataFrame(
        {
            "Column": [str(col) for col in df.columns],
            "Data type": [str(dtype) for dtype in df.dtypes],
            "Missing values": [int(missing_counts[col]) for col in df.columns],
            "Missing (%)": [float(missing_pct[col]) for col in df.columns],
        }
    )

    return DataProfile(
        row_count=row_count,
        column_count=column_count,
        preview=df.head(10),
        columns_summary=columns_summary,
    )
