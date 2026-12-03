# InsightBot

> **Live Demo:** `[Add live deployment link here]`
>
> **Evaluation Accuracy:** `[Run python eval/run_eval.py and paste accuracy here, e.g., 17/18 (94.4%)]`
>
> **Demo:**
>
> `![InsightBot Demo](docs/demo.gif)` *(Placeholder — add a short screen recording GIF here)*

## Summary

InsightBot is a containerized, security-focused AI data analyst built with Python, Streamlit, DuckDB, Plotly, and the Google Gemini API. Users upload a CSV dataset, review an automatic data profile, and ask questions in plain English; Gemini converts each question into a single read-only DuckDB `SELECT` query via function calling (`run_sql`), which is validated against strict SQL allow-list rules and executed in an isolated in-memory DuckDB connection to return interactive tables, charts, and operational telemetry.

## Features

- **CSV Upload & Profiling:** Validates file type (`.csv`), size (up to `10 MB`), non-empty contents, and UTF-8 CSV parsing before displaying row/column counts, column types, missing value counts/percentages, and a 10-row preview.
- **Natural-Language to SQL (`run_sql`):** Uses Gemini function calling (`google-genai` SDK) with only the table schema and 5 sample rows—never the full dataset.
- **Read-Only SQL Sandbox:** Enforces a single `SELECT` (or `WITH ... SELECT`) query, rejects mutating/admin keywords and file/network functions, and executes inside an in-memory DuckDB connection with a query timeout and 1,000-row result cap.
- **Interactive Tables & Charts:** Displays results as a table, expands the generated SQL for verification, and automatically creates Plotly line, bar, or scatter charts with titles, axis labels, and text summaries.
- **Logging & Metrics Dashboard:** Records request timestamp, question, generated SQL, latency (ms), token usage, and status/error type to `logs/insightbot.log` (never dataset contents) and visualizes KPIs and latency over time on the **Metrics** page.
- **Dockerized & CI-Verified:** Runs as a non-root container via Docker Compose and validates every push/PR with `pytest`, `pip-audit`, and `docker build` in GitHub Actions.

## Architecture

```mermaid
flowchart LR
    U["User Browser (Streamlit UI)"] -->|"1. Upload .csv"| DL["data_loader.py (Validate and Profile)"]
    U -->|"2. Ask plain-English question"| LLM["llm.py (Gemini Function Calling: run_sql)"]
    DL -->|"Schema and 5 sample rows only"| LLM
    LLM -->|"Generated SQL"| EX["executor.py (SQL Allow-List and In-Memory DuckDB)"]
    DL -->|"Registered table: data"| EX
    EX -->|"Result DataFrame"| CH["charts.py (Plotly Chart and Summary)"]
    EX -->|"Result Table"| U
    CH -->|"Chart and Text Summary"| U
    EX -->|"Request telemetry (no data)"| LOG["logger.py (logs/insightbot.log)"]
    LOG -->|"KPIs and Latency Chart"| MET["Metrics Page"]
```

## Quick Start (Docker)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/salmanm-11/Insightbot-dockerized-ai-data-analyst.git
   cd Insightbot-dockerized-ai-data-analyst
   ```
   *(If your files live in the `insightbot/` subfolder, `cd` into it.)*

2. **Create your `.env` file from the template:**
   ```bash
   cp .env.example .env
   ```
   Open `.env` and set your `GEMINI_API_KEY`.

3. **Build and start the app:**
   ```bash
   docker compose up --build
   ```

4. **Open InsightBot in your browser:**
   Visit `http://localhost:8501`.

### Running Locally Without Docker (Optional)

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `GEMINI_API_KEY` | *(required)* | Google Gemini API key loaded from `.env` (never committed). |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model ID used for `run_sql` function calling. |
| `MAX_UPLOAD_MB` | `10` | Maximum allowed CSV upload size in megabytes. |
| `QUERY_TIMEOUT_SECONDS` | `10` | DuckDB execution timeout per query in seconds. |

## Security

- **API Key Handling:** Secrets are loaded from `.env` via `python-dotenv` (`src/config.py`) and never hard-coded in source files. Both `.gitignore` and `.dockerignore` exclude `.env`.
- **Minimal Data Exposure to LLM:** `build_schema_context()` in `src/llm.py` sends only column names, data types, and up to 5 sample rows—never the full CSV.
- **SQL Allow-List & Input Validation:** `validate_sql()` in `src/executor.py` strips comments and quoted strings with a character scanner and allows only a single `SELECT` (or `WITH ... SELECT`) query. It explicitly rejects `DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `CREATE`, `ATTACH`, `COPY`, `PRAGMA`, multiple statements, file/network functions (`read_csv`, `read_parquet`, `read_json`, `glob`, `http_get`, etc.), and direct `FROM 'file'` scans.
- **No `eval` or `exec`:** LLM output is never passed to Python's `eval()` or `exec()`.
- **Bounded In-Memory Execution:** Queries run in an ephemeral `:memory:` DuckDB connection with `threading.Timer` interruption (`QUERY_TIMEOUT_SECONDS`) and a `1,000`-row cap (`MAX_RESULT_ROWS`).
- **Non-Root Container:** The `Dockerfile` creates and runs as a dedicated non-root user (`appuser`) on `python:3.11-slim`.
- **Automated CI Vulnerability Scanning:** `.github/workflows/ci.yml` runs `pip-audit` on every push and pull request alongside `pytest` and `docker build`.

## Accessibility

InsightBot is built with native Streamlit components and `.streamlit/config.toml` settings to support keyboard and screen-reader usability:

- **Visible Labels:** All inputs (`Upload a CSV dataset`, `Ask a question about your data`) have explicit visible labels.
- **High-Contrast Light & Dark Themes:** `.streamlit/config.toml` configures accessible foreground/background/border contrast pairs and underlined links (`linkUnderline = true`).
- **Not Color-Only:** Alerts pair icons with headlines and text, line/scatter charts include markers, bar charts display direct numeric labels, and the Metrics table prints `"Success"` / `"Error"` text.
- **Chart Text Summaries & `alt` Attributes:** Every `st.dataframe` and `st.plotly_chart` includes a descriptive `alt=` string, and every chart displays a `**Chart summary:**` takeaway underneath.
- **Keyboard Navigation:** All navigation, file upload, form submission (`Enter`), and SQL expanders work via `Tab`, `Shift+Tab`, `Enter`, and `Space`.

## Tests & Evaluation

### Unit Tests (`pytest`)

The unit test suite mocks the Gemini API (`tests/test_llm.py`) so all tests run offline without an API key:

```bash
pytest -v
```

Test coverage includes:
- `tests/test_data_loader.py` — CSV validation (wrong type, oversized, empty, headers-only, invalid UTF-8) and profiling.
- `tests/test_executor.py` — Rejection of every blocked SQL statement (`DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `CREATE`, `ATTACH`, `COPY`, `PRAGMA`), chained statements, file/network functions, and valid `SELECT` execution/truncation.
- `tests/test_logger.py` — Request logging round-trip and metrics calculation.
- `tests/test_llm.py` — 5-row schema context cap, mocked `run_sql()` extraction, and rate-limit handling.

### End-to-End Accuracy Evaluation

`eval/` contains a 200-row synthetic sales dataset (`eval/sample.csv`) and 18 ground-truth questions (`eval/questions.json`). With a valid `GEMINI_API_KEY` set in `.env`, run:

```bash
python eval/run_eval.py
```

The script runs each question through `generate_sql()` and `execute_query()`, prints per-question pass/fail status, overall accuracy percentage, and details for any failures.

## Limitations

- **Single-Table CSV Scope:** Supports one uploaded CSV at a time (registered as `data`), capped at `10 MB` and `1,000` returned rows per query.
- **No Persistent Database or Auth:** Uploaded datasets live in browser session memory (`st.session_state`); only request telemetry (`logs/insightbot.log`) is persisted on disk.
- **LLM Dependency & Query Ambiguity:** Natural-language SQL accuracy depends on Gemini API availability, rate limits, and clear column names in the uploaded CSV.
- **Chart Heuristics:** Automatic Plotly charts cover time-series line charts, category-vs-number bar charts (top 20 categories), and two-variable scatter plots; multi-series or complex pivots render as tables.
