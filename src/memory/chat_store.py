
"""Persistent storage for AI Data Analyst conversations.

This module handles SQLite storage only.
It does not depend on Streamlit or the analysis agent.
"""

from __future__ import annotations

import json
import sqlite3
import uuid

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Any

import pandas as pd

from src.common.helpers import json_safe


BASE_DIR = Path(__file__).resolve().parents[2]
DB_DIR = BASE_DIR / "data" / "instance"
DB_PATH = DB_DIR / "chat_history.sqlite3"


def _now() -> str:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _get_connection() -> Iterator[sqlite3.Connection]:
    """Open a database connection and safely commit or roll back changes."""
    DB_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_chat_db() -> None:
    """Create the conversation and message tables if they do not exist."""
    with _get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New chat',
                dataset_key TEXT,
                dataset_name TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                status TEXT,
                clarification_options TEXT,
                clarification_answer TEXT,
                table_json TEXT,
                details_json TEXT,
                response_time_seconds REAL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, id);
            """
        )
        message_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(messages)")
        }
        if "response_time_seconds" not in message_columns:
            connection.execute(
                "ALTER TABLE messages ADD COLUMN response_time_seconds REAL"
            )


def create_chat(title: str = "New chat") -> str:
    """Create a new conversation and return its ID."""
    chat_id = uuid.uuid4().hex
    now = _now()

    with _get_connection() as connection:
        connection.execute(
            """
            INSERT INTO conversations (
                id, title, created_at, updated_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (chat_id, title, now, now),
        )

    return chat_id


def list_chats() -> list[dict[str, Any]]:
    """Return saved conversations, with the most recently updated first."""
    with _get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, title, dataset_key, dataset_name,
                   created_at, updated_at
            FROM conversations
            ORDER BY updated_at DESC
            """
        ).fetchall()

    return [dict(row) for row in rows]


def get_chat(chat_id: str) -> dict[str, Any] | None:
    """Return metadata for one conversation."""
    with _get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (chat_id,),
        ).fetchone()

    return dict(row) if row else None


def bind_chat_dataset(
    chat_id: str,
    dataset_key: str,
    dataset_name: str,
) -> None:
    """Associate a conversation with the CSV dataset used for its analysis."""
    with _get_connection() as connection:
        connection.execute(
            """
            UPDATE conversations
            SET dataset_key = ?,
                dataset_name = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (dataset_key, dataset_name, _now(), chat_id),
        )


def save_chat_message(chat_id: str, message: dict[str, Any]) -> None:
    """Save a user question or assistant response."""
    role = message.get("role")
    if role not in {"user", "assistant"}:
        raise ValueError("Message role must be 'user' or 'assistant'.")

    content = str(message.get("content", ""))

    table = message.get("table")
    if isinstance(table, pd.DataFrame):
        table_data = table.to_dict(orient="records")
        table_json = json.dumps(
            json_safe(table_data),
            ensure_ascii=False,
        )
    elif isinstance(table, list):
        table_json = json.dumps(
            json_safe(table),
            ensure_ascii=False,
        )
    else:
        table_json = None

    options_json = json.dumps(
        json_safe(message.get("clarification_options", [])),
        ensure_ascii=False,
    )
    details_json = json.dumps(
        json_safe(message.get("details")),
        ensure_ascii=False,
    )

    now = _now()

    with _get_connection() as connection:
        connection.execute(
            """
            INSERT INTO messages (
                conversation_id,
                role,
                content,
                status,
                clarification_options,
                clarification_answer,
                table_json,
                details_json,
                response_time_seconds,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chat_id,
                role,
                content,
                message.get("status"),
                options_json,
                message.get("clarification_answer"),
                table_json,
                details_json,
                message.get("response_time_seconds"),
                now,
            ),
        )

        # Use the first user question as the chat title.
        if role == "user":
            row = connection.execute(
                "SELECT title FROM conversations WHERE id = ?",
                (chat_id,),
            ).fetchone()

            if row and row["title"] == "New chat":
                title = " ".join(content.split())[:45]
                connection.execute(
                    """
                    UPDATE conversations
                    SET title = ?
                    WHERE id = ?
                    """,
                    (title or "New chat", chat_id),
                )

        connection.execute(
            """
            UPDATE conversations
            SET updated_at = ?
            WHERE id = ?
            """,
            (now, chat_id),
        )


def load_chat_messages(chat_id: str) -> list[dict[str, Any]]:
    """Load all messages for a conversation in their original order."""
    with _get_connection() as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id ASC
            """,
            (chat_id,),
        ).fetchall()

    messages: list[dict[str, Any]] = []

    for row in rows:
        table_data = (
            json.loads(row["table_json"])
            if row["table_json"]
            else None
        )

        messages.append(
            {
                "_db_id": row["id"],
                "role": row["role"],
                "content": row["content"],
                "status": row["status"],
                "clarification_options": json.loads(
                    row["clarification_options"] or "[]"
                ),
                "clarification_answer": row["clarification_answer"],
                "table": (
                    pd.DataFrame(table_data)
                    if table_data is not None
                    else None
                ),
                "details": json.loads(row["details_json"] or "null"),
                "response_time_seconds": row["response_time_seconds"],
            }
        )

    return messages


def update_clarification_answer(
    message_id: int | None,
    answer: str,
) -> None:
    """Persist the user's response to a clarification question."""
    if message_id is None:
        return

    with _get_connection() as connection:
        connection.execute(
            """
            UPDATE messages
            SET clarification_answer = ?
            WHERE id = ?
            """,
            (answer, message_id),
        )


def delete_chat(chat_id: str) -> None:
    """Delete a conversation and its messages."""
    with _get_connection() as connection:
        connection.execute(
            "DELETE FROM conversations WHERE id = ?",
            (chat_id,),
        )