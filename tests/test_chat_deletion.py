import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from src.memory import chat_store
from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "src" / "app" / "app.py"


class ChatDeletionTests(unittest.TestCase):
    @contextmanager
    def _run_delete(self, initial_chat_count: int) -> tuple[AppTest, list[str]]:
        original_dir = chat_store.DB_DIR
        original_path = chat_store.DB_PATH
        try:
            with TemporaryDirectory() as temp_dir:
                chat_store.DB_DIR = Path(temp_dir)
                chat_store.DB_PATH = chat_store.DB_DIR / "test_chat_history.sqlite3"
                chat_store.init_chat_db()
                chat_ids = [
                    chat_store.create_chat()
                    for _ in range(initial_chat_count)
                ]

                app = AppTest.from_file(str(APP_PATH), default_timeout=30)
                app.session_state["active_chat_id"] = chat_ids[0]
                app.run()
                self.assertFalse(app.exception)

                app.button(key="delete_current_chat").click().run()
                self.assertFalse(app.exception)
                yield app, chat_ids
        finally:
            chat_store.DB_DIR = original_dir
            chat_store.DB_PATH = original_path

    def test_deleting_last_empty_chat_leaves_no_replacement(self):
        with self._run_delete(initial_chat_count=1) as (app, _):
            self.assertIsNone(app.session_state["active_chat_id"])
            self.assertEqual(chat_store.list_chats(), [])
            self.assertNotIn(
                "delete_current_chat",
                [button.key for button in app.button],
            )

    def test_deleting_one_chat_selects_an_existing_conversation(self):
        with self._run_delete(initial_chat_count=2) as (app, chat_ids):
            remaining_chats = chat_store.list_chats()
            self.assertEqual(
                [chat["id"] for chat in remaining_chats],
                [chat_ids[1]],
            )
            self.assertEqual(app.session_state["active_chat_id"], chat_ids[1])


if __name__ == "__main__":
    unittest.main()
