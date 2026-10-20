
# AI Data Analyst System — Project Plan

> **Document status:** This is the intended product specification and build plan, not a complete description of the current implementation. For implemented behavior and current setup instructions, see `README.md`. In particular, the current loader requires 30 rows and 4 meaningful columns, while its file-size and maximum-row limits differ from the proposal below; the current app also stores conversation history in local SQLite although persistence is not part of the MVP plan.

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
- Configurable file-size and row-count limits.
- Flexible column names and dataset schemas.
- Dataset preview, column summaries, inferred types, and validation warnings.
- Natural-language questions about the uploaded data.
- Filtering, counting, aggregation, grouping, and ranking using approved tools.
- Concise textual answers and result tables.
- Optional charts for suitable grouped results, after core functionality is reliable.
- Clarification prompts and actionable error messages.
- Session-scoped processing, with no persistent storage by default.

### Excluded from the MVP
- Editing, deleting, or writing back to the uploaded data or external systems.
- Sending messages, placing orders, issuing refunds, or changing business operations.
- Running arbitrary model-generated Python, SQL, shell commands, or expressions.
- Connecting directly to external business platforms or databases.
- Fetching external information to supplement the uploaded dataset.
- Forecasting, causal claims, or business recommendations that require evidence beyond the available data.
- Authentication, multi-user administration, long-term history, or database persistence unless separately approved.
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

### Initial Validation Policy
The initial MVP should use explicit, configurable limits. A practical starting configuration, subject to project requirements, is:
- CSV files only, using UTF-8 or a clearly handled UTF-8 variant.
- Maximum file size: 10 MB.
- Minimum 30 data rows.
- At least 4 usable columns.
- Maximum 10,000 data rows.
- Question length between 1 and 500 characters after trimming.

These are proposed implementation defaults, not universal requirements. They should be adjusted if the expected datasets or deployment environment require different limits.

A usable (meaningful) column must have a non-empty, unique header, at least 80% non-missing values, and at least 2 distinct non-missing values. A file must contain at least 4 such columns. This is the MVP's explicit threshold and should be covered by boundary tests. A file should not be rejected merely because it lacks fields that are common in another business domain.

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

1. The user uploads a dataset and enters a question.
2. The application validates the file, headers, row and column limits, data types, and question.
3. The interface shows a data preview and data-quality summary.
4. The application prepares bounded context containing the schema, inferred types, and only the relevant examples or metadata.
5. The language model selects one approved structured action and supplies its arguments.
6. Python validates the action, column names, operators, values, types, and limits.
7. If the question is ambiguous, the system asks for clarification and retains the original question.
8. If the request is unsupported or the action is invalid, the system explains the limitation or safely stops. A single controlled retry may be allowed for an invalid structured action.
9. The approved operation runs locally against the validated DataFrame.
10. The application formats the response from the actual result and displays a table and, if appropriate, a chart.
11. The result remains available for the current session. No cross-session persistence is assumed in the MVP.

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

### Proposed Stack
- **Python:** application logic and validation.
- **Streamlit:** user interface, upload, preview, input, status messages, tables, and charts.
- **Pandas:** dataset parsing, validation, filtering, grouping, and deterministic calculations.
- **LLM provider with structured tool calling:** question interpretation and selection of an approved action. Groq or another course-approved compatible provider may be used.
- **Pytest:** tests for validation, tool arguments, deterministic operations, and agent branching.
- **Plotly or Streamlit charts (optional):** visualizations after core result handling is stable.
- **SQLite (optional later):** persistence only if cross-session history is explicitly approved.

### Architecture

```text
User
 |
 v
Streamlit Interface
 |  Upload, preview, question, clarification, results
 v
Agent Orchestration
 |  LLM selects one constrained structured action
 v
Python Validation Layer
 |  Validate tool, columns, types, operators, values, limits
 v
Pandas Data Layer
 |  Deterministic, read-only operations on the uploaded dataset
 v
Result Formatter
 |  Answer derived from computed results + table/chart data
 v
Streamlit Interface
```

The interface owns interaction and presentation. The agent interprets intent but does not directly manipulate files or run code. The validation layer enforces the contract, and the data layer performs the calculations.

## 11. Privacy and Data Handling

- Process uploaded data in memory for the MVP where practical.
- Do not persist uploaded files or analysis history by default.
- Do not send the full dataset to the language model. Send only the schema and bounded, relevant context needed for tool selection.
- Avoid sending personal or commercially sensitive fields unless they are necessary for the requested analysis.
- Keep provider credentials in environment variables or an appropriate secret-management mechanism.
- Avoid logging raw dataset rows, credentials, or unnecessarily sensitive question content.
- Make it clear that data sent to an external LLM provider may be subject to that provider's processing terms; deployment must review provider and organizational requirements before use.
- Define file cleanup, session behavior, and any later retention policy explicitly.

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

## 13. Implementation Plan

### Phase 1 — Dataset Handling
- Implement configurable CSV limits and robust parsing.
- Validate headers, row counts, usable columns, and inferred types.
- Build synthetic test datasets with different schemas.
- Display a preview and data-quality summary.

### Phase 2 — Deterministic Analysis Tools
- Implement the approved read-only operations.
- Validate columns, operators, types, filters, and output limits.
- Test each operation independently against known results.

### Phase 3 — Agent Integration
- Connect the selected LLM provider using structured tool calling.
- Implement tool selection, clarification, unsupported requests, and bounded retry behavior.
- Handle missing configuration and provider failures.
- Ensure that the model never returns executable code for the application to run.

### Phase 4 — Interface and Results
- Build the Streamlit upload, preview, question, status, and results flow.
- Format answers from computed results.
- Add tables and then optional charts where useful.
- Explain the selected operation and filters to the user.

### Phase 5 — Verification
- Run all acceptance and safety tests.
- Test with several synthetic business datasets and different column names.
- Review privacy, logging, error messages, and session cleanup.
- Fix all release-blocking issues before adding enhancements.

## 14. Future Enhancements

Only after the MVP is stable and its acceptance criteria pass, consider:
- Additional file formats such as Excel.
- Larger datasets and measured performance improvements.
- Optional exports of results.
- Persistent analysis history with explicit retention and privacy controls.
- Schema-mapping assistance for complex or unclear columns.
- More approved analysis operations.
- Additional visualizations and configurable dashboards.
- Carefully scoped forecasting or recommendations with clearly stated assumptions and validation.
- Integrations with business platforms, only after defining authorization, security, and write-permission boundaries.

## 15. Definition of Success

AI Data Analyst System succeeds as an MVP when a business user can upload a supported commercial dataset, understand its basic structure, ask a question in natural language, and receive a clear answer backed by a reproducible calculation—without needing fixed column names, programming skills, or risking arbitrary code execution.

**Guiding rule:** Be flexible about the kind of business data, strict about validation and execution, and transparent about what the uploaded data can and cannot prove.
