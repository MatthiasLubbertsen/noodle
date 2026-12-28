"""what a model request carries: a fixed beginning (so it can be cached), no private tools for
others, a short prompt for scheduled messages, and the usage in the log line."""
import types
import unittest
from unittest import mock

import openai

import config
from bot import llm, state
from bot.netlog import usage_text
from bot.prompt import load_prompt
from bot.tools import OWNER_TOOLS, TOOLS, available_tools


def resp(content, tool_calls=None):
    message = types.SimpleNamespace(content=content, tool_calls=tool_calls)
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message, finish_reason="stop")])


def tool_call(name):
    return types.SimpleNamespace(id="c1", type="function", function=types.SimpleNamespace(name=name, arguments="{}"))


class FixedBeginning(unittest.TestCase):
    def ask(self, texts, responses, user_id=None):
        calls = []

        def fake_chat(messages, tools=None, **kw):
            calls.append((list(messages), tools))
            return responses[len(calls) - 1]

        clock = iter(f"context {n}" for n in range(99))
        state.MEMORY.pop("dm:cost", None)
        with mock.patch.object(state, "SYSTEM_PROMPT", "persona"), \
             mock.patch("bot.llm._runtime_context", side_effect=lambda *a: next(clock)), \
             mock.patch("bot.llm._call_chat", side_effect=fake_chat), \
             mock.patch("bot.llm.run_tool", return_value="result"), \
             mock.patch("bot.llm._linked_github", return_value=""), \
             mock.patch("bot.llm._remember"), \
             mock.patch("bot.llm.load_assistant_replies", return_value=[]):
            for text in texts:
                llm.ask_noodle("dm:cost", text, user_id=user_id or config.USER_ID)
        return calls

    def test_only_the_end_changes_between_messages(self):
        calls = self.ask(["first question", "second question"], [resp("one"), resp("two")])
        first, second = calls[0][0], calls[1][0]
        self.assertEqual(first[0], {"role": "system", "content": "persona"})
        self.assertEqual(second[0], first[0])
        self.assertEqual([m["content"] for m in second],
                         ["persona", "first question", "one", "context:\ncontext 1", "second question"])

    def test_tool_rounds_only_append(self):
        calls = self.ask(["roll"], [resp("", [tool_call("roll_dice")]), resp("a 4")])
        first, second = calls[0][0], calls[1][0]
        self.assertEqual(second[:len(first)], first)
        self.assertEqual([m["role"] for m in second[len(first):]], ["assistant", "tool"])

    def test_context_is_not_kept_in_history(self):
        self.ask(["hi"], [resp("hey")])
        self.assertEqual([m["role"] for m in state.MEMORY["dm:cost"]], ["user", "assistant"])

    def test_others_dont_get_his_tools(self):
        def names(calls):
            return {t["function"]["name"] for t in calls[0][1]}

        self.assertFalse(names(self.ask(["hi"], [resp("hey")], user_id="U_OTHER")) & OWNER_TOOLS)
        self.assertIn("parcels", names(self.ask(["hi"], [resp("hey")])))


class Tools(unittest.TestCase):
    def test_owner_tools_exist(self):
        self.assertLessEqual(OWNER_TOOLS, {t["function"]["name"] for t in TOOLS})

    def test_public_tools_stay(self):
        names = {t["function"]["name"] for t in available_tools(owner=False)}
        self.assertLessEqual({"flaron", "web_search", "message_stats", "get_weather", "summarize_thread"}, names)


class Prompt(unittest.TestCase):
    def test_scheduled_messages_get_the_voice_without_the_tools(self):
        chat, voice = load_prompt(), load_prompt(chat=False)
        for part in ("## using tools", "## memory"):
            self.assertIn(part, chat)
            self.assertNotIn(part, voice)
        for part in ("## who you are", "## how you write", "## privacy", "24-hour"):
            self.assertIn(part, chat)
            self.assertIn(part, voice)
        for text in (chat, voice):
            self.assertNotIn("<!--", text)
            self.assertNotIn("{{", text)


class Breakpoint(unittest.TestCase):
    MESSAGES = [{"role": "system", "content": "persona"}, {"role": "user", "content": "hi"}]

    def setUp(self):
        mock.patch.object(llm, "_breakpoints_ok", True).start()
        self.create = mock.Mock()
        client = mock.Mock()
        client.chat.completions.with_raw_response.create = self.create
        mock.patch.object(state, "client", client).start()
        self.addCleanup(mock.patch.stopall)

    def send(self, model):
        return llm._create({"model": model, "messages": self.MESSAGES})

    def sent(self, n=-1):
        return self.create.call_args_list[n].kwargs["messages"]

    def test_marks_the_system_prompt(self):
        self.send("openai/gpt-6-luna")
        self.assertEqual(self.sent()[0]["content"], [
            {"type": "text", "text": "persona", "prompt_cache_breakpoint": {"mode": "explicit"}}])
        self.assertEqual(self.sent()[1:], self.MESSAGES[1:])

    def test_only_for_models_that_take_it(self):
        for model in ("deepseek/deepseek-v3.2", "openai/gpt-5.4-mini", "openai/gpt-4o-mini", "gpt-6-luna"):
            self.send(model)
            self.assertEqual(self.sent(), self.MESSAGES, model)

    def refuse(self):
        return openai.BadRequestError("unknown field", response=mock.MagicMock(status_code=400), body=None)

    def test_a_refusal_falls_back_and_sticks(self):
        self.create.side_effect = [self.refuse(), "ok", "ok"]
        with self.assertLogs("noodle", "WARNING"):
            self.assertEqual(self.send("openai/gpt-6-luna"), "ok")
        self.send("openai/gpt-6-luna")
        self.assertEqual(self.create.call_count, 3)
        self.assertEqual(self.sent(), self.MESSAGES)

    def test_a_request_that_is_wrong_anyway_keeps_it_on(self):
        self.create.side_effect = [self.refuse(), self.refuse()]
        with self.assertRaises(openai.BadRequestError):
            self.send("openai/gpt-6-luna")
        self.assertTrue(llm._breakpoints_ok)


class Usage(unittest.TestCase):
    def test_reads_the_sdk_object(self):
        from openai.types import CompletionUsage

        usage = CompletionUsage.model_validate({
            "prompt_tokens": 9120, "completion_tokens": 38, "total_tokens": 9158, "cost": 0.00021,
            "prompt_tokens_details": {"cached_tokens": 8704, "cache_write_tokens": 210},
        })
        self.assertEqual(usage_text(usage), ", 9120 in (8704 cached, 210 written), 38 out, $0.00021")

    def test_no_usage(self):
        self.assertEqual(usage_text(None), "")


if __name__ == "__main__":
    unittest.main()
