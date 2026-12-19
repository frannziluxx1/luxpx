"""Core logic tests — run with: python -m unittest discover -s tests
No GUI, microphone, Ollama or Windows required.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["LUX_HOME"] = tempfile.mkdtemp(prefix="lux-test-")

from lux import automation  # noqa: E402
from lux.ai import Engine, parse_tool_call  # noqa: E402
from lux.config import Config  # noqa: E402
from lux.intents import parse_intent  # noqa: E402
from lux.memory import Memory  # noqa: E402
from lux.voice import clean_for_speech  # noqa: E402


class IntentTests(unittest.TestCase):
    def check(self, utterance, expected_name, expected_args=None):
        action = parse_intent(utterance)
        self.assertIsNotNone(action, f"no intent for {utterance!r}")
        self.assertEqual(action.name, expected_name, utterance)
        for key, value in (expected_args or {}).items():
            self.assertEqual(action.args.get(key), value, utterance)
        return action

    def test_open_app(self):
        self.check("open chrome", "open_app", {"name": "chrome"})
        self.check("Hey Lux, launch VS Code", "open_app", {"name": "vs code"})

    def test_open_folder_and_settings(self):
        self.check("open downloads", "open_folder", {"folder": "Downloads"})
        self.check("open wifi settings", "open_uri",
                   {"uri": "ms-settings:network-wifi"})
        self.check("open youtube.com", "open_uri",
                   {"uri": "https://youtube.com"})

    def test_volume(self):
        self.check("set volume to 40", "set_volume", {"level": 40})
        self.check("volume up", "volume_step", {"direction": 1})
        self.check("mute", "mute", {"muted": True})

    def test_system(self):
        self.check("take a screenshot", "screenshot")
        self.check("what time is it", "time")
        self.check("lock my laptop", "lock")
        action = self.check("shut down the computer", "shutdown")
        self.assertIsNotNone(action.confirm)  # destructive -> confirmation

    def test_typing_keeps_case(self):
        action = self.check("type Hello Frannzi, welcome back", "type_text")
        self.assertEqual(action.args["text"], "Hello Frannzi, welcome back")

    def test_keys_scroll_click(self):
        self.check("press ctrl and c", "press_keys", {"keys": ["ctrl", "c"]})
        self.check("copy", "press_keys", {"keys": ["ctrl", "c"]})
        self.check("scroll down", "scroll", {"amount": -5})
        self.check("click at 500 300", "click", {"x": 500, "y": 300})

    def test_files(self):
        self.check("find invoice", "search_files", {"query": "invoice"})
        action = self.check("delete old-report.pdf", "delete_path")
        self.assertIsNotNone(action.confirm)

    def test_memory_intents(self):
        self.check("remember that my favourite colour is black",
                   "remember", {"text": "my favourite colour is black"})
        self.check("what do you remember about me", "recall")

    def test_conversation_falls_through(self):
        self.assertIsNone(parse_intent("what is the capital of France?"))
        self.assertIsNone(parse_intent("tell me a joke"))
        self.assertIsNone(parse_intent(""))


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.memory = Memory(Path(tempfile.mkdtemp()) / "test.db")

    def test_history_and_facts(self):
        self.memory.add_message("user", "hello")
        self.memory.add_message("assistant", "hi Frannzi")
        history = self.memory.recent_messages(10)
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])

        self.assertTrue(self.memory.remember("Frannzi likes black interfaces"))
        self.assertFalse(self.memory.remember("Frannzi likes black interfaces"))
        self.assertEqual(len(self.memory.facts()), 1)
        self.assertEqual(self.memory.forget("black"), 1)
        self.assertEqual(self.memory.facts(), [])


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.config = Config()
        self.memory = Memory(Path(tempfile.mkdtemp()) / "test.db")
        self.engine = Engine(self.config, self.memory)

    def test_remember_and_recall_without_ai(self):
        reply = self.engine.handle("remember that I work at night",
                                   confirm=lambda q: True)
        self.assertIn("remember", reply.lower())
        reply = self.engine.handle("what do you remember about me",
                                   confirm=lambda q: True)
        self.assertIn("I work at night", reply)

    def test_confirmation_denial_cancels(self):
        reply = self.engine.handle("shut down the computer",
                                   confirm=lambda q: False)
        self.assertEqual(reply, "Cancelled.")

    def test_unapproved_command_rejected(self):
        with self.assertRaises(automation.ActionError):
            automation.run_approved_command("format c:")
        with self.assertRaises(automation.ActionError):
            automation.execute("definitely_not_a_tool", {})

    def test_tool_call_parsing(self):
        parsed = parse_tool_call('{"tool": "open_app", "args": {"name": "chrome"}}')
        self.assertEqual(parsed, ("open_app", {"name": "chrome"}))
        self.assertIsNone(parse_tool_call("Just a normal answer."))
        self.assertIsNone(parse_tool_call("{not json}"))


class ConfigTests(unittest.TestCase):
    def test_roundtrip(self):
        config = Config()
        config.ollama_model = "llama3.2:3b"
        config.orb_position = [100, 200]
        config.save()
        loaded = Config.load()
        self.assertEqual(loaded.ollama_model, "llama3.2:3b")
        self.assertEqual(loaded.orb_position, [100, 200])
        self.assertEqual(loaded.user_name, "Frannzi")

    def test_speech_cleaning(self):
        self.assertEqual(clean_for_speech("**Hello** `Frannzi`"), "Hello Frannzi")
        self.assertNotIn("print", clean_for_speech("```python\nprint(1)\n``` done"))


if __name__ == "__main__":
    unittest.main()
