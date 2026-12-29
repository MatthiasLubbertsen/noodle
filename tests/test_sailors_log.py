"""noodle's own sailor's log: subscriptions from his dm, and the hourly posts."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from bot import channels, hackatime, hackatime_watch, sailors_log, scheduler, tools

DM = {"is_dm": True, "channel": "D1"}
A, B, OWN, LOGS = "C0AAAAAAA", "C0BBBBBBB", "C0OWNOWNO", "C0LOGSLOG"
TOTALS = {"melon": 3600.0, "noodle": 7200.0, "noodle-site": 60.0}


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for p in (
            mock.patch.object(config, "DATA_DIR", Path(d.name)),
            mock.patch.object(config, "SAILORS_LOG_PATH", Path(d.name) / "sailors_log.json"),
            mock.patch.object(config, "MATTHIAS_DAY_CHANNEL_ID", OWN),
            mock.patch.object(config, "LOGS_CHANNEL_ID", LOGS),
            mock.patch.object(hackatime, "project_totals", return_value=TOTALS),
            mock.patch.object(channels, "_membership", return_value=(True, False)),
        ):
            p.start()
            self.addCleanup(p.stop)

    def sub(self, channel, *projects, action="subscribe"):
        return sailors_log.manage({"action": action, "channel": channel, "projects": list(projects)})


class Subscriptions(Base):
    def test_all_or_specific_projects(self):
        self.sub(f"<#{A}|a>")
        self.sub(B, "Melon")
        self.assertEqual(sailors_log.channels_for("melon"), [A, B])
        self.assertEqual(sailors_log.channels_for("noodle"), [A])

    def test_naming_projects_adds_and_narrows(self):
        self.sub(A)
        self.sub(A, "melon")
        self.assertEqual(sailors_log.channels_for("noodle"), [])
        self.sub(A, "noodle")
        self.assertEqual(sailors_log.channels_for("noodle"), [A])
        self.assertEqual(sailors_log.channels_for("melon"), [A])

    def test_unknown_project_saves_nothing(self):
        out = self.sub(A, "melon", "site")
        self.assertIn("noodle-site", out)
        self.assertFalse(config.SAILORS_LOG_PATH.exists())

    def test_channel_name_instead_of_id_is_refused(self):
        self.assertIn("nothing was changed", self.sub("#general-chat"))

    def test_private_channel_needs_an_invite(self):
        with mock.patch.object(channels, "_membership", return_value=(False, True)), \
                mock.patch.object(channels, "join") as join:
            self.assertIn("invite", self.sub(A))
        join.assert_not_called()
        self.assertFalse(config.SAILORS_LOG_PATH.exists())

    def test_public_channel_is_joined(self):
        with mock.patch.object(channels, "_membership", return_value=(False, False)), \
                mock.patch.object(channels, "join", return_value="joined") as join:
            self.sub(A)
        join.assert_called_once_with(A)
        self.assertEqual(sailors_log.channels_for("melon"), [A])

    def test_unsubscribe(self):
        self.sub(A, "melon", "noodle")
        self.sub(A, "MELON", action="unsubscribe")
        self.assertEqual(sailors_log.channels_for("melon"), [])
        self.assertEqual(sailors_log.channels_for("noodle"), [A])
        self.sub(A, "noodle", action="unsubscribe")  # the last one: the channel is gone, not "all"
        self.assertEqual(sailors_log.channels_for("noodle"), [])
        self.sub(B)
        self.assertIn("nothing was changed", self.sub(B, "melon", action="unsubscribe"))
        self.sub(B, action="unsubscribe")
        self.assertIn("no channels", sailors_log.manage({"action": "list"}))

    def test_broken_file_is_not_overwritten(self):
        config.SAILORS_LOG_PATH.write_text("{oops")
        self.assertIn("failed", self.sub(A))
        self.assertEqual(config.SAILORS_LOG_PATH.read_text(), "{oops")


class Guards(Base):
    def call(self, prompt="sailors log this", user=None, origin=DM, action="subscribe"):
        return tools.run_tool("sailors_log", {"action": action, "channel": A}, user_prompt=prompt,
                              user_id=user or config.USER_ID, origin=origin)

    def test_only_him_only_dm_only_when_asked(self):
        self.assertIn("only matthias", self.call(user="UOTHER"))
        self.assertIn("dm", self.call(origin={"is_dm": False, "channel": A}))
        self.assertIn("doesn't ask", self.call(prompt="lol nice"))
        self.assertEqual(sailors_log.channels_for("melon"), [])
        self.assertIn("saved", self.call())


class Posting(Base):
    def check(self, before, hours, fail=()):
        sent = []

        def deliver(channel, thread, text):
            if channel in fail:
                raise RuntimeError("not_in_channel")
            sent.append((channel, text))

        with mock.patch.object(hackatime_watch, "new_milestones", return_value=[("melon", before, hours)]), \
                mock.patch.object(sailors_log, "compose", side_effect=lambda n, h, to_him: "you" if to_him else "hour") as compose, \
                mock.patch.object(scheduler, "_deliver", side_effect=deliver), \
                mock.patch.object(scheduler.watch, "_log", side_effect=lambda t: sent.append((LOGS, "log"))):
            scheduler._check_hackatime()
        self.assertLessEqual(compose.call_count, 2)  # logs channel + everyone else
        return sent

    def test_no_subscriptions_is_only_the_log_line(self):
        self.assertEqual(self.check(3, 4), [(LOGS, "log")])
        self.assertEqual(self.check(4, 5), [(LOGS, "log")])  # nothing special every 5 hours

    def test_hourly_post_only_where_subscribed(self):
        self.sub(A, "melon")
        self.sub(B, "noodle")
        self.assertEqual(self.check(3, 4), [(LOGS, "log"), (A, "hour")])

    def test_no_double_messages(self):
        self.sub(OWN)
        self.sub(LOGS)
        self.assertEqual(self.check(3, 4), [(OWN, "hour"), (LOGS, "you")])

    def test_one_failing_channel_does_not_stop_the_rest(self):
        self.sub(A)
        self.sub(B)
        self.assertIn((B, "hour"), self.check(3, 4, fail={A}))


class Compose(unittest.TestCase):
    def write(self, reply, hours=7):
        with mock.patch.object(sailors_log, "complete", return_value=reply):
            return sailors_log.compose("melon", hours)

    def test_keeps_the_models_words_or_falls_back(self):
        self.assertEqual(self.write("7 hours into melon, send help"), "7 hours into melon, send help")
        for bad in (None, "17 hours on melon", "7 hours of something"):
            self.assertEqual(self.write(bad), "matthias is at 7h on melon now")

    def test_talks_to_him_in_the_logs_channel(self):
        with mock.patch.object(sailors_log, "complete", return_value=None) as complete:
            self.assertEqual(sailors_log.compose("melon", 7, True), "you're at 7h on melon now")
            self.assertIn("only reader", complete.call_args[0][0])
            sailors_log.compose("melon", 7)
            self.assertNotIn("only reader", complete.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
