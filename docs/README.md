# AI Data Analyst

A small Streamlit application for exploring CSV data with natural-language questions. Upload a CSV, ask a question, and get a result calculated with a bounded set of Pandas operations. The LLM routes the question to an approved tool; it does not generate or execute Python code.

> **Current implementation note:** This README covers setup and usage. `PROJECT_PLAN.md` summarizes the current workflow and roadmap. The loader requires at least 30 data rows and at least 4 meaningful columns. See [Current limitations and planned work](#current-limitations-and-planned-work) for remaining constraints.

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Architecture and project files](#architecture-and-project-files)
- [Requirements](#requirements)
- [Setup](#setup)
- [Run the app](#run-the-app)
- [Use the app](#use-the-app)
- [CSV data handling](#csv-data-handling)
- [Agent tools](#agent-tools)
- [Conversation and data storage](#conversation-and-data-storage)
- [Privacy and security notes](#privacy-and-security-notes)
- [Errors and troubleshooting](#errors-and-troubleshooting)
- [Testing](#testing)
- [Current limitations and planned work](#current-limitations-and-planned-work)

## Features

- Streamlit chat interface for questions about one uploaded CSV dataset.
- CSV preview, column schema summary, missing-cell and duplicate-row indicators.
- Automatic numeric and date type inference when values are sufficiently consistent.
- Natural-language routing to approved, read-only analysis tools.
- Input and tool-argument validation before Pandas operations run.
- Clarification and unsupported-request responses.
- Result tables and Plotly bar charts for suitable grouped results.
- Downloadable Excel reports for conversations, including answers, result tables, and charts for supported grouped results.
- SQLite-backed conversation history with create, select, and delete controls.

## How it works

```text
User uploads CSV and asks a question
                  |
                  v
Streamlit validates/loads the CSV and keeps the DataFrame in session memory
                  |
                  v
Agent validates the question and builds bounded dataset context
                  |
                  v
LLM chooses one approved tool and returns structured arguments
                  |
                  v
Python validates the tool and arguments against the DataFrame
                  |
                  v
Approved Pandas tool computes the result locally
                  |
                  v
App formats the answer, displays a table/chart, and saves chat messages
```

The LLM is the decision-making component, not the whole agent. The agent orchestration validates the model's proposed tool call, executes an approved operation, and formats a response based on the actual result. The model is instructed not to calculate numbers or produce executable code.

For a step-by-step visual walkthrough, open the [interactive end-to-end workflow](PROJECT_WORKFLOW.html).

## Architecture and project files

| File | Responsibility |
|---|---|
| `src/app/app.py` | Streamlit page, CSV upload, dataset overview, chat display, clarification flow, and chat management. |
| `src/agents/` | Agent orchestration and the Groq-compatible LLM client. |
| `src/tools/` | Approved analysis operations, tool-call parsing, validation, and CSV loading. |
| `src/memory/` | SQLite persistence for conversations and messages. |
| `src/prompts/` | System instructions and compact prompt context, including schema and recent conversation. |
| `src/common/` | Shared helpers and application-specific exceptions. |
| `src/app/chart_renderer.py` | Renders Plotly charts for supported grouped analysis results. |
| `src/evaluation/run_evaluation.py` | Runs the evaluation dataset/questions and writes Excel reports. |
| `src/config.py` | Model name and provider base URL. |
| `config/` | Local `.env`, its example template, and retained Streamlit settings. |
| `data/evaluation/` | Evaluation questions and dataset; generated Excel reports are in `results/`. |
| `data/instance/chat_history.sqlite3` | Local database for chat records, created at runtime when absent. |
| `requirements.txt` | Python package dependencies. |

## Requirements

- Windows, macOS, or Linux.
- Python 3.10 or later is recommended.
- A Groq API key for live analysis.
- Internet access for calls to the Groq API.

Python packages are listed in `requirements.txt`:

- Streamlit — user interface.
- Pandas and NumPy — CSV and analysis operations.
- Plotly — grouped result charts.
- OpenAI Python SDK — OpenAI-compatible API client used to connect to Groq.
- python-dotenv — loads the local `.env` configuration.

SQLite and other modules such as `json`, `hashlib`, and `pathlib` come with Python and do not need separate installation.

## Setup

Open PowerShell in the project directory:

```powershell
cd "C:\path\to\AI Data Analyst System"
```

Replace the example path with the location of the project folder on your computer.

Create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use the environment's Python executable directly in the following commands instead of changing the system execution policy.

Install dependencies:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Configure the Groq API key

Create or edit `config/.env`. Add your own key locally:

```dotenv
GROQ_API_KEY=your_groq_api_key_here
```

Do not paste a real key into this README, source files, screenshots, or version control. Keep `config/.env` out of any public repository. The app reads the key when it first needs to call the provider.

The current model and API base URL are set in `src/config.py`:

```python
model_name = "openai/gpt-oss-120b"
base_url = "https://api.groq.com/openai/v1"
```

The configured model must support tool calling through the provider's OpenAI-compatible API.

## Run the app

From the project root with the virtual environment active:

```powershell
streamlit run src/app/app.py --server.maxUploadSize=100 --theme.base=dark --theme.primaryColor=#F97316 --theme.backgroundColor=#0B1220 --theme.secondaryBackgroundColor=#111C30 --theme.textColor=#F8FAFC
```

Or call Streamlit through the virtual environment explicitly:

```powershell
.\.venv\Scripts\python.exe -m streamlit run src/app/app.py --server.maxUploadSize=100 --theme.base=dark --theme.primaryColor=#F97316 --theme.backgroundColor=#0B1220 --theme.secondaryBackgroundColor=#111C30 --theme.textColor=#F8FAFC
```

The original Streamlit settings are retained in `config/config.toml`; Streamlit only auto-loads `.streamlit/config.toml` beside the app or working directory, so the launch commands pass those settings explicitly. Streamlit prints a local URL (usually `http://localhost:8501`). Open it in a browser. Stop the local server with `Ctrl+C` in the terminal where it is running.

## Use the app

1. Open the app in your browser.
2. Upload one CSV file using **Choose a CSV file**.
3. Review the data preview, schema, and data-quality summary.
4. Enter a question in the chat box, for example:
   - `How many rows are in this file?`
   - `What is the average of Revenue?`
   - `Show the top 5 Products by total Sales.`
   - `Show records where Status is Delivered.`
5. If the question is ambiguous, choose one of the suggested clarifications or type a short clarification. A separately phrased question is treated as a new request rather than being attached to the pending clarification.
6. Review the answer and supporting table. Grouped results may also include a chart.

Column names in questions should correspond to columns in the uploaded file. Numeric operations require a column that has been parsed as numeric.

## Conversation report export

When a conversation has at least one user message followed by an assistant response, the app offers **Download chat report (Excel)**. The workbook contains the dataset name, each question and response, and available result tables. Grouped results may also include a chart. The report is built in memory and downloaded as `chat_report.xlsx`; it does not replace or alter the saved conversation.

## CSV data handling

The current loader accepts CSV files with flexible column names; it does not require the example order schema in `PROJECT_PLAN.md`.

### Current validation behavior

- Maximum upload size: **100 MB** in Streamlit's uploader; the data loader independently rejects files larger than **100 MiB**.
- Minimum rows: **30 data rows**. Files with fewer rows are rejected before analysis.
- Minimum columns: **4 meaningful columns**. A column counts as meaningful when it has a non-blank, unique header, at least 80% non-missing values, and at least 2 distinct non-missing values.
- Columns that do not meet the meaningful-column rule are reported in a warning and do not count toward the minimum.
- Empty files, unreadable CSVs, malformed CSV structures, unsupported encodings, blank headers, duplicate headers, or files with no columns are rejected.
- More than **40% missing cells overall** causes the file to be rejected.
- There is no maximum row-count limit.
- A column with more than **40% missing values** produces a warning.
- Common missing-value strings such as `N/A`, `null`, `None`, and `-` are recognized.
- Text columns are converted to numeric or datetime when at least **95%** of non-missing values parse successfully.
- Type conversions are reported in the interface.
- Duplicate rows are counted and reported; they are not automatically deleted.

The parser handles UTF-8 CSV input, including the byte-order mark commonly added by spreadsheet software. It does not silently remove invalid rows. For reliable analysis, use a header row, descriptive column names, consistent types, and as few missing values as practical.

## Agent tools

The LLM is constrained to choose one tool. Python validates its arguments and executes the operation locally; generated Python, SQL, or shell commands are not run.

| Tool | What it does |
|---|---|
| `count_rows` | Counts rows, optionally after filters. |
| `filter_rows` | Returns matching rows and a preview of at most 100 rows. |
| `aggregate` | Calculates `sum`, `mean`, `min`, `max`, `median`, `count`, or `nunique` for a column. |
| `group_aggregate` | Calculates an aggregate for each group and sorts the result. |
| `top_n` | Ranks groups by an aggregate, with a maximum of 50 groups. |
| `ask_clarification` | Requests a missing detail and provides 2–4 options. |
| `unsupported_request` | Explains why a request cannot be answered with the dataset or approved tools. |

Supported filters include equality/inequality, numeric or date comparisons, `in`, text `contains`, and `between`. The application limits a question to 500 characters, a request to 10 filter conditions, and displayed rows to 100.

## Conversation and data storage

The app uses two kinds of state:

1. **Uploaded dataset:** The CSV is parsed into a Pandas DataFrame and held in Streamlit session state for analysis. The app records the filename and a SHA-256 fingerprint in the chat metadata so the conversation can be associated with the same upload. The original CSV file contents are not written to the SQLite chat database.
2. **Conversation history:** `src/memory/chat_store.py` creates `data/instance/chat_history.sqlite3` and saves conversation metadata and messages. User questions, assistant responses, clarification options/answers, result tables, and analysis details may be persisted in this database. The sidebar lists saved chats and lets the user delete the selected chat.

After the Streamlit session ends, a previous conversation can still be viewed from SQLite, but its dataset is not stored there. Upload the associated CSV again to continue analyzing that conversation. Deleting a chat through the app also deletes its messages.

To inspect the local database, open `data/instance/chat_history.sqlite3` with a SQLite browser such as DB Browser for SQLite. The main tables are `conversations` and `messages`.

## Privacy and security notes

- The CSV is processed locally for validation and calculations.
- The full CSV is not included in the LLM prompt. The prompt contains the question, schema metadata, and up to three non-missing sample values per column. Recent chat context is bounded to three completed turns and may include short result previews.
- Because sample values and questions are sent to Groq for tool selection, avoid uploading sensitive or regulated data unless you have approval to use the provider for that data.
- API keys belong in `config/.env`, not in source code or README content.
- Chat history is stored locally without encryption by this application. Protect the computer and database file accordingly.
- The app is read-only with respect to the uploaded data and has no order-system integration.
- Tool arguments are validated before execution; the LLM does not have arbitrary code-execution permissions.

## Errors and troubleshooting

Unsupported-request explanations follow the user's language. If the model returns an explanation in another language, the app substitutes a localized fallback.

| Problem | What to check |
|---|---|
| `GROQ_API_KEY is missing` | Confirm `config/.env` contains `GROQ_API_KEY=...`. Restart the Streamlit app after changing the environment configuration. |
| Groq rejects authentication | Confirm the key is current and copied correctly. Do not share it in support messages or screenshots. |
| Rate limit or quota message | The interface shows a temporary, user-friendly message; technical details are logged in the developer's terminal. Check the Groq account's usage and try again when capacity is available. |
| Tool-calling/model request error | Verify the model in `src/config.py` is available to the account and supports tool calling. |
| CSV encoding error | Re-save/export the file as UTF-8 CSV. |
| Malformed CSV error | Check quoting, separators, and that the file is a valid CSV with a header row. |
| File rejected for missing data | Review blank cells and columns; the current loader rejects files with more than 40% missing cells overall. |
| Numeric operation rejected | Check that the requested column contains consistent numeric values. The loader only converts a text column when at least 95% of its non-missing values parse as numeric. |
| Old chat cannot analyze | Re-upload the CSV associated with that chat. The database stores chat history and a dataset fingerprint, not the original CSV. |
| Port 8501 is in use | Stop the other Streamlit process or start this app on another port, for example `streamlit run src/app/app.py --server.port=8502`. |

## Testing

Tests are in `tests/` and use Python's built-in `unittest` runner:

```powershell
python -m unittest discover -s tests -v
```

Run the evaluation against the included dataset with:

```powershell
python -m src.evaluation.run_evaluation
```

Evaluation questions and data are in `data/evaluation/`. Each run writes an Excel workbook, detailed per-question JSON results, and a JSON summary report to `data/evaluation/results/`. Use `--results-json` and `--report-json` to choose custom JSON output paths. The evaluation requires a configured Groq API key and makes model requests.

## Current limitations and planned work

- The loader accepts a broad range of CSV schemas; it does not require or semantically map fields such as `Sales`, `Product`, or `Status`. Ask about the actual column names shown in the preview.
- The project has no pinned dependency versions.
- The SQLite database is local persistence, not a hosted or multi-user database.
- Results are limited to supported operations and the data present in the uploaded CSV. The app does not predict outcomes, retrieve external facts, or modify business records.

The row and meaningful-column minimums are implemented, and the project has automated unit and Streamlit interface tests. Remaining product decisions include whether to change the file-size and maximum-row limits, and whether local SQLite chat persistence belongs in the MVP, before extending the agent's tool set.

## Documentation

- [Streamlit documentation](https://docs.streamlit.io/)
- [Pandas documentation](https://pandas.pydata.org/docs/)
- [Groq tool-use documentation](https://console.groq.com/docs/tool-use)
- [OpenAI Python SDK](https://github.com/openai/openai-python)
- [Plotly Python documentation](https://plotly.com/python/)
- [Python `sqlite3` documentation](https://docs.python.org/3/library/sqlite3.html)
