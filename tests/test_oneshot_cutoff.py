"""a completion that hit the token limit is never posted half (bot/oneshot.py)."""
import unittest
from types import SimpleNamespace
from unittest import mock

from bot import llm, oneshot


def reply(text, reason):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason=reason)])


class CutOff(unittest.TestCase):
    def complete(self, *replies):
        with mock.patch.object(oneshot, "_call_chat", side_effect=replies), mock.patch.object(oneshot.time, "sleep"):
            return oneshot.complete("x")

    def test_tries_again_then_falls_back(self):
        half = reply("the matthias lubberts", "length")
        self.assertEqual(self.complete(half, reply("all of it", "stop")), "all of it")
        self.assertIsNone(self.complete(half, half))

    def test_the_cap_leaves_room_for_reasoning(self):
        client = mock.MagicMock()
        with mock.patch.object(llm.state, "client", client):
            llm._call_chat([], max_tokens=100)
        sent = client.chat.completions.with_raw_response.create.call_args.kwargs["max_tokens"]
        self.assertEqual(sent, 100 + llm.REASONING_HEADROOM)


if __name__ == "__main__":
    unittest.main()
