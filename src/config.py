"""Configuration loader for InsightBot.

Reads environment variables from a local .env file (if present), container
environment variables, or Streamlit Secrets (when deployed on Streamlit Cloud).
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the project root if it exists; harmless in Docker/CI when
# environment variables are injected directly.
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def get_setting(name: str, default: str = "") -> str:
    """Read a setting from environment variables, falling back to st.secrets."""
    value = os.getenv(name, "").strip()
    if value:
        return value

    # Support Streamlit Community Cloud Secrets without requiring streamlit
    # during offline CLI scripts or pytest runs.
    try:
        import streamlit as st

        secret_val = st.secrets.get(name, "")
        if secret_val:
            return str(secret_val).strip()
    except Exception:
        pass

    return default


GEMINI_API_KEY: str = get_setting("GEMINI_API_KEY", "")
GEMINI_MODEL: str = get_setting("GEMINI_MODEL", "gemini-3.5-flash-lite") or "gemini-3.5-flash-lite"

MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "10"))
MAX_UPLOAD_BYTES: int = MAX_UPLOAD_MB * 1024 * 1024

QUERY_TIMEOUT_SECONDS: int = int(os.getenv("QUERY_TIMEOUT_SECONDS", "10"))
MAX_RESULT_ROWS: int = 1000

LOG_DIR: Path = PROJECT_ROOT / "logs"
LOG_FILE: Path = LOG_DIR / "insightbot.log"
