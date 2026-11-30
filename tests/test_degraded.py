"""what noodle sends while the ai provider is down.

the greeting api (which doesn't need the model at all), the procedural
sentences that stand in for a scheduled message, and the retry that has to be
spent before any of that is allowed to fire.
"""
import datetime
import unittest
import urllib.error
from unittest import mock

from bot import greeting, morning, oneshot, phrasebook, stats, weekly, wrapup
from bot.tz import AMSTERDAM_TZ

NOW = datetime.datetime(2026, 11, 30, 8, 30, tzinfo=AMSTERDAM_TZ)


def api(**over):
    body = {
        "greeting": "and we're back, matthias",
        "period": "morning",
        "local_time": "08:30",
        "timezone": "Europe/Amsterdam",
    }
    body.update(over)
    return body


class GreetingApi(unittest.TestCase):
    def test_the_timezone_goes_out_as_tz(self):
        # the api only honours `tz`; a `timezone=` parameter is ignored and it falls
        # back to the caller's ip - which, from a server, is the wrong side of the day
        with mock.patch.object(greeting, "get_json", return_value=api()) as get:
            self.assertEqual(greeting.fetch(NOW), "and we're back, matthias")
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["tz"], "Europe/Amsterdam")
        self.assertEqual(params["name"], "matthias")

    def test_an_answer_for_the_wrong_hour_is_refused(self):
        with mock.patch.object(greeting, "get_json", return_value=api(local_time="23:05")):
            self.assertIsNone(greeting.fetch(NOW))

    def test_an_hour_of_slack_is_allowed(self):
        for local in ("08:30", "09:01", "07:58"):
            with mock.patch.object(greeting, "get_json", return_value=api(local_time=local)):
                self.assertIsNotNone(greeting.fetch(NOW), local)

    def test_a_dead_api_is_not_an_error(self):
        with mock.patch.object(greeting, "get_json", side_effect=urllib.error.URLError("down")):
            self.assertIsNone(greeting.fetch(NOW))

    def test_junk_bodies_are_refused(self):
        for body in (None, {}, {"greeting": ""}, {"greeting": "x" * 200}, "not json"):
            with mock.patch.object(greeting, "get_json", return_value=body):
                self.assertIsNone(greeting.fetch(NOW), body)

    def test_the_opener_falls_back_to_the_local_word(self):
        with mock.patch.object(greeting, "fetch", return_value=None):
            self.assertEqual(morning.opener(NOW), "good morning!")
        with mock.patch.object(greeting, "fetch", return_value="morning, you"):
            self.assertEqual(morning.opener(NOW), "morning, you")


class Retries(unittest.TestCase):
    """the procedural fallback only fires once the model has had its retries."""

    def call(self, side_effect, client=mock.sentinel.built):
        with mock.patch("bot.oneshot._call_chat", side_effect=side_effect) as chat, \
                mock.patch("bot.oneshot.time.sleep"), \
                mock.patch("bot.state.client", client), \
                mock.patch("bot.state.SYSTEM_PROMPT", "be noodle"):
            return oneshot.complete("say hi"), chat

    def reply(self, text):
        return mock.Mock(choices=[mock.Mock(message=mock.Mock(content=text))])

    def test_a_transient_failure_is_retried_once_and_can_succeed(self):
        text, chat = self.call([TimeoutError("boom"), self.reply("hi")])
        self.assertEqual(text, "hi")
        self.assertEqual(chat.call_count, 2)

    def test_both_attempts_failing_gives_up(self):
        text, chat = self.call([TimeoutError("boom"), TimeoutError("boom")])
        self.assertIsNone(text)
        self.assertEqual(chat.call_count, 2)

    def test_a_4xx_is_not_retried(self):
        # out of credit, a rejected request: the second try would be refused too
        broke = Exception("payment required")
        broke.status_code = 402
        text, chat = self.call([broke, self.reply("hi")])
        self.assertIsNone(text)
        self.assertEqual(chat.call_count, 1)

    def test_no_client_is_not_retried(self):
        # nothing is built yet, so there is nothing a second attempt could reach
        text, chat = self.call([TimeoutError("boom"), self.reply("hi")], client=None)
        self.assertIsNone(text)
        self.assertEqual(chat.call_count, 1)


class Phrasebook(unittest.TestCase):
    def lines(self, fn, n=60):
        return [fn() for _ in range(n)]

    def test_it_sounds_like_noodle(self):
        for line in self.lines(phrasebook.note):
            self.assertEqual(line, line.lower(), line)  # lowercase only, like the persona
            self.assertTrue(line.endswith("."), line)

    def test_it_stays_short(self):
        for line in self.lines(phrasebook.note):
            self.assertLessEqual(len(line), 70, line)

    def test_it_is_not_the_same_line_every_day(self):
        self.assertGreater(len(set(self.lines(phrasebook.aside, 200))), 10)

    def test_no_model_is_involved(self):
        with mock.patch("bot.oneshot._call_chat", side_effect=AssertionError("called the model")):
            phrasebook.note()
            phrasebook.with_facts("the weather", "12c, rain")
            phrasebook.greeting("good morning!")

    def test_facts_survive_intact(self):
        facts = "- slack messages sent today: 95\n- tracks played today: 41"
        for line in self.lines(lambda: phrasebook.with_facts("today by the numbers", facts)):
            self.assertIn(facts, line)
            self.assertLess(len(line.split("\n")[0]), 80, line)  # the prose stays one short line

    def test_a_greeting_still_greets(self):
        for line in self.lines(lambda: phrasebook.greeting("and we're back, matthias")):
            self.assertTrue(line.startswith("and we're back, matthias - "), line)


class ScheduledFallbacks(unittest.TestCase):
    """every scheduled message still goes out, carrying whatever facts it had."""

    def setUp(self):
        p = mock.patch("bot.oneshot.complete", return_value=None)  # the model is down
        p.start()
        self.addCleanup(p.stop)
        for module in (morning, stats, weekly, wrapup):
            q = mock.patch.object(module, "complete", return_value=None)
            q.start()
            self.addCleanup(q.stop)

    def test_the_morning_greeting_still_greets(self):
        with mock.patch.object(morning, "fun_holidays_today", return_value=[]), \
                mock.patch.object(morning, "today_nl", return_value=None), \
                mock.patch.object(greeting, "fetch", return_value="rise and shine, matthias"):
            text = morning.build_greeting_message()
        self.assertTrue(text.startswith("rise and shine, matthias"), text)
        self.assertNotIn("trouble putting today's update together", text)
        self.assertLessEqual(len(text), 110, text)

    def test_the_weather_still_carries_the_forecast(self):
        with mock.patch.object(morning, "morning_weather_facts", return_value="home: 7c, rain"), \
                mock.patch.object(morning, "remember_facts"):
            text = morning.build_weather_message()
        self.assertIn("home: 7c, rain", text)

    def test_the_news_still_carries_the_links(self):
        articles = [{"title": "a thing happened", "link": "https://news.hackclub.com/a"}]
        with mock.patch.object(morning, "unread_articles", return_value=articles), \
                mock.patch.object(morning, "remember_facts"):
            text = morning.build_news_message()
        self.assertIn("https://news.hackclub.com/a", text)

    def test_the_wrapup_still_carries_the_numbers(self):
        with mock.patch.object(wrapup, "messages_sent_today", return_value=95), \
                mock.patch.object(wrapup, "average_fact", return_value=""), \
                mock.patch.object(wrapup.github, "configured", return_value=False), \
                mock.patch.object(wrapup.lastfm, "scrobbles_today", return_value=41), \
                mock.patch.object(wrapup, "remember_facts"):
            text = wrapup.build_wrapup_message()
        self.assertIn("slack messages sent today: 95", text)
        self.assertIn("tracks played today: 41", text)

    def test_the_weekly_journal_says_the_recaps_are_safe(self):
        entries = [
            {"created_at": "2026-11-28T20:00:00+01:00", "content": "- a"},
            {"created_at": "2026-11-29T20:00:00+01:00", "content": "- b"},
        ]
        with mock.patch.object(weekly, "load_kind_between", return_value=entries):
            text = weekly.build_journal_recap()
        self.assertIn("2", text)
        self.assertIn("journal", text)
        self.assertNotIn("- a", text)  # his own week is not pasted back at him

    def test_the_daily_recap_reply_still_states_the_count(self):
        with mock.patch.object(stats, "messages_sent_on", return_value=95), \
                mock.patch.object(stats, "average_fact", return_value=""), \
                mock.patch.object(stats, "is_late", return_value=False), \
                mock.patch.object(stats, "recap_date", return_value=NOW.date()):
            text = stats.build_daily_summary("U1", "1.0")
        self.assertTrue(text.startswith("95 messages today - "), text)


if __name__ == "__main__":
    unittest.main()
