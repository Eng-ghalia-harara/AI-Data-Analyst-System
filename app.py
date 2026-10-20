
from email.mime import message
import csv
import hashlib
import io
import pandas as pd
import streamlit as st
from agent import analyze_question
from data_loader import load_csv, build_schema, quality_summary
from helpers import json_safe
from chat_store import( init_chat_db,create_chat,list_chats,
    get_chat,bind_chat_dataset, save_chat_message,load_chat_messages,
    update_clarification_answer,delete_chat,  )
from chart_renderer import render_analysis_chart
# ---------------- Chat management ----------------

def ensure_active_chat():
    """Restore an existing chat or create the first conversation."""
    active_id = st.session_state.get("active_chat_id")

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
        active_id = st.session_state["active_chat_id"]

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
        if st.button(
            "🗑 Delete current chat",
            key="delete_current_chat",
            use_container_width=True,
        ):
            delete_chat(active_id)
            st.session_state["active_chat_id"] = create_chat()
            st.session_state["clarification_context"] = None
            st.session_state.pop(
                "pending_clarification_answer", None
            )
            st.rerun()

# Initialize the database and restore the active conversation.
init_chat_db()
ensure_active_chat()
render_chat_sidebar()

st.set_page_config(
    page_title="AI Data Analyst System",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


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
        st.dataframe(df.head(5), use_container_width=True, hide_index=True)
    with schema_tab:
        st.dataframe(
        build_schema(df),
        use_container_width=True,
        hide_index=True,
        column_config={
            "Missing %": st.column_config.NumberColumn(format="%.1f%%"),
        },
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
            st.dataframe(message["table"], hide_index=True, alt="Analysis results")
            render_analysis_chart(message, message_index)
        if message.get("details"):
            with st.expander(" Analysis details (JSON)"):
                st.json(message["details"])


def run_analysis(df: pd.DataFrame, question: str) -> dict:
    """Call the analysis agent and adapt its response for the chat UI."""
    context = st.session_state.get("clarification_context")
    question_for_llm = (
        f"{context}\n\nUser clarification: {question}" if context else question
    )
    if context:
        _mark_clarification_answer(question)

    response = analyze_question(
        question_for_llm,
        df,
        conversation_history=st.session_state.get("analysis_messages", []),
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


def build_chat_report_csv(
    messages: list[dict],
    dataset_name: str | None,
) -> bytes | None:
    """Build an Excel-friendly CSV report from question result tables."""
    report_rows: list[dict[str, object]] = []
    result_columns: list[str] = []
    seen_columns: set[str] = set()
    pending_question: str | None = None

    for message in messages:
        if message.get("role") == "user":
            pending_question = str(message.get("content", ""))
            continue

        if message.get("role") != "assistant" or pending_question is None:
            continue

        table = message.get("table")
        if isinstance(table, pd.DataFrame):
            table_rows = table.to_dict(orient="records")
        elif isinstance(table, list):
            table_rows = table
        else:
            table_rows = []

        for table_row in json_safe(table_rows):
            if not isinstance(table_row, dict):
                continue
            values = {}
            for column, value in table_row.items():
                output_column = str(column)
                if output_column in {"اسم ملف CSV", "سؤال المستخدم"}:
                    output_column = f"نتيجة: {output_column}"
                values[output_column] = value
                if output_column not in seen_columns:
                    seen_columns.add(output_column)
                    result_columns.append(output_column)
            report_rows.append(
                {
                    "اسم ملف CSV": dataset_name or "غير محدد",
                    "سؤال المستخدم": pending_question,
                    **values,
                }
            )

        pending_question = None

    if not report_rows:
        return None

    report = io.StringIO(newline="")
    writer = csv.writer(report)
    headers = ["اسم ملف CSV", "سؤال المستخدم"]
    headers.extend(result_columns)
    writer.writerow(headers)

    for row in report_rows:
        values = [row.get(header, "") for header in headers]
        writer.writerow(
            [
                "'" + str(value)
                if str(value).lstrip(" \t\r\n").startswith(("=", "+", "-", "@"))
                else value
                for value in values
            ]
        )

    return report.getvalue().encode("utf-8-sig")


def render_chat(df: pd.DataFrame | None) -> None:
    """Display saved messages and handle new questions."""
    st.markdown("---")
    st.markdown("## Ask questions about your data")

    chat_id = st.session_state["active_chat_id"]

    # Load the selected conversation from SQLite.
    messages = load_chat_messages(chat_id)

    # Keep compatibility with the existing clarification callbacks.
    st.session_state["analysis_messages"] = messages

    # Display all previous messages.
    for message_index, message in enumerate(messages):
        render_message(message, message_index)

    active_chat = get_chat(chat_id)
    dataset_name = active_chat.get("dataset_name") if active_chat else None
    report_data = build_chat_report_csv(messages, dataset_name)
    if report_data is not None:
        st.download_button(
            "Download chat report (CSV)",
            data=report_data,
            file_name="chat_report.csv",
            mime="text/csv",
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

    if selected_option is not None and not question:
        question = selected_option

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
            assistant_message = run_analysis(df, question)

        if assistant_message.get("status") == "error":
            st.error(assistant_message["content"])
        else:
            st.markdown(assistant_message["content"])

        if assistant_message.get("table") is not None:
            st.dataframe(
                assistant_message["table"],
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
            assistant_message = run_analysis(df, question)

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
    load_result = load_csv(file_bytes)

    if not load_result.ok:
        st.error(load_result.error)
    else:
        df = load_result.df
        for w in load_result.warnings:
            st.warning(w)
        if load_result.conversions:
            st.info("Auto-converted columns: " + " | ".join(load_result.conversions))

        chat_id = st.session_state["active_chat_id"]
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
    chat_id = st.session_state["active_chat_id"]
    active_chat = get_chat(chat_id)

    if (
        isinstance(df, pd.DataFrame)
        and isinstance(dataset_key, str)
        and active_chat is not None
        and active_chat["dataset_key"] == dataset_key
    ):
        render_chat(df)
    else:
        render_chat(None)
