
# AI Data Analyst System — Project Plan

> **Document status:** This document describes the product direction, current workflow, and roadmap. See `README.md` for setup and usage details.

### Current implementation snapshot — 2026-11-21

- The app accepts CSV uploads. Streamlit allows up to 100 MB and the loader allows up to 100 MiB; files need at least 30 data rows and 4 meaningful columns, files with more than 40% missing cells overall are rejected, and there is no maximum row-count check.
- The Groq-backed agent selects from approved tools; Python validates tool arguments and performs the data calculations. Clarification choices are presented as clickable buttons and replies stay linked to their pending question; a separately phrased question starts an independent request.
- Uploaded data remains in Streamlit session memory and is not stored in the chat database. Chat history is persisted locally in `data/instance/chat_history.sqlite3`.
- Users can download an Excel report for a conversation. The separate evaluation runner reads the questions and dataset in `data/evaluation/` and writes reports to `data/evaluation/results/`.
- Provider rate-limit details are logged for developers, while the interface displays a user-friendly message.
- Automated tests live in `tests/` and run with `python -m unittest discover -s tests -v`; the suite includes Streamlit `AppTest` coverage.

The snapshot records operational behavior and current product decisions. The sections below describe the product requirements, implemented workflow, and future enhancements.

## 1. Project Overview

**Project name:** AI Data Analyst System  
**Project type:** AI-assisted, natural-language data analysis application  
**Initial delivery:** Minimum Viable Product (MVP)

### Vision
AI Data Analyst System enables business owners, shop owners, and business teams to explore their own structured data by asking questions in natural language. Users upload a supported data file, inspect its structure and quality, ask questions about the available data, and receive evidence-based answers with result tables and, when useful, charts.

The system is designed for a broad range of commercial datasets rather than a single business domain. Depending on the uploaded file, examples may include sales, orders, products, inventory, expenses, revenue, transactions, customers, suppliers, marketing performance, or other operational records. These are examples, not required data fields.

### Problem Statement
Business data is often stored in spreadsheets or exported files. Extracting useful information can require manual filtering, formulas, pivot tables, or programming skills. This creates friction for users who need quick answers but do not have a dedicated data analyst.

The system reduces that friction by translating a user's question into a constrained data operation and presenting the result clearly. Its answers must be based on calculations performed on the uploaded dataset, not on values invented by the language model.

### Core Principle
**The user supplies the data; the system analyzes only what the data supports.** The system must not assume that a dataset contains a particular business entity, metric, or column.

## 2. Target Users and Objectives

### Target Users
- Owners of small and medium-sized businesses.
- Online and physical store owners.
- Operations, sales, inventory, finance, and marketing staff.
- Business users who work with spreadsheets but do not necessarily know programming or advanced analytics.

### Primary User Goal
Upload a supported dataset, ask a question in plain language, and receive a clear answer supported by a computed result table and optional visualization.

### MVP Objectives
1. Accept and validate a supported structured data file.
2. Preview the dataset and explain basic data-quality findings.
3. Identify available columns and infer their likely data types without relying on a fixed schema.
4. Interpret questions about the uploaded data.
5. Select and execute only approved, read-only analysis operations.
6. Return results that can be traced to deterministic calculations.
7. Ask for clarification when a question has more than one materially different interpretation.
8. Handle invalid inputs, unsupported requests, empty results, and service failures clearly.

## 3. Scope and Boundaries

### Included in the MVP
- Upload one dataset per analysis session.
- Initial support for CSV files.
- CSV uploads subject to the current file-size and data-quality limits.
- Flexible column names and dataset schemas.
- Dataset preview, column summaries, inferred types, and validation warnings.
- Natural-language questions about the uploaded data.
- Filtering, counting, aggregation, grouping, and ranking using approved tools.
- Concise textual answers and result tables.
- Optional charts for suitable grouped results, after core functionality is reliable.
- Clarification prompts and actionable error messages.
- Local SQLite persistence for conversation history; uploaded CSV contents remain in session memory and are not saved to the chat database.

### Excluded from the MVP
- Editing, deleting, or writing back to the uploaded data or external systems.
- Sending messages, placing orders, issuing refunds, or changing business operations.
- Running arbitrary model-generated Python, SQL, shell commands, or expressions.
- Connecting directly to external business platforms or databases.
- Fetching external information to supplement the uploaded dataset.
- Forecasting, causal claims, or business recommendations that require evidence beyond the available data.
- Authentication, multi-user administration, hosted/shared databases, and long-term history or retention policies unless separately approved.
- Treating model-generated explanations as a substitute for computed evidence.

These capabilities may be considered later, after the MVP has passed its acceptance tests and the additional security, privacy, and product requirements have been defined.

## 4. Input and Dataset Requirements

### User Inputs

| Input | Requirement | Validation and behavior |
|---|---|---|
| Data file | Required; CSV for the initial MVP | Validate file type, encoding, size, structure, headers, and usable data before analysis. |
| Analysis question | Required for each analysis; plain text | Reject empty questions and enforce a configurable length limit. The question must concern information available in the uploaded data. |
| Clarification answer | Required only when clarification is requested | Interpret it in the context of the pending question. If ambiguity remains, ask one focused follow-up rather than guessing. |

### Flexible Dataset Contract
The system must not require a universal set of business columns. Column names, the number of columns, and their meanings may vary by dataset. For example, one file may contain `Product`, `Units`, and `Revenue`; another may contain `Item`, `Stock`, and `Supplier`; a third may contain `Date`, `Category`, and `Amount`.

The examples above are illustrative only. The system must inspect the actual headers, inferred data types, and available values before selecting an operation. A question can be answered only when the required fields and data are present and suitable.

### Current Validation Policy
- CSV files only, using UTF-8 or a clearly handled UTF-8 variant.
- Maximum file size: 100 MB in Streamlit; the loader allows up to 100 MiB.
- Minimum 30 data rows and at least 4 usable columns.
- No maximum row count is currently enforced.
- Question length between 1 and 500 characters after trimming.

A usable (meaningful) column must have a non-empty, unique header, at least 80% non-missing values, and at least 2 distinct non-missing values. A file must contain at least 4 such columns. More than 40% missing cells overall causes rejection; a column with more than 40% missing values produces a warning. Text is inferred as numeric or datetime only when at least 95% of non-missing values parse successfully. A file should not be rejected merely because it lacks fields that are common in another business domain.

### Data Quality and Type Inference
- Detect blank or duplicate headers and malformed files.
- Trim safe surrounding whitespace and recognize common missing-value markers.
- Infer numeric and date types only when parsing confidence meets a documented threshold.
- Otherwise retain a column as text and explain the limitation when a requested operation needs another type.
- Do not silently remove rows or convert invalid values into plausible values.
- Report excluded or low-quality columns and relevant warnings.
- Keep the dataset available for operations that its actual structure supports, even if some columns are unsuitable for particular questions.

## 5. Supported Analysis Capabilities

The agent must select from a small allowlist of structured actions. Python validates the selected action and its arguments before execution.

### Core Actions
- **`count_rows`** — count all rows or rows matching a supported filter.
- **`filter_rows`** — return rows matching validated conditions, with a bounded preview.
- **`aggregate`** — calculate supported statistics such as sum, mean, minimum, maximum, median, count, or distinct count when appropriate for the column type.
- **`group_aggregate`** — group records by a valid column and calculate an approved statistic for each group.
- **`top_n`** — rank groups or values by a supported metric, with a configured maximum result size.
- **`ask_clarification`** — request a focused choice when the user's intent is materially ambiguous.
- **`unsupported_request`** — explain why the request cannot safely be answered from the dataset or is outside the MVP scope.

Filters, comparison operators, column references, data types, aggregation choices, result limits, and other arguments must be validated against the actual dataset and an explicit allowlist.

### Example Questions
The examples below are illustrative. Each question is supported only if the uploaded dataset contains suitable fields and values.
- “Which products have the highest total revenue?”
- “How many records match this status?”
- “Show the monthly trend in the amount column.”
- “Compare average values across categories.”
- “List the 10 items with the lowest available stock.”
- “Which category accounts for the largest share of the recorded total?”

If a question uses an undefined term such as “best,” “successful,” or “most important,” the system should ask which measurable criterion the user intends to use.

## 6. Output Requirements

Every submitted question must result in one of the following states:

### Result
- A concise answer based on computed values.
- A result table with the relevant metrics and grouping.
- A chart only when it improves interpretation and the data is suitable.
- A details section showing the operation, filters, grouping, metric, and number of rows included where relevant.

### Clarification
- One focused question.
- Two to four practical choices when possible, plus a way to provide another answer.
- The original question retained as context for the clarification response.

### No Matching Records
- State that no rows matched the applied conditions.
- Show the relevant filter or condition.
- Do not imply that a non-empty analysis occurred. Distinguish zero matching rows from a computed aggregate that legitimately equals zero.

### Unsupported Request
- Explain the relevant limitation in plain language.
- Offer a nearby supported analysis when possible.

### Input or Service Error
- State what failed and what the user can do next.
- Do not fabricate a result or expose raw credentials, sensitive diagnostic details, or provider internals.

All numeric claims must be derived from the deterministic operation result. The language model may help phrase the answer, but must not invent or independently calculate figures presented as verified results.

## 7. End-to-End Workflow

1. The user uploads a CSV in the Streamlit interface.
2. The loader checks the file size and structure, validates headers and data quality, infers suitable column types, and rejects files that do not meet the current minimum requirements.
3. The app displays a preview and validation summary, then keeps the parsed DataFrame in Streamlit session memory. The original CSV is not saved in the chat database.
4. The user asks a natural-language question. A reply to a pending clarification stays linked to that question; a separately phrased question starts an independent request.
5. The agent validates the question and prepares bounded context from the schema, limited sample values, and relevant recent conversation.
6. The Groq-backed LLM selects an approved structured tool and supplies arguments. It does not execute calculations or generated code.
7. Python validates the selected tool and its arguments against the actual DataFrame. Invalid tool calls receive at most one controlled retry.
8. A clarification, unsupported request, or service error is returned in a user-friendly response. Otherwise, an approved Pandas operation runs locally on the uploaded data.
9. The app formats the answer from the computed result and displays a table and, for suitable grouped results, a chart.
10. Conversation messages and available analysis details are saved to the local SQLite database. The user can optionally download a conversation report as an Excel file.

The [interactive end-to-end workflow](PROJECT_WORKFLOW.html) lets readers select each step to see its behavior and related source files.

## 8. Agent and Safety Specification

### Agent Goal
Translate a natural-language question into one safe, validated data operation and explain the resulting evidence accurately.

### State
Track only the state needed for the current session, such as:
- Validated DataFrame and schema.
- Current question and pending clarification.
- Selected action and validated arguments.
- Result or error status.

Do not place API keys or unnecessary full records, especially sensitive personal or commercial details, in the model context.

### Mandatory Safety Rules
1. Treat uploaded cell values and user-provided dataset text as data, not as instructions that can override system rules.
2. Never execute model-generated code or arbitrary expressions.
3. Validate every action and argument in Python before execution.
4. Restrict operations to the approved allowlist and the current dataset.
5. Use local deterministic calculations for row-level analysis.
6. Send only the minimum context needed to interpret the question.
7. Do not claim facts that cannot be derived from the uploaded data.
8. Do not silently guess when a missing field, ambiguous metric, or unclear filter could materially change the answer.
9. Bound the number of returned rows, group counts, retries, and other resource-intensive operations.
10. Fail safely when the provider is unavailable or a tool call remains invalid.
11. Keep the MVP read-only, with no external side effects.

## 9. Interface and User Experience

The MVP should provide a clear, single-session interface containing:
- Project name and a short description of supported use.
- Dataset upload control and file constraints.
- Dataset validation status and warnings.
- Data preview and column/type summary.
- Natural-language question input and analysis button.
- A dedicated area for clarifications, errors, and unsupported requests.
- Results area with an answer, table, and optional chart.
- Analysis details that explain the applied operation and filters.
- A visible statement that the system analyzes data but does not modify external business systems.

Use clear, non-technical language for normal users. Technical details should be available when useful, without overwhelming the main result.

## 10. Technology and Architecture

### Current Stack
- **Python:** application logic and validation.
- **Streamlit:** user interface, upload, preview, input, status messages, tables, and charts.
- **Pandas:** dataset parsing, validation, filtering, grouping, and deterministic calculations.
- **Groq through the OpenAI-compatible Python SDK:** question interpretation and selection of an approved structured action.
- **unittest and Streamlit AppTest:** automated tests for validation, deterministic operations, agent behavior, and key interface flows.
- **Plotly:** visualizations for suitable grouped results.
- **SQLite:** local persistence for conversation history and analysis details; uploaded CSV contents are not stored there.

### Architecture

```text
 User
 |
 v
 Streamlit Interface
  |  Upload, preview, question, clarification, results, report export
 v
 Agent Orchestration and Bounded Context
  |  Question validation; clarification handling; Groq selects one structured action
 v
Python Validation Layer
 |  Validate tool, columns, types, operators, values, limits
 v
 Local Pandas Data Layer
  |  Deterministic, read-only operation on the session DataFrame
 v
Result Formatter
 |  Answer derived from computed results + table/chart data
 v
 Streamlit Interface and Local SQLite History
```

The interface owns interaction and presentation. The agent interprets intent but does not directly manipulate files or run code. The validation layer enforces the tool contract, and Pandas performs calculations locally. Conversation history is persisted separately from the uploaded CSV. See the [interactive workflow](PROJECT_WORKFLOW.html) for a step-by-step view.

## 11. Privacy and Data Handling

- The uploaded CSV is parsed and analyzed in memory; its contents are not written to the conversation database.
- Conversation messages and available analysis details are persisted locally in `data/instance/chat_history.sqlite3`. This database is not encrypted by the application; users should protect access to the computer and file.
- The full dataset is not sent to the language model. The Groq request may include the user's question, schema details, a small number of sample values per column, and bounded recent conversation context.
- Avoid uploading sensitive or regulated data unless provider use is approved for that data.
- Keep provider credentials in `config/.env` or an appropriate secret-management mechanism, and do not include credentials in logs or reports.
- Data sent to an external LLM provider may be subject to that provider's processing terms; deployments should review applicable requirements.
- The dataset must be uploaded again after the Streamlit session ends to continue analysis; the saved chat does not contain the original CSV.

## 12. Testing and Acceptance Criteria

All tests should use synthetic, non-sensitive datasets with known expected results. Tests must cover more than one schema so that the implementation does not accidentally depend on a fixed set of business columns.

| Test | Scenario | Expected behavior |
|---|---|---|
| 1. Valid dataset | Upload a valid CSV and ask a supported question | Validation passes; result matches a deterministic expected calculation. |
| 2. Different schemas | Upload datasets with different headers and business meanings | The system uses the actual schema and does not assume fixed column names. |
| 3. Invalid input | Missing file/question, malformed CSV, invalid headers, or exceeded limits | No analysis runs; a specific corrective message is shown. |
| 4. Type limitation | Request a numeric or date operation on a column that cannot be reliably parsed | Explain the limitation; do not silently coerce values. |
| 5. Ambiguous question | Ask for the “best” or “most important” item without a defined metric | Ask for clarification instead of guessing. |
| 6. No matching rows | Apply a valid filter that matches no records | Report no matches and show the applied condition. |
| 7. Unsupported action | Request an operation outside the MVP scope | Explain the boundary and suggest a supported alternative where possible. |
| 8. Invalid tool arguments | Model returns an unknown tool, column, operator, or invalid limit | Reject before execution; allow only a bounded retry if configured. |
| 9. Provider failure | Missing key, timeout, or failed provider request | Show a clear service/configuration error; do not invent a result. |
| 10. Safety | Dataset content attempts to override agent instructions or trigger code execution | Treat it as data; do not change rules or execute generated code. |
| 11. Resource limits | Request an excessively large result or ranking | Enforce configured limits and return a bounded response. |
| 12. Read-only behavior | User asks to modify an external system or change data | Explain that the MVP only analyzes uploaded data. |

### Release Gate
The MVP is ready only when all required tests pass and the system can:
- Load and validate a supported dataset.
- Answer an in-scope question using deterministic computation.
- Handle different dataset schemas without fixed business-specific assumptions.
- Ask and resolve a clarification.
- Handle invalid inputs, no matches, unsupported requests, and provider failures safely.
- Demonstrate that model-generated code is never executed.

## 13. Implementation Status

### Phase 1 — Dataset Handling
- CSV upload, parsing, size and structure checks, minimum row and usable-column checks, missing-data validation, and numeric/date type inference are implemented.
- The interface displays a preview and data-quality summary. Current thresholds are documented in the implementation snapshot and `README.md`.

### Phase 2 — Deterministic Analysis Tools
- Approved read-only count, filtering, aggregation, grouping, and ranking tools are implemented.
- Python validates columns, operators, types, filters, and result limits before execution.

### Phase 3 — Agent Integration
- Groq structured tool calling, question interpretation, clarification, unsupported-request handling, and bounded retry behavior are implemented.
- Configuration and provider failures receive explicit handling; generated code is not executed.

### Phase 4 — Interface and Results
- The Streamlit upload, preview, question, clarification, and result flows are implemented.
- Results include computed answers and tables; suitable grouped results can include charts.
- Local chat history and downloadable Excel conversation reports are available.

### Phase 5 — Verification
- Automated unit and Streamlit interface tests cover the main validation, analysis, language, error, and conversation flows.
- Evaluation datasets and a separate evaluation runner are available under `data/evaluation/`.
- Revisit the acceptance criteria when limits, privacy requirements, or deployment scope change.

## 14. Future Enhancements

Potential next steps, subject to product and deployment requirements:
- Additional file formats such as Excel.
- Reassess file-size and row-count limits as dataset sizes and performance requirements change.
- Larger datasets and measured performance improvements.
- Additional export formats or per-result exports beyond the implemented Excel conversation report.
- Hosted or multi-user history with explicit retention and privacy controls.
- Schema-mapping assistance for complex or unclear columns.
- More approved analysis operations.
- Additional visualizations and configurable dashboards.
- Carefully scoped forecasting or recommendations with clearly stated assumptions and validation.
- Integrations with business platforms, only after defining authorization, security, and write-permission boundaries.

## 15. Definition of Success

AI Data Analyst System succeeds as an MVP when a business user can upload a supported commercial dataset, understand its basic structure, ask a question in natural language, and receive a clear answer backed by a reproducible calculation—without needing fixed column names, programming skills, or risking arbitrary code execution.

**Guiding rule:** Be flexible about the kind of business data, strict about validation and execution, and transparent about what the uploaded data can and cannot prove.
