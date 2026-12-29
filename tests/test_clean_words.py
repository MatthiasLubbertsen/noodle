"""words noodle must never write (bot/clean_words.py). real incident, dec 18: the admin
watcher's promotion dm went out as "damn, getting a key to the kingdom? behave yourself now."."""
import logging
import threading
import types
import unittest
from types import SimpleNamespace
from unittest import mock

import config
from bot import admin_watch, clean_words, handlers, llm, oneshot, scheduler, state
from bot.clean_words import find_banned, scrub
from slack_sdk import WebClient
from tests.fake_slack import FakeSlack, wait_for

INCIDENT = "damn, getting a key to the kingdom? behave yourself now."
CLEAN = "getting a key to the kingdom? behave yourself now."


def resp(content, tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content=content, tool_calls=tool_calls), finish_reason="stop")])


class FindBanned(unittest.TestCase):
    def test_caught(self):
        for text in [
            "damn", "Damn it", "DAMN", "dammit", "damned", "goddamn", "goddammit", "d*mn", "d@mn",
            "daaamn", "dmn", "darn", "dang", "hell", "HELL", "hellish", "hella cold", "h3ll",
            "h*ll", "what the heck", "hel", "oh my god", "OMG", "omggg", "ong", "on god", "gosh",
            "jeez", "geez", "jesus", "christ", "lord", "for god's sake", "holy cow",
            "good heavens", "verdomme",
        ]:
            with self.subTest(text=text):
                self.assertTrue(find_banned(text), text)

    def test_ordinary_words_pass(self):
        text = ("hello shell he'll we'll merry christmas christian amsterdam damage a dam good "
                "goodness godot helium hellenic holiday holy grail heavens above dangerous darning")
        self.assertEqual(find_banned(text), [])

    def test_urls_and_mentions_ignored(self):
        self.assertEqual(find_banned("see https://example.com/hell-yeah and <@U1|godfrey>"), [])
        self.assertEqual(find_banned("<https://example.com/hell|the repo>"), [])
        self.assertEqual(find_banned("<https://example.com|hell of a page>"), ["hell"])


class Scrub(unittest.TestCase):
    def test_incident(self):
        self.assertEqual(scrub(INCIDENT), CLEAN)

    def test_rewrites(self):
        cases = {
            "what the hell is that": "what is that",
            "hell yeah lets go": "yeah lets go",
            "hell no": "no",
            "that's cool as hell.": "that's cool.",
            "nice. damn, okay": "nice. okay",
            "pretty cool, damn.": "pretty cool.",
            "oh my god you did it": "wow you did it",
            "for god's sake matthias": "matthias",
            "thank god it's friday": "luckily it's friday",
            "d*mn that's neat": "that's neat",
            "it's hella cold": "it's cold",
            "goddammit, again?": "again?",
            "jeez, fine": "fine",
            "a hell of a day": "quite a day",
            "darn it, i forgot": "i forgot",
            "so (damn) ok": "so ok",
            "line one\ndamn!\nline two": "line one\nline two",
            "damn": "",
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                out = scrub(text)
                self.assertEqual(out, want)
                self.assertEqual(find_banned(out), [])

    def test_clean_text_untouched(self):
        text = "hello  there,\n\n*shell* tips: `ls -la`  (two spaces kept) <@U1|godfrey>"
        self.assertIs(scrub(text), text)

    def test_link_label_scrubbed_url_kept(self):
        out = scrub("look: <https://example.com/hell|damn good page> ok")
        self.assertEqual(out, "look: <https://example.com/hell|good page> ok")

    def test_slack_format_scrubs(self):
        from bot.slack_text import _clean_reply, slack_format

        self.assertEqual(slack_format(INCIDENT), CLEAN)
        self.assertEqual(_clean_reply("<think>damn</think>hell yeah, done"), "yeah, done")


class ChatLoop(unittest.TestCase):
    def run_ask(self, responses):
        calls = []

        def fake_chat(messages, **kw):
            calls.append(messages)
            return responses[len(calls) - 1]

        with mock.patch.object(state, "SYSTEM_PROMPT", "x"), \
             mock.patch("bot.llm._call_chat", side_effect=fake_chat), \
             mock.patch("bot.llm.available_tools", return_value=[]), \
             mock.patch("bot.llm._remember"), \
             mock.patch("bot.llm.load_assistant_replies", return_value=[]):
            state.MEMORY.pop("dm:swear", None)
            out = llm.ask_noodle("dm:swear", "i'm admin now", user_id=config.USER_ID)
        return out, calls

    def test_retries_without_the_word(self):
        out, calls = self.run_ask([resp(INCIDENT), resp("look at you, admin now. behave.")])
        self.assertEqual(out, "look at you, admin now. behave.")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][-1], {"role": "system", "content": clean_words.RETRY_NOTE})
        # the bad first try never made it into the conversation
        self.assertNotIn("damn", str(state.MEMORY["dm:swear"]))

    def test_second_slip_is_scrubbed(self):
        out, calls = self.run_ask([resp(INCIDENT), resp("hell yeah, admin. behave.")])
        self.assertEqual(out, "yeah, admin. behave.")
        self.assertEqual(len(calls), 2)


class OneShot(unittest.TestCase):
    def run_complete(self, replies):
        with mock.patch.object(state, "SYSTEM_PROMPT", "x"), \
             mock.patch("bot.oneshot._call_chat", side_effect=[resp(r) for r in replies]) as chat, \
             mock.patch("bot.oneshot.time.sleep"):
            return oneshot.complete("matthias got promoted"), chat

    def test_retries_without_the_word(self):
        out, chat = self.run_complete([INCIDENT, "admin now? behave yourself."])
        self.assertEqual(out, "admin now? behave yourself.")
        self.assertEqual(chat.call_count, 2)
        self.assertEqual(chat.call_args_list[1][0][0][-1]["content"], clean_words.RETRY_NOTE)

    def test_second_slip_is_scrubbed(self):
        out, chat = self.run_complete([INCIDENT, INCIDENT])
        self.assertEqual(out, CLEAN)
        self.assertEqual(chat.call_count, 2)


class FakeSlackCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSlack().start()
        self.addCleanup(self.fake.stop)
        state.app = types.SimpleNamespace(client=WebClient(token="xoxp-fake", base_url=self.fake.api_url))
        state.AUTH_USER_ID = "UNOODLE"
        state.MENTION_IDS = {"UNOODLE"}
        for name in ("MEMORY", "LAST_UNPROMPTED_REPLY", "CONV_LOCKS", "LAST_REPLY"):
            setattr(state, name, {})
        state.PARTICIPATING_THREADS = set()
        self._baseline = set(threading.enumerate())
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        for p in [
            mock.patch.object(config, "CHUNK_DELAY_SECONDS", 0),
            mock.patch("bot.directory._get_json", return_value=None),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def settle(self):
        for t in threading.enumerate():
            if t not in self._baseline and t is not threading.current_thread():
                t.join(2)


class PostedToSlack(FakeSlackCase):
    def test_dm_reply_never_posts_the_word(self):
        """even if the model's reply skipped every other check, what reaches slack is clean."""
        with mock.patch.object(handlers, "ask_noodle", return_value=INCIDENT), \
             mock.patch.object(handlers, "typing", lambda *a, **k: mock.MagicMock()), \
             mock.patch.object(handlers.mute, "stop_by_model", return_value=False):
            handlers.handle_message({"user": config.USER_ID, "channel": "D111", "channel_type": "im",
                                     "text": "i'm admin now", "ts": "1700000000.000100"})
            self.assertTrue(wait_for(self.fake.posted))
            self.settle()
        self.assertEqual(self.fake.posted(), [("D111", CLEAN, None)])

    def test_promotion_dm_is_clean(self):
        """the dec 18 path: admin watcher -> one-off completion -> scheduled dm."""
        with mock.patch.object(state, "SYSTEM_PROMPT", "x"), \
             mock.patch("bot.oneshot._call_chat", side_effect=[resp(INCIDENT), resp(INCIDENT)]), \
             mock.patch("bot.admin_watch.remember_facts"), \
             mock.patch("bot.scheduler.append_message_async"):
            scheduler._post_dm(admin_watch.compose_message("member", "admin"))
        self.assertEqual(self.fake.posted(), [(config.USER_ID, CLEAN, None)])

    def test_hand_written_dm_is_scrubbed_too(self):
        with mock.patch("bot.scheduler.append_message_async"):
            scheduler._post_dm("heads up: uptime kuma is down, damn.")
        self.assertEqual(self.fake.posted(), [(config.USER_ID, "heads up: uptime kuma is down.", None)])


if __name__ == "__main__":
    unittest.main()
