# InsightBot — Dockerized AI Data Analyst

[![Live App](https://img.shields.io/badge/Live%20Demo-Streamlit%20Cloud-FF4B4B?logo=streamlit&logoColor=white)](https://insightbot-dockerized-ai-data-analyst-awbnljispv9gvh9gn7aqhg.streamlit.app/)
[![CI](https://github.com/salmanm-11/Insightbot-dockerized-ai-data-analyst/actions/workflows/ci.yml/badge.svg)](https://github.com/salmanm-11/Insightbot-dockerized-ai-data-analyst/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-In--Memory-FFF000?logo=duckdb&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-Non--Root-2496ED?logo=docker&logoColor=white)

> **Live App:** https://insightbot-dockerized-ai-data-analyst-awbnljispv9gvh9gn7aqhg.streamlit.app/
>
> **Evaluation Accuracy:** `[Run python eval/run_eval.py and paste accuracy here, e.g., 17/18 (94.4%)]`
>
> **Demo:**
>
> `![InsightBot Demo](docs/demo.gif)` *(Placeholder — add a short screen recording GIF here)*

---

## Project Summary

InsightBot is a containerized, security-hardened AI data analyst built with Python 3.11, Streamlit, DuckDB, Plotly, and the Google Gemini API (`google-genai`). Users upload any `.csv` dataset (up to 10 MB), inspect an automated data profile, and ask analytical questions in plain English; Gemini translates each question into a single read-only DuckDB `SELECT` query using strict function calling (`run_sql`), which passes through a SQL allow-list validator before running inside an isolated in-memory DuckDB connection to produce interactive tables, charts, and request telemetry.

---

## Key Features

- **CSV Upload & Automated Profiling:** Validates file extension (`.csv`), size (`<= 10 MB`), non-empty content, and UTF-8 parsing, then displays row/column counts, column data types, missing value counts/percentages, and a 10-row preview.
- **Plain-English to SQL (`run_sql` Tool):** Uses Gemini function calling (`FunctionCallingConfigMode.ANY`) with only column names, data types, and 5 sample rows—never sending the full dataset to the LLM.
- **Strict Read-Only SQL Sandbox:** Allows only a single `SELECT` (or `WITH ... SELECT`) query, blocks mutating/admin commands and file/network functions, and executes in an ephemeral `:memory:` DuckDB instance with a query timeout and 1,000-row cap.
- **Interactive Tables & Auto-Charting:** Displays query results as a table, generates Plotly line, bar, or scatter charts with titles, axis labels, and text summaries when appropriate, and reveals the generated SQL in an expandable panel for verification.
- **Request Logging & Metrics Page:** Logs request timestamps, questions, SQL, latency (ms), token usage, and status/error types to `logs/insightbot.log` (never dataset rows) and visualizes KPIs and latency trends on the **Metrics** page.
- **Production-Style Packaging & CI:** Ships as a non-root Docker container with Docker Compose and runs `pytest`, `pip-audit`, and `docker build` automatically via GitHub Actions.

---

## Architecture

```mermaid
flowchart LR
    U["User Browser (Streamlit UI)"] -->|"1. Upload .csv (<= 10 MB)"| DL["src/data_loader.py (Validate and Profile)"]
    U -->|"2. Ask plain-English question"| LLM["src/llm.py (Gemini Function Calling: run_sql)"]
    DL -->|"Schema and 5 sample rows only"| LLM
    LLM -->|"Generated SQL"| EX["src/executor.py (SQL Allow-List and DuckDB)"]
    DL -->|"In-memory table: data"| EX
    EX -->|"Result DataFrame"| CH["src/charts.py (Plotly Chart and Summary)"]
    EX -->|"Result Table"| U
    CH -->|"Chart and Text Summary"| U
    EX -->|"Telemetry only (no CSV data)"| LOG["src/logger.py (logs/insightbot.log)"]
    LOG -->|"KPIs and Latency Chart"| MET["Metrics Page"]
```

---

## Quick Start

### Option 1: Run with Docker Compose (Recommended)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/salmanm-11/Insightbot-dockerized-ai-data-analyst.git
   cd Insightbot-dockerized-ai-data-analyst
   ```

2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Open `.env` and add your `GEMINI_API_KEY`.

3. **Build and launch:**
   ```bash
   docker compose up --build
   ```

4. **Open the app:** Visit `http://localhost:8501`.

### Option 2: Run Locally with Python

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# macOS/Linux:        source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

---

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `GEMINI_API_KEY` | *(required)* | Google Gemini API key loaded from `.env`, container env, or Streamlit Secrets. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model ID used for `run_sql` function calling. |
| `MAX_UPLOAD_MB` | `10` | Maximum allowed CSV file upload size in megabytes. |
| `QUERY_TIMEOUT_SECONDS` | `10` | Maximum DuckDB execution time per query in seconds. |

---

## Security

- **Secret Management:** API keys are loaded at runtime via `python-dotenv` / `os.getenv()` (with `st.secrets` fallback for Streamlit Cloud) in `src/config.py`, never hard-coded in source files. Both `.gitignore` and `.dockerignore` exclude `.env`.
- **Zero Full-Dataset Exposure:** `build_schema_context()` in `src/llm.py` sends only column names, types, and at most 5 sample rows to Gemini.
- **SQL Allow-List & Comment/Quote Scanner:** `validate_sql()` in `src/executor.py` uses a character-level scanner to strip comments and mask quoted literals, permitting only a single `SELECT` (or `WITH ... SELECT`) statement. It explicitly rejects `DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `CREATE`, `ATTACH`, `DETACH`, `COPY`, `PRAGMA`, chained statements (`;`), file/network functions (`read_csv`, `read_parquet`, `read_json`, `glob`, `http_get`, etc.), and direct `FROM 'file'` scans.
- **No `eval` or `exec`:** LLM output is never passed to Python's `eval()` or `exec()`.
- **Bounded In-Memory Execution:** Queries execute on an ephemeral `:memory:` DuckDB connection interrupted after `QUERY_TIMEOUT_SECONDS` and capped at `1,000` rows (`MAX_RESULT_ROWS`).
- **Non-Root Container:** `Dockerfile` runs on `python:3.11-slim` as a dedicated non-root user (`appuser`).
- **CI Dependency Auditing:** `.github/workflows/ci.yml` runs `pip-audit` on every push and pull request alongside `pytest` and `docker build`.

---

## Accessibility

InsightBot uses native Streamlit components and [.streamlit/config.toml](.streamlit/config.toml) to support keyboard and assistive-technology users:

- **Visible Labels:** Every input control (`Upload a CSV dataset`, `Ask a question about your data`) has a visible label.
- **High-Contrast Light & Dark Themes:** `.streamlit/config.toml` sets high-contrast foreground, background, primary button, and widget border colors for both light and dark modes, with `linkUnderline = true`.
- **Not Color-Only:** Alerts pair Material icons with titles and text; line/scatter charts use markers; bar charts display direct numeric labels; and the Metrics table outputs explicit `"Success"` / `"Error"` text.
- **Descriptive `alt=` & Chart Summaries:** Every table (`st.dataframe`) and chart (`st.plotly_chart`) defines a descriptive `alt=` attribute and displays a **Chart summary** takeaway underneath.
- **Keyboard-Only Operation:** Navigation, uploads, form submission (`Enter`), and SQL expanders operate via `Tab`, `Shift+Tab`, `Enter`, and `Space`.

---

## Tests & Evaluation

### Unit Tests (`pytest`)

All unit tests mock the Gemini client (`tests/test_llm.py`) so the suite runs offline without an API key:

```bash
pytest -v
```

| Test File | Coverage |
| --- | --- |
| `tests/test_data_loader.py` | Rejects wrong file types, oversized files, empty/headers-only files, and invalid UTF-8; verifies profile counts. |
| `tests/test_executor.py` | Rejects every blocked statement (`DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `CREATE`, `ATTACH`, `COPY`, `PRAGMA`), multi-statement SQL, comment obfuscation, and file/network functions; verifies valid `SELECT`, CTEs, and row limits. |
| `tests/test_logger.py` | Verifies JSON-lines request logging round-trips and metrics aggregation (averages, totals, error rate). |
| `tests/test_llm.py` | Verifies 5-row schema-only context, mocked `run_sql()` extraction, `429` rate-limit handling, and missing tool calls. |

### Accuracy Evaluation (`eval/`)

`eval/` contains a 200-row synthetic sales dataset (`eval/sample.csv`) and 18 ground-truth questions (`eval/questions.json`). With `GEMINI_API_KEY` set in `.env`, run:

```bash
python eval/run_eval.py
```

The script executes every question through the real Gemini + DuckDB pipeline, checks answers against ground truth, and prints the accuracy percentage and any failures.

---

## Project Structure

```text
insightbot/
├── app.py                     # Streamlit UI, Data Analyst & Metrics navigation
├── src/
│   ├── config.py              # Environment & st.secrets configuration loader
│   ├── data_loader.py         # CSV validation and data profiling
│   ├── llm.py                 # Gemini function calling (run_sql)
│   ├── executor.py            # SQL safety validator and DuckDB runner
│   ├── charts.py              # Plotly chart selection and text summaries
│   └── logger.py              # Request file logging and metrics calculation
├── tests/                     # Offline pytest unit tests (Gemini mocked)
├── eval/
│   ├── sample.csv             # 200-row sales benchmark dataset
│   ├── questions.json         # 18 ground-truth Q&A pairs
│   └── run_eval.py            # End-to-end accuracy evaluation script
├── .streamlit/config.toml     # Upload limit and accessible light/dark theme
├── .github/workflows/ci.yml   # GitHub Actions CI (pytest, pip-audit, docker build)
├── Dockerfile                 # Non-root Python 3.11-slim container
├── docker-compose.yml         # Local Compose setup with .env and log volume
├── .env.example               # Environment variable template
└── requirements.txt           # Python dependencies
```

---

## Limitations

- **Single-Table CSV Scope:** Analyzes one uploaded `.csv` file at a time (registered as `data`), capped at `10 MB` upload size and `1,000` returned rows per query.
- **Session-Only Data Storage:** Uploaded datasets live in Streamlit session memory (`st.session_state`); only request telemetry (`logs/insightbot.log`) is persisted on disk.
- **LLM & Quota Dependence:** SQL accuracy and response speed depend on Gemini API availability, rate limits, and descriptive column names in the CSV.
- **Chart Heuristics:** Auto-charting targets time-series line charts, category-vs-number bar charts (top 20 categories), and two-variable scatter plots; multi-series or complex outputs fall back cleanly to the table view.
