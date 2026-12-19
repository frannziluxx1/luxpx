"""Regression tests for the voice-response pipeline.

Bug: LUX spoke its greeting through Piper but never spoke generated AI
responses. Root cause was Controller.handle_text() passing spoken=False,
so typed/OpenRouter replies were displayed but never sent to TTS.

Run with: python -m unittest discover -s tests
GUI tests skip cleanly when PySide6 is not installed.
"""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("LUX_HOME", tempfile.mkdtemp(prefix="lux-test-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from lux.config import Config  # noqa: E402
from lux.voice import (  # noqa: E402
    TextToSpeech,
    VoiceError,
    clean_for_speech,
    split_for_speech,
)


class SpeechTextTests(unittest.TestCase):
    def test_long_reply_is_chunked(self):
        reply = " ".join(f"Sentence number {i} of the answer." for i in range(40))
        chunks = split_for_speech(reply)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 280 for c in chunks))
        self.assertEqual(" ".join(chunks), reply)

    def test_single_long_sentence_is_wrapped(self):
        chunks = split_for_speech("word " * 200)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 280 for c in chunks))

    def test_cleaning_removes_unpronounceable_content(self):
        cleaned = clean_for_speech(
            "**Done** \U0001F600 see https://example.com/page for details"
        )
        self.assertNotIn("*", cleaned)
        self.assertNotIn("http", cleaned)
        self.assertIn("Done", cleaned)


class TextToSpeechTests(unittest.TestCase):
    def make_tts(self):
        tts = TextToSpeech(Config())
        spoken = []
        # Force the non-Piper branch and record instead of playing audio.
        tts._use_piper = lambda: False
        tts._speak_espeak = spoken.append
        tts._speak_sapi = spoken.append
        return tts, spoken

    def test_speaks_every_chunk_of_long_reply(self):
        tts, spoken = self.make_tts()
        reply = " ".join(f"Sentence {i}." for i in range(60))
        tts.speak(reply)
        self.assertGreater(len(spoken), 1)
        self.assertEqual(" ".join(spoken), reply)
        self.assertFalse(tts.speaking)

    def test_speaking_flag_covers_whole_utterance(self):
        tts, _spoken = self.make_tts()
        seen = []
        tts._speak_espeak = lambda _text: seen.append(tts.speaking)
        tts._speak_sapi = tts._speak_espeak
        tts.speak("Hello Frannzi.")
        self.assertEqual(seen, [True])
        self.assertFalse(tts.speaking)

    def test_stop_interrupts_between_chunks(self):
        tts, spoken = self.make_tts()

        def speak_then_stop(text):
            spoken.append(text)
            tts.stop()

        tts._speak_espeak = speak_then_stop
        tts._speak_sapi = speak_then_stop
        tts.speak(" ".join(f"Sentence {i}." for i in range(60)))
        self.assertEqual(len(spoken), 1)

    def test_engine_failure_is_surfaced_not_silent(self):
        tts = TextToSpeech(Config())
        with self.assertRaises(VoiceError):
            tts._run([sys.executable, "-c",
                      "import sys; sys.stderr.write('boom'); sys.exit(3)"])


try:
    from PySide6.QtWidgets import QApplication

    from lux.app import Controller

    HAS_QT = True
except Exception:  # pragma: no cover - depends on environment
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "PySide6 not installed")
class ControllerPipelineTests(unittest.TestCase):
    """Voice input and typed input must both reach TTS with the AI reply."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def make_controller(self):
        controller = Controller(self.app, start_minimized=True)
        controller.wake.stop()
        controller.config.speak_responses = True
        controller.engine.handle = lambda text, confirm: f"AI reply to: {text}"
        spoken = []
        done = threading.Event()

        def fake_speak(text):
            spoken.append(text)
            done.set()

        controller.tts.speak = fake_speak
        self.addCleanup(controller.memory.close)
        return controller, spoken, done

    def test_typed_question_speaks_ai_reply(self):
        controller, spoken, done = self.make_controller()
        controller.handle_text("what is the capital of France?")
        self.assertTrue(done.wait(timeout=5), "AI reply was never spoken")
        self.assertEqual(spoken, ["AI reply to: what is the capital of France?"])

    def test_voice_answer_speaks_ai_reply(self):
        controller, spoken, _done = self.make_controller()
        reply = controller._answer("open chrome")
        self.assertEqual(reply, "AI reply to: open chrome")
        self.assertEqual(spoken, ["AI reply to: open chrome"])

    def test_speak_setting_off_stays_silent(self):
        controller, spoken, _done = self.make_controller()
        controller.config.speak_responses = False
        controller._answer("hello")
        time.sleep(0.1)
        self.assertEqual(spoken, [])


if __name__ == "__main__":
    unittest.main()
