"""the "on it" message for slow tool calls (bot/progress.py, wired into llm.ask_noodle)."""
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import config
from bot import llm, progress, state

DM = {"channel": "D1", "thread_ts": None, "is_dm": True}


class AllowedTests(unittest.TestCase):
    def test_where(self):
        self.assertTrue(progress.allowed(DM))
        self.assertTrue(progress.allowed({"channel": "C1", "thread_ts": "1.2", "is_dm": False}))
        self.assertFalse(progress.allowed({"channel": "C1", "thread_ts": None, "is_dm": False}))
        self.assertFalse(progress.allowed(None))


class OnItTests(unittest.TestCase):
    def setUp(self):
        self.posts = []
        self.typing = []
        self.app = mock.patch.object(state, "app", SimpleNamespace(client=SimpleNamespace(
            chat_postMessage=lambda **kw: self.posts.append(kw) or {"ok": True})))
        self.app.start()
        self.fast = mock.patch.object(progress, "ONIT_SECONDS", 0.05)
        self.fast.start()
        self.rtm = mock.patch("bot.rtm.send_typing", side_effect=lambda c, t=None: self.typing.append(c))
        self.rtm.start()

    def tearDown(self):
        self.app.stop()
        self.fast.stop()
        self.rtm.stop()

    def test_fast_tools_send_nothing(self):
        onit = progress.OnIt(DM, "backfill embeddings")
        with mock.patch("bot.progress._cheap_line") as cheap:
            onit.start("lemme check", ["maintenance"])
            onit.finish()
            time.sleep(0.15)
        self.assertEqual(self.posts, [])
        cheap.assert_not_called()

    def test_slow_uses_models_own_text_and_keeps_typing(self):
        onit = progress.OnIt(DM, "read this page")
        with mock.patch("bot.progress._cheap_line") as cheap:
            onit.start("lemme read that", ["fetch_url"])
            time.sleep(0.2)
            onit.finish()
        self.assertEqual([p["text"] for p in self.posts], ["lemme read that"])
        cheap.assert_not_called()
        self.assertEqual(self.typing, ["D1"])
        self.assertTrue(onit.sent)

    def test_slow_without_text_asks_cheap_model(self):
        onit = progress.OnIt({"channel": "C1", "thread_ts": "9.9", "is_dm": False}, "run this")
        with mock.patch("bot.progress._cheap_line", return_value="on it, running that now") as cheap:
            onit.start("", ["run_code"])
            time.sleep(0.2)
            onit.finish()
        cheap.assert_called_once_with("run this", ["run_code"])
        self.assertEqual(self.posts, [{"channel": "C1", "text": "on it, running that now", "thread_ts": "9.9"}])

    def test_top_level_channel_never(self):
        onit = progress.OnIt({"channel": "C1", "thread_ts": None, "is_dm": False}, "x")
        onit.start("lemme check", ["web_search"])
        time.sleep(0.15)
        onit.finish()
        self.assertEqual(self.posts, [])

    def test_nothing_usable_sends_nothing(self):
        onit = progress.OnIt(DM, "x")
        with mock.patch("bot.progress._cheap_line", return_value=None):
            onit.start(None, ["web_search"])
            time.sleep(0.15)
            onit.finish()
        self.assertEqual(self.posts, [])

    def test_leaked_tool_name_not_used(self):
        onit = progress.OnIt(DM, "x")
        with mock.patch("bot.progress._cheap_line", return_value="checking it now"):
            onit.start("web_search", ["web_search"])
            time.sleep(0.15)
            onit.finish()
        self.assertEqual([p["text"] for p in self.posts], ["checking it now"])


class AskNoodleWiringTests(unittest.TestCase):
    """a slow tool round in ask_noodle posts "on it" before the answer is returned."""

    def test_slow_tool_round(self):
        call = SimpleNamespace(id="t1", function=SimpleNamespace(name="web_search", arguments="{}"))
        first = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="sec, looking it up", tool_calls=[call]), finish_reason="tool_calls")])
        second = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="it's 12 degrees", tool_calls=None), finish_reason="stop")])
        posts = []
        app = SimpleNamespace(client=SimpleNamespace(chat_postMessage=lambda **kw: posts.append(kw)))

        def slow_tool(*a, **kw):
            time.sleep(0.2)
            return "12 degrees"

        with mock.patch.object(progress, "ONIT_SECONDS", 0.05), \
             mock.patch.object(state, "app", app), \
             mock.patch.object(state, "SYSTEM_PROMPT", "x"), \
             mock.patch("bot.llm._call_chat", side_effect=[first, second]), \
             mock.patch("bot.llm.run_tool", side_effect=slow_tool), \
             mock.patch("bot.llm.available_tools", return_value=[]), \
             mock.patch("bot.llm._remember"), \
             mock.patch("bot.llm.load_assistant_replies", return_value=[]), \
             mock.patch("bot.rtm.send_typing"):
            state.MEMORY.pop("dm:test", None)
            out = llm.ask_noodle("dm:test", "weather?", user_id=config.USER_ID, origin=DM)
        self.assertEqual(out, "it's 12 degrees")
        self.assertEqual([p["text"] for p in posts], ["sec, looking it up"])


if __name__ == "__main__":
    unittest.main()
