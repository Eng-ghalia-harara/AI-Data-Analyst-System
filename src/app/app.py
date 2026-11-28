
from email.mime import message
import hashlib
import io
import time
import pandas as pd
import streamlit as st
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from src.agents.agent import analyze_question
from src.app.clarification import (
    prepare_question_with_clarification,
    without_pending_clarification,
)
from src.common.helpers import format_dataframe_for_display, json_safe
from src.memory.chat_store import( init_chat_db,create_chat,list_chats,
    get_chat,bind_chat_dataset, save_chat_message,load_chat_messages,
    update_clarification_answer,delete_chat,  )
from src.tools.data_loader import load_csv, build_schema, quality_summary
from src.app.chart_renderer import render_analysis_chart

st.set_page_config(
    page_title="AI Data Analyst System",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------- Chat management ----------------

def ensure_active_chat():
    """Restore an existing chat or create the first conversation."""
    active_id = st.session_state.get("active_chat_id")

    # Keep an explicit no-chat state after the last conversation is deleted.
    if "active_chat_id" in st.session_state and active_id is None:
        return

    # Keep the selected conversation if it still exists.
    if active_id and get_chat(active_id):
        return

    # Otherwise, open the most recently updated conversation.
    chats = list_chats()

    if chats:
        st.session_state["active_chat_id"] = chats[0]["id"]
    else:
        st.session_state["active_chat_id"] = create_chat()


def render_chat_sidebar():
    """Display the new-chat button and saved conversations."""
    with st.sidebar:
        st.subheader("💬 Previous chats")

        # Create an independent conversation.
        if st.button(
            "＋ New chat",
            key="new_chat_button",
            use_container_width=True,
            type="primary",
        ):
            st.session_state["active_chat_id"] = create_chat()
            st.session_state["clarification_context"] = None
            st.session_state.pop(
                "pending_clarification_answer", None
            )
            st.rerun()

        st.divider()

        # Display saved conversations.
        chats = list_chats()
        active_id = st.session_state.get("active_chat_id")

        for chat in chats:
            title = chat.get("title") or "New chat"

            if chat["id"] == active_id:
                title = f"📍 {title}"

            if st.button(
                title[:45],
                key=f"open_chat_{chat['id']}",
                use_container_width=True,
            ):
                st.session_state["active_chat_id"] = chat["id"]
                st.session_state["clarification_context"] = None
                st.session_state.pop(
                    "pending_clarification_answer", None
                )
                st.rerun()

        st.divider()

        # Delete only the currently selected conversation.
        if active_id and st.button(
            "🗑 Delete current chat",
            key="delete_current_chat",
            use_container_width=True,
        ):
            delete_chat(active_id)
            remaining_chats = list_chats()
            st.session_state["active_chat_id"] = (
                remaining_chats[0]["id"] if remaining_chats else None
            )
            st.session_state["clarification_context"] = None
            st.session_state.pop(
                "pending_clarification_answer", None
            )
            st.rerun()

# Initialize the database and restore the active conversation.
init_chat_db()
ensure_active_chat()
render_chat_sidebar()


STYLES = """
<style>
    /* Main application background */
    .stApp {
        background: #0B1220;
        color: #F8FAFC;
    }

    .block-container {
        max-width: 1120px;
        padding-top: 2.5rem;
        padding-bottom: 3rem;
    }

    /* Main title */
    .main-title {
        color: #F97316 !important;
        font-size: clamp(2rem, 4vw, 3.2rem);
        font-weight: 850;
        letter-spacing: -1.5px;
        line-height: 1.15;
        margin: 0.5rem 0 0.75rem 0;
    }

    .eyebrow {
        color: #FB923C;
        text-transform: uppercase;
        font-size: 0.75rem;
        font-weight: 800;
        letter-spacing: 3px;
    }

    .hero-description {
        color: #CBD5E1;
        font-family: "Bookman Old Style", "Palatino Linotype", "Book Antiqua", serif;
        font-size: 1.05rem;
        font-style: italic;
        line-height: 1.8;
        max-width: 720px;
        margin-bottom: 1.5rem;
    }

    /* Cards */
    .upload-card {
        background: linear-gradient(145deg, #111C30, #10192A);
        border: 1px solid #334155;
        border-radius: 18px;
        padding: 1.5rem;
        margin: 1rem 0;
    }

    .section-title {
        color: #F8FAFC;
        font-size: 1.15rem;
        font-weight: 750;
        margin-bottom: 0.4rem;
    }

    .muted {
        color: #94A3B8;
        font-size: 0.88rem;
    }

    /* File uploader */
    [data-testid="stFileUploaderDropzone"] {
        background: #0B1220;
        border: 1.5px dashed #475569;
        border-radius: 14px;
        padding: 1.25rem;
    }

    [data-testid="stFileUploaderDropzone"]:hover {
        border-color: #F97316;
    }

    [data-testid="stFileUploaderDropzone"] button {
        background: #F97316;
        color: #0B1220;
        border: none;
        border-radius: 8px;
        font-weight: 750;
    }

    [data-testid="stFileUploaderDropzone"] button:hover {
        background: #FB923C;
        color: #0B1220;
    }

    /* General buttons */
    .stButton > button {
        border-radius: 9px;
        font-weight: 700;
        min-height: 2.6rem;
    }

    /* Metric and dataframe styling */
    [data-testid="stMetric"] {
        background: #111C30;
        border: 1px solid #26364D;
        border-radius: 12px;
        padding: 1rem;
    }

    [data-testid="stMetricLabel"] {
        color: #94A3B8;
    }

    hr {
        border-color: #26364D;
    }

    /* Footer */
    .footer {
        color: #64748B;
        text-align: center;
        font-size: 0.8rem;
        margin-top: 3rem;
    }
    
</style>
"""
st.markdown(STYLES, unsafe_allow_html=True)

# ---------------- UI sections ----------------
def render_overview(df: pd.DataFrame, file_size: int) -> None:
    st.markdown("## Dataset overview")
    m1, m2, m3 = st.columns(3)
    m1.metric("Total rows", f"{len(df):,}")
    m2.metric("Total columns", f"{len(df.columns):,}")
    m3.metric("File size", f"{file_size / (1024 * 1024):.2f} MB")

    preview_tab, schema_tab, quality_tab = st.tabs(
        ["Data preview", "Schema", "Data quality"]
    )
    with preview_tab:
        st.dataframe(
            format_dataframe_for_display(df.head(5)),
            use_container_width=True,
            hide_index=True,
        )
    with schema_tab:
        st.dataframe(
            format_dataframe_for_display(build_schema(df)),
            use_container_width=True,
            hide_index=True,
        )
       
    with quality_tab:
         q = quality_summary(df)
    q1, q2 = st.columns(2)
    q1.metric("Missing cells", f"{q['missing_cells']:,}")
    q2.metric("Duplicate rows", f"{q['duplicate_rows']:,}")
    if q["duplicate_rows"]:
        st.warning("Duplicate rows were detected. They have not been removed.")

# ---------------- Chat and analysis ----------------
def _select_clarification_option(message_index: int, option: str) -> None:
    messages = st.session_state.get("analysis_messages", [])
    if not 0 <= message_index < len(messages):
        return

    message = messages[message_index]
    if (
        message.get("status") != "clarification"
        or option not in message.get("clarification_options", [])
        or message.get("clarification_answer")
    ):
        return

    message["clarification_answer"] = option
    # Save the selected clarification in SQLite.
    update_clarification_answer(message.get("_db_id"),option,)

    st.session_state["pending_clarification_answer"] = option


def _mark_clarification_answer(answer: str) -> None:
    messages = st.session_state.get("analysis_messages", [])
    for message in reversed(messages):
        if message.get("role") != "assistant":
            continue
        if message.get("status") == "clarification" and not message.get("clarification_answer"):
            message["clarification_answer"] = answer

        # Update the saved conversation as well.
        update_clarification_answer( message.get("_db_id"),answer,)
        return

# ---------------- Chat rendering ----------------
def render_message(message: dict, message_index: int) -> None:
    with st.chat_message(message["role"]):
        if message.get("status") == "error":
            st.error(message["content"])
        else:
            st.markdown(message["content"])
        if message.get("clarification_options"):
            if message.get("clarification_answer"):
                st.caption(f"Your answer: {message['clarification_answer']}")
            else:
                st.markdown("**Choose an option or type your own answer below:**")
                for option_index, option in enumerate(message["clarification_options"]):
                    st.button(
                        option,
                        key=f"clarification-{message_index}-{option_index}",
                        on_click=_select_clarification_option,
                        args=(message_index, option),
                    )
        if message.get("table") is not None:
            st.dataframe(
                format_dataframe_for_display(message["table"]),
                hide_index=True,
                alt="Analysis results",
            )
            render_analysis_chart(message, message_index)
        if message.get("details"):
            with st.expander(" Analysis details (JSON)"):
                st.json(message["details"])
        response_time = message.get("response_time_seconds")
        if isinstance(response_time, (int, float)):
            st.caption(f"تم الرد خلال {response_time:.2f} ثانية")


def run_analysis(
    df: pd.DataFrame,
    question: str,
    *,
    selected_option: bool = False,
) -> dict:
    """Call the analysis agent and adapt its response for the chat UI."""
    context = st.session_state.get("clarification_context")
    question_for_llm, is_clarification_reply = prepare_question_with_clarification(
        question,
        context,
        selected_option=selected_option,
    )
    if is_clarification_reply:
        _mark_clarification_answer(question)

    conversation_history = st.session_state.get("analysis_messages", [])
    if context and not is_clarification_reply:
        conversation_history = without_pending_clarification(conversation_history)

    response = analyze_question(
        question_for_llm,
        df,
        conversation_history=conversation_history,
    )
    if response.status == "clarification":
        st.session_state["clarification_context"] = question_for_llm
    else:
        st.session_state["clarification_context"] = None

    message = {
        "role": "assistant",
        "content": response.answer,
        "status": response.status,
        "question": question,
    }
    if response.clarification_options:
        message["clarification_options"] = response.clarification_options
    if response.table is not None:
        message["table"] = response.table
    if response.details:
        message["details"] = json_safe(response.details)
    return message


def build_chat_report_excel(
    messages: list[dict],
    dataset_name: str | None,
) -> bytes | None:
    """Build a professionally formatted Excel conversation report in memory."""
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Conversation Report"
    worksheet.sheet_view.showGridLines = False
    worksheet.freeze_panes = "A5"

    dark_fill = PatternFill("solid", fgColor="166534")
    orange_fill = PatternFill("solid", fgColor="F97316")
    light_fill = PatternFill("solid", fgColor="FFF7ED")
    header_fill = PatternFill("solid", fgColor="1E293B")
    thin_gray = Side(style="thin", color="CBD5E1")

    worksheet.merge_cells("A1:D1")
    title_cell = worksheet["A1"]
    title_cell.value = "AI Data Analyst - Conversation Report"
    title_cell.fill = dark_fill
    title_cell.font = Font(color="FFFFFF", size=16, bold=True)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    worksheet.row_dimensions[1].height = 28

    worksheet["A3"] = "Dataset"
    worksheet["A3"].fill = orange_fill
    worksheet["A3"].font = Font(color="FFFFFF", bold=True)
    worksheet["B3"] = dataset_name or "Not specified"
    worksheet["B3"].alignment = Alignment(wrap_text=True, vertical="top")
    worksheet.merge_cells("B3:D3")

    sections: list[tuple[str, dict]] = []
    pending_question: str | None = None
    for message in messages:
        if message.get("role") == "user":
            pending_question = str(message.get("content", "")).strip()
        elif message.get("role") == "assistant" and pending_question is not None:
            sections.append((pending_question, message))
            pending_question = None

    if not sections:
        return None

    current_row = 5
    for section_number, (question, response) in enumerate(sections, start=1):
            worksheet[f"A{current_row}"] = f"Question {section_number}"
            worksheet[f"A{current_row}"].fill = orange_fill
            worksheet[f"A{current_row}"].font = Font(color="FFFFFF", bold=True)
            worksheet[f"B{current_row}"] = question
            worksheet[f"B{current_row}"].fill = light_fill
            worksheet[f"B{current_row}"].font = Font(bold=True, color="1E293B")
            worksheet[f"B{current_row}"].alignment = Alignment(
                wrap_text=True,
                vertical="top",
            )
            worksheet.merge_cells(
                start_row=current_row,
                start_column=2,
                end_row=current_row,
                end_column=4,
            )
            worksheet.row_dimensions[current_row].height = max(
                30,
                15 * (len(question) // 95 + 1),
            )
            current_row += 2

            answer = str(response.get("content", "")).strip()
            if answer:
                worksheet[f"A{current_row}"] = "Answer"
                worksheet[f"A{current_row}"].fill = header_fill
                worksheet[f"A{current_row}"].font = Font(color="FFFFFF", bold=True)
                worksheet[f"B{current_row}"] = answer
                worksheet[f"B{current_row}"].alignment = Alignment(
                    wrap_text=True,
                    vertical="top",
                )
                worksheet.merge_cells(
                    start_row=current_row,
                    start_column=2,
                    end_row=current_row,
                    end_column=4,
                )
                worksheet.row_dimensions[current_row].height = max(
                    30,
                    15 * (len(answer) // 95 + 1),
                )
                current_row += 2

            table = response.get("table")
            if isinstance(table, pd.DataFrame):
                table_data = table
            elif isinstance(table, list):
                table_data = pd.DataFrame(table)
            else:
                table_data = None

            if isinstance(table_data, pd.DataFrame) and not table_data.empty:
                worksheet[f"A{current_row}"] = "Result Table"
                worksheet[f"A{current_row}"].fill = header_fill
                worksheet[f"A{current_row}"].font = Font(color="FFFFFF", bold=True)
                current_row += 1

                headers = [str(column) for column in table_data.columns]
                header_row = current_row
                for column_index, header in enumerate(headers, start=1):
                    cell = worksheet.cell(header_row, column_index, header)
                    cell.fill = header_fill
                    cell.font = Font(color="FFFFFF", bold=True)
                    cell.alignment = Alignment(
                        horizontal="center",
                        vertical="center",
                        wrap_text=True,
                    )
                    cell.border = Border(
                        left=thin_gray,
                        right=thin_gray,
                        top=thin_gray,
                        bottom=thin_gray,
                    )

                safe_rows = json_safe(table_data.to_dict(orient="records"))
                first_data_row = header_row + 1
                for row_index, table_row in enumerate(safe_rows, start=first_data_row):
                    for column_index, original_header in enumerate(
                        table_data.columns,
                        start=1,
                    ):
                        value = table_row.get(str(original_header))
                        cell = worksheet.cell(row_index, column_index, value)
                        cell.alignment = Alignment(vertical="top", wrap_text=True)
                        cell.border = Border(
                            left=thin_gray,
                            right=thin_gray,
                            top=thin_gray,
                            bottom=thin_gray,
                        )
                        if isinstance(value, (int, float)) and not isinstance(value, bool):
                            cell.number_format = (
                                "#,##0"
                                if isinstance(value, int) or float(value).is_integer()
                                else "#,##0.00"
                            )
                        if isinstance(value, str) and value.startswith(
                            ("=", "+", "-", "@")
                        ):
                            cell.value = "'" + value

                last_data_row = first_data_row + len(safe_rows) - 1
                last_column_letter = get_column_letter(len(headers))
                excel_table = Table(
                    displayName=f"ResultTable{section_number}",
                    ref=f"A{header_row}:{last_column_letter}{last_data_row}",
                )
                excel_table.tableStyleInfo = TableStyleInfo(
                    name="TableStyleMedium2",
                    showFirstColumn=False,
                    showLastColumn=False,
                    showRowStripes=True,
                    showColumnStripes=False,
                )
                worksheet.add_table(excel_table)
                worksheet.row_dimensions[header_row].height = 24

                details = response.get("details") or {}
                arguments = details.get("arguments") or {}
                tool_name = details.get("tool")
                chart_data = None
                group_column = None

                if tool_name in {"group_aggregate", "top_n"}:
                    group_column = arguments.get("group_by")
                    if (
                        isinstance(group_column, str)
                        and group_column in table_data.columns
                        and "value" in table_data.columns
                        and len(table_data) > 1
                    ):
                        chart_data = table_data[[group_column, "value"]].copy()
                        chart_data["value"] = pd.to_numeric(
                            chart_data["value"],
                            errors="coerce",
                        )
                        chart_data = chart_data.dropna(subset=["value"]).head(25)

                if chart_data is not None and not chart_data.empty:
                    chart_category_col = len(headers) + 2
                    chart_value_col = chart_category_col + 1
                    chart_header_row = header_row
                    worksheet.cell(chart_header_row, chart_category_col, str(group_column))
                    worksheet.cell(chart_header_row, chart_value_col, "Value")

                    for chart_row_index, (_, chart_row) in enumerate(
                        chart_data.iterrows(),
                        start=chart_header_row + 1,
                    ):
                        worksheet.cell(
                            chart_row_index,
                            chart_category_col,
                            str(chart_row[group_column]),
                        )
                        worksheet.cell(
                            chart_row_index,
                            chart_value_col,
                            chart_row["value"],
                        )

                    chart = BarChart()
                    chart.type = "col"
                    chart.style = 10
                    chart.title = "Analysis Result"
                    chart.y_axis.title = "Value"
                    chart.x_axis.title = str(group_column)
                    chart.height = 7
                    chart.width = 12

                    chart_categories = Reference(
                        worksheet,
                        min_col=chart_category_col,
                        min_row=chart_header_row + 1,
                        max_row=chart_header_row + len(chart_data),
                    )
                    chart_values = Reference(
                        worksheet,
                        min_col=chart_value_col,
                        min_row=chart_header_row,
                        max_row=chart_header_row + len(chart_data),
                    )
                    chart.add_data(chart_values, titles_from_data=True)
                    chart.set_categories(chart_categories)
                    chart.legend = None
                    chart_anchor = f"{get_column_letter(chart_category_col)}{header_row}"
                    worksheet.add_chart(chart, chart_anchor)

                current_row = last_data_row + 3
            else:
                current_row += 3

    worksheet.column_dimensions["A"].width = 18
    worksheet.column_dimensions["B"].width = 28
    worksheet.column_dimensions["C"].width = 22
    worksheet.column_dimensions["D"].width = 22
    worksheet.column_dimensions["E"].width = 20
    worksheet.column_dimensions["F"].width = 20

    report = io.BytesIO()
    workbook.save(report)
    return report.getvalue()


def render_chat(df: pd.DataFrame | None) -> None:
    """Display saved messages and handle new questions."""
    st.markdown("---")
    st.markdown("## Ask questions about your data")

    chat_id = st.session_state.get("active_chat_id")
    if not chat_id:
        st.info("No active chat. Create a new chat to start a conversation.")
        return

    # Load the selected conversation from SQLite.
    messages = load_chat_messages(chat_id)

    # Keep compatibility with the existing clarification callbacks.
    st.session_state["analysis_messages"] = messages

    # Display all previous messages.
    for message_index, message in enumerate(messages):
        render_message(message, message_index)

    active_chat = get_chat(chat_id)
    dataset_name = active_chat.get("dataset_name") if active_chat else None
    report_data = build_chat_report_excel(messages, dataset_name)
    if report_data is not None:
        st.download_button(
            "Download chat report (Excel)",
            data=report_data,
            file_name="chat_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"download_chat_report_{chat_id}",
        )

    # Allow users to review history without uploading a dataset.
    if df is None:
        upload_message = (
            f"Upload the CSV file '{dataset_name}' associated with this conversation "
            "to continue analyzing the data."
            if dataset_name
            else "Upload the CSV associated with this conversation "
            "to continue analyzing the data."
        )
        st.info(upload_message)
        return

    question = st.chat_input(
        "Ask a question about your CSV data...",key=f"chat_input_{chat_id}",)

    selected_option = st.session_state.pop("pending_clarification_answer", None,)

    used_selected_option = False
    if selected_option is not None and not question:
        question = selected_option
        used_selected_option = True

    if not question or not question.strip():
        return
    question = question.strip()

    # Save the user's question before running the agent.
    user_message = {
        "role": "user",
        "content": question,}

    save_chat_message(chat_id, user_message)
    with st.chat_message("user"):
        st.markdown(question)

    # Run your existing analysis agent.
    with st.chat_message("assistant"):
        with st.spinner("Analyzing your question..."):
            started_at = time.perf_counter()
            assistant_message = run_analysis(
                df,
                question,
                selected_option=used_selected_option,
            )
            assistant_message["response_time_seconds"] = (
                time.perf_counter() - started_at
            )

        if assistant_message.get("status") == "error":
            st.error(assistant_message["content"])
        else:
            st.markdown(assistant_message["content"])

        if assistant_message.get("table") is not None:
            st.dataframe(
                format_dataframe_for_display(assistant_message["table"]),
                hide_index=True,
                use_container_width=True,
            )

    # Save the assistant's final response.
    save_chat_message(chat_id, assistant_message)
    st.rerun()

    # 1) عرض سؤال المستخدم فوراً
    messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    # 2) مؤشر التحليل داخل فقاعة الـ assistant
    with st.chat_message("assistant"):
        with st.spinner("Analyzing your question..."):
            assistant_message = run_analysis(
                df,
                question,
                selected_option=used_selected_option,
            )

    messages.append(assistant_message)
    st.rerun()


# ---------------- Header ----------------
st.markdown('<h1 class="main-title">AI Data Analyst System</h1>', unsafe_allow_html=True)
st.markdown(
    '<p class="hero-description"><em>Turn your data into decisions.<br>'
    "Upload your CSV, ask questions, and get clear answers backed by your data.</em></p>",
    unsafe_allow_html=True,
)
st.markdown("---")

uploaded_file = st.file_uploader(
    "Choose a CSV file",
    type=["csv"],
    accept_multiple_files=False,
    help="CSV files only. At least 30 rows and 4 meaningful columns; maximum size: 100 MB.",
    key="csv_uploader",
)
# ---------------- Main flow ----------------
if uploaded_file is not None:
    file_bytes = uploaded_file.getvalue()
    # Generate a unique fingerprint for the uploaded dataset.
    dataset_key = hashlib.sha256(file_bytes).hexdigest()
    cached_load = st.session_state.get("csv_load_cache")
    if cached_load is not None and cached_load["dataset_key"] == dataset_key:
        load_result = cached_load["result"]
    else:
        load_result = load_csv(file_bytes)
        st.session_state["csv_load_cache"] = {
            "dataset_key": dataset_key,
            "result": load_result,
        }

    if not load_result.ok:
        st.error(load_result.error)
    else:
        df = load_result.df
        for w in load_result.warnings:
            st.warning(w)
        if load_result.conversions:
            st.info("Auto-converted columns: " + " | ".join(load_result.conversions))

        chat_id = st.session_state.get("active_chat_id")
        if not chat_id:
            st.session_state["current_dataset"] = df
            st.session_state["current_filename"] = uploaded_file.name
            st.session_state["analysis_dataset_key"] = dataset_key
            render_overview(df, uploaded_file.size)
            st.info("Create a new chat to analyze this dataset.")
            st.stop()

        active_chat = get_chat(chat_id)

        if active_chat is None:
            chat_id = create_chat()
            st.session_state["active_chat_id"] = chat_id
            active_chat = get_chat(chat_id)

        # Associate this conversation with its first uploaded dataset.
        if active_chat["dataset_key"] is None:
            bind_chat_dataset(chat_id,dataset_key,uploaded_file.name,)

        elif active_chat["dataset_key"] != dataset_key:
            st.warning(
                "This conversation belongs to a different CSV file. "
                "Create a new chat to analyze the newly uploaded dataset."
            )

            st.session_state["current_dataset"] = df
            st.session_state["current_filename"] = uploaded_file.name

            render_overview(df, uploaded_file.size)
            render_chat(None)
            st.stop()

        st.session_state["analysis_dataset_key"] = dataset_key
        st.session_state["current_dataset"] = df
        st.session_state["current_filename"] = uploaded_file.name
        
        render_overview(df, uploaded_file.size)
        render_chat(df)
else:
    df = st.session_state.get("current_dataset")
    dataset_key = st.session_state.get("analysis_dataset_key")
    chat_id = st.session_state.get("active_chat_id")
    active_chat = get_chat(chat_id) if chat_id else None

    if (
        isinstance(df, pd.DataFrame)
        and isinstance(dataset_key, str)
        and active_chat is not None
        and active_chat["dataset_key"] == dataset_key
    ):
        render_chat(df)
    else:
        render_chat(None)
