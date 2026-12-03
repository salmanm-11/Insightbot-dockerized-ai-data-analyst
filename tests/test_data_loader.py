"""Unit tests for CSV upload validation and data profiling."""

import io

import pytest

from src.data_loader import CSVValidationError, build_data_profile, validate_and_load_csv


def _make_upload(content: bytes, name: str = "sample.csv", size: int | None = None) -> io.BytesIO:
    """Create a BytesIO object mimicking Streamlit's UploadedFile attributes."""
    buf = io.BytesIO(content)
    buf.name = name
    buf.size = len(content) if size is None else size
    return buf


def test_valid_csv_loads_and_profiles() -> None:
    """A valid CSV returns a DataFrame and accurate profile counts."""
    csv_bytes = b"region,sales\nNorth,100\nSouth,\nEast,250\n"
    df = validate_and_load_csv(_make_upload(csv_bytes, "sales.csv"))
    profile = build_data_profile(df)

    assert profile.row_count == 3
    assert profile.column_count == 2
    assert len(profile.preview) == 3
    missing_map = dict(
        zip(profile.columns_summary["Column"], profile.columns_summary["Missing values"])
    )
    assert missing_map["region"] == 0
    assert missing_map["sales"] == 1


@pytest.mark.parametrize("filename", ["notes.txt", "report.xlsx", "no_extension"])
def test_wrong_file_type_rejected(filename: str) -> None:
    """Non-CSV filenames must raise CSVValidationError."""
    upload = _make_upload(b"col1,col2\n1,2\n", name=filename)
    with pytest.raises(CSVValidationError, match=r"\.csv"):
        validate_and_load_csv(upload)


def test_file_too_large_rejected() -> None:
    """Files exceeding the size limit must raise CSVValidationError."""
    upload = _make_upload(b"a,b\n1,2\n", name="big.csv", size=2048)
    with pytest.raises(CSVValidationError, match="exceeds"):
        validate_and_load_csv(upload, max_bytes=1024)


def test_empty_bytes_rejected() -> None:
    """Zero-byte CSV uploads must raise CSVValidationError."""
    upload = _make_upload(b"", name="empty.csv")
    with pytest.raises(CSVValidationError, match="empty"):
        validate_and_load_csv(upload)


def test_whitespace_only_file_rejected() -> None:
    """Whitespace-only CSV uploads must raise CSVValidationError."""
    upload = _make_upload(b"   \n\t\n", name="blank.csv")
    with pytest.raises(CSVValidationError, match="empty"):
        validate_and_load_csv(upload)


def test_headers_only_csv_rejected() -> None:
    """A CSV with headers but zero data rows must raise CSVValidationError."""
    upload = _make_upload(b"id,name,amount\n", name="headers_only.csv")
    with pytest.raises(CSVValidationError, match="no data rows"):
        validate_and_load_csv(upload)


def test_invalid_utf8_rejected() -> None:
    """Non-UTF8 binary data disguised as .csv must raise CSVValidationError."""
    upload = _make_upload(b"\xff\xfe\x00\x00", name="binary.csv")
    with pytest.raises(CSVValidationError, match="UTF-8"):
        validate_and_load_csv(upload)
