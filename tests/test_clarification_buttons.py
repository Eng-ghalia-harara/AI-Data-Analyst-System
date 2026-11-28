import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from src.memory import chat_store
from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "src" / "app" / "app.py"


class ClarificationButtonTests(unittest.TestCase):
    @contextmanager
    def _chat_app(self):
        original_dir = chat_store.DB_DIR
        original_path = chat_store.DB_PATH
        try:
            with TemporaryDirectory() as temp_dir:
                chat_store.DB_DIR = Path(temp_dir)
                chat_store.DB_PATH = chat_store.DB_DIR / "test_chat_history.sqlite3"
                chat_store.init_chat_db()
                chat_id = chat_store.create_chat()
                chat_store.save_chat_message(
                    chat_id,
                    {"role": "user", "content": "كم مبيعاتنا؟"},
                )
                chat_store.save_chat_message(
                    chat_id,
                    {
                        "role": "assistant",
                        "content": "هل تقصد الإيرادات أم الكمية؟",
                        "status": "clarification",
                        "clarification_options": [
                            "الإيرادات — كل الطلبات",
                            "الإيرادات — الطلبات المُسلَّمة فقط",
                        ],
                    },
                )

                app = AppTest.from_file(str(APP_PATH), default_timeout=30)
                app.session_state["active_chat_id"] = chat_id
                app.run()
                yield app, chat_id
        finally:
            chat_store.DB_DIR = original_dir
            chat_store.DB_PATH = original_path

    def test_clarification_options_render_as_buttons_and_save_selection(self):
        with self._chat_app() as (app, chat_id):
            self.assertFalse(app.exception)
            option_key = "clarification-1-1"
            self.assertIn(option_key, [button.key for button in app.button])

            app.button(key=option_key).click().run()

            self.assertFalse(app.exception)
            messages = chat_store.load_chat_messages(chat_id)
            self.assertEqual(
                messages[1]["clarification_answer"],
                "الإيرادات — الطلبات المُسلَّمة فقط",
            )


if __name__ == "__main__":
    unittest.main()
