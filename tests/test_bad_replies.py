"""fixes for bad noodle messages found in his dm (nov 20 - dec 8)."""
import time
import unittest
from unittest import mock

from bot import almanac, github_watch, morning, oneshot, wrapup


class GreetingTests(unittest.TestCase):
    def setUp(self):
        # no live greeting api: the opener falls back to the local word
        p = mock.patch("bot.morning.greeting.fetch", return_value=None)
        p.start()
        self.addCleanup(p.stop)

    def test_no_day_no_mention_of_it(self):
        with mock.patch("bot.morning.fun_holidays_today", return_value=[]), \
             mock.patch("bot.morning.today_nl", return_value=None), \
             mock.patch("bot.morning.complete") as ask:
            out = morning.build_greeting_message()
        self.assertNotIn("holiday", out)
        ask.assert_not_called()

    def test_announcing_nothing_special_is_swapped_for_the_opener(self):
        with mock.patch("bot.morning.fun_holidays_today", return_value=["World Soil Day"]), \
             mock.patch("bot.morning.today_nl", return_value=None), \
             mock.patch("bot.morning.complete", return_value="good morning! no holidays worth mentioning today."):
            out = morning.build_greeting_message()
        self.assertNotIn("holiday", out)

    def test_model_down_has_no_apology(self):
        with mock.patch("bot.morning.fun_holidays_today", return_value=["World Soil Day"]), \
             mock.patch("bot.morning.today_nl", return_value=None), \
             mock.patch("bot.morning.complete", return_value=None):
            out = morning.build_greeting_message()
        self.assertNotIn("sorry", out)
        self.assertNotIn("trouble", out)

    def test_real_greeting_kept(self):
        with mock.patch("bot.morning.fun_holidays_today", return_value=["World Soil Day"]), \
             mock.patch("bot.morning.today_nl", return_value=None), \
             mock.patch("bot.morning.complete", return_value="morning, it's world soil day."):
            self.assertEqual(morning.build_greeting_message(), "morning, it's world soil day.")


class AlmanacTests(unittest.TestCase):
    def test_other_countries_days_dropped(self):
        data = {"holidays": [{"text": "Armed Forces Day (Bangladesh)"}, {"text": "World Television Day"},
                             {"text": "Sinterklaas (Netherlands)"}, {"text": "Doctors' Day (Cuba)"}]}
        with mock.patch("bot.almanac._get_json", return_value=data):
            self.assertEqual(almanac.fun_holidays_today(), ["World Television Day", "Sinterklaas (Netherlands)"])


class WrapupFallbackTests(unittest.TestCase):
    def test_fallback_is_a_sentence(self):
        with mock.patch("bot.wrapup.messages_sent_today", return_value=34), \
             mock.patch("bot.wrapup.average_per_day", return_value=56.2), \
             mock.patch("bot.wrapup.github.configured", return_value=False), \
             mock.patch("bot.wrapup.lastfm.scrobbles_today", return_value=66), \
             mock.patch("bot.wrapup.remember_facts"), \
             mock.patch("bot.wrapup.complete", return_value=None):
            out = wrapup.build_wrapup_message()
        self.assertEqual(out, "day's done: 34 slack messages today (you usually send about 56) and 66 tracks played.")


class OneMessageTests(unittest.TestCase):
    def test_blank_lines_collapsed(self):
        self.assertEqual(oneshot.one_message("new prs:\n\n- a\n- b\n\nboth open"), "new prs:\n- a\n- b\nboth open")

    def test_none_passes(self):
        self.assertIsNone(oneshot.one_message(None))


class CiRepeatTests(unittest.TestCase):
    def _n(self, id_, updated):
        return {"id": id_, "reason": "ci_activity", "updated_at": updated, "repository": {"full_name": "a/b"},
                "subject": {"title": "CI workflow run failed for main branch", "type": "CheckSuite", "url": None}}

    def test_same_failure_twice_within_hours_is_one_dm(self):
        seen = {}
        with mock.patch("bot.github_watch._save_seen", side_effect=lambda s: seen.update(s)):
            self.assertFalse(github_watch._ci_repeat(self._n("1", "t1"), seen))
            self.assertTrue(github_watch._ci_repeat(self._n("1", "t2"), seen))
            seen["ci:a/b:CI workflow run failed for main branch"] = time.time() - 4 * 3600
            self.assertFalse(github_watch._ci_repeat(self._n("1", "t3"), seen))


if __name__ == "__main__":
    unittest.main()
