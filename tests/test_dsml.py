"""deepseek tool calls that arrive as dsml text are run, never posted (dec 10 incident)."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

import config
from bot import llm, state

LEAK = ('let me look\n\n<｜DSML｜function_calls>\n<｜DSML｜invoke name="get_journal">\n'
        '<｜DSML｜parameter name="start_date" string="true">2026-05-31</｜DSML｜parameter>\n'
        '<｜DSML｜parameter name="days" string="false">3</｜DSML｜parameter>\n'
        '</｜DSML｜invoke>\n</｜DSML｜function_calls>')


def resp(content, tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content=content, tool_calls=tool_calls), finish_reason="stop")])


class ParseTests(unittest.TestCase):
    def test_parse(self):
        calls = llm._dsml_tool_calls(LEAK)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].function.name, "get_journal")
        self.assertEqual(json.loads(calls[0].function.arguments), {"start_date": "2026-05-31", "days": 3})

    def test_strip(self):
        self.assertEqual(llm._strip_leaked_tool_names(LEAK), "let me look")
        self.assertEqual(llm._strip_dsml("hi <｜DSML｜invoke name=\"x\">"), "hi")


class LoopTests(unittest.TestCase):
    def run_ask(self, responses, tools):
        ran = []
        with mock.patch.object(state, "SYSTEM_PROMPT", "x"), \
             mock.patch("bot.llm._call_chat", side_effect=responses), \
             mock.patch("bot.llm.run_tool", side_effect=lambda n, a, **k: ran.append((n, a)) or "may 31: llama done"), \
             mock.patch("bot.llm.available_tools", return_value=tools), \
             mock.patch("bot.llm._remember"), \
             mock.patch("bot.llm.load_assistant_replies", return_value=[]):
            state.MEMORY.pop("dm:dsml", None)
            out = llm.ask_noodle("dm:dsml", "when did i finish the llama thing", user_id=config.USER_ID)
        return out, ran

    def test_dsml_is_run(self):
        tools = [{"function": {"name": "get_journal"}}]
        out, ran = self.run_ask([resp(LEAK), resp("may 31")], tools)
        self.assertEqual(ran, [("get_journal", {"start_date": "2026-05-31", "days": 3})])
        self.assertEqual(out, "may 31")

    def test_unknown_tool_retries_then_strips(self):
        out, ran = self.run_ask([resp(LEAK), resp(LEAK)], [])
        self.assertEqual(ran, [])
        self.assertNotIn("DSML", out)


if __name__ == "__main__":
    unittest.main()
