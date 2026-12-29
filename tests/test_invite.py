"""bot/invite.py: the one-off timed mass invite."""
import datetime
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from bot import invite, state

CHANNEL = "CWATCHED"


class _Refused(Exception):
    def __init__(self, error, errors=None, headers=None):
        self.response = mock.Mock(headers=headers or {})
        self.response.get = {"error": error, "errors": errors}.get


class Invite(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.client = mock.Mock()
        self.client.conversations_invite.return_value = {"ok": True}
        self.sleeps = []
        for p in (
            mock.patch.object(state, "app", mock.Mock(client=self.client)),
            mock.patch.object(state, "AUTH_USER_ID", "UNOODLE"),
            mock.patch.object(config, "DATA_DIR", Path(self.dir.name)),
            mock.patch.object(config, "INVITE_DONE_PATH", Path(self.dir.name) / "invite_done.json"),
            mock.patch.object(config, "INVITE_CHANNEL_ID", CHANNEL),
            mock.patch.object(config, "LOGS_CHANNEL_ID", "CLOGS"),
            mock.patch.object(config, "INVITE_AT", "2026-12-23 15:05"),
            mock.patch.object(config, "INVITE_USERS", ",".join(f"U{i}" for i in range(12))),
            mock.patch.object(invite.time, "sleep", side_effect=self.sleeps.append),
        ):
            p.start()
            self.addCleanup(p.stop)

    def run_at(self, hour, minute):
        now = datetime.datetime(2026, 12, 23, hour, minute, tzinfo=invite.AMSTERDAM)
        with mock.patch.object(invite.datetime, "datetime", wraps=datetime.datetime) as dt:
            dt.now.return_value = now
            invite.run()

    def batches(self):
        return [c.kwargs["users"].split(",") for c in self.client.conversations_invite.call_args_list]

    def logged(self):
        return [c.kwargs["text"] for c in self.client.chat_postMessage.call_args_list]

    def test_everyone_is_invited_in_small_batches_with_pauses(self):
        self.run_at(15, 5)
        self.assertEqual([len(b) for b in self.batches()], [5, 5, 2])
        self.assertEqual(sum(self.batches(), []), [f"U{i}" for i in range(12)])
        for call in self.client.conversations_invite.call_args_list:
            self.assertEqual(call.kwargs["channel"], CHANNEL)
            self.assertTrue(call.kwargs["force"])
        self.assertEqual(self.sleeps, [invite.BATCH_PAUSE_SECONDS] * 2)
        self.assertEqual(self.logged(), [f"invited 12 people to <#{CHANNEL}> :yay:"])

    def test_it_only_ever_happens_once(self):
        self.run_at(15, 5)
        self.run_at(15, 30)  # a restart later that day
        self.assertEqual(self.client.conversations_invite.call_count, 3)

    def test_a_container_that_starts_much_later_invites_nobody(self):
        self.run_at(23, 0)
        self.client.conversations_invite.assert_not_called()

    def test_a_little_late_still_goes_out(self):
        self.run_at(15, 40)
        self.assertEqual(self.client.conversations_invite.call_count, 3)

    def test_unset_is_off(self):
        for name in ("INVITE_AT", "INVITE_USERS"):
            with mock.patch.object(config, name, ""):
                self.run_at(15, 5)
        with mock.patch.object(config, "INVITE_AT", "tomorrow-ish"):
            self.run_at(15, 5)
        self.client.conversations_invite.assert_not_called()

    def test_duplicates_and_noodle_itself_are_left_out(self):
        with mock.patch.object(config, "INVITE_USERS", "UA, UB,UA,UNOODLE,,UC"):
            self.assertEqual(invite.users(), ["UA", "UB", "UC"])

    def test_people_already_in_or_not_invitable_do_not_stop_the_rest(self):
        self.client.conversations_invite.side_effect = [
            {"ok": True, "errors": [{"user": "U1", "ok": False, "error": "already_in_channel"}]},
            _Refused("cant_invite", [{"user": "U7", "ok": False, "error": "cant_invite"}]),
            _Refused("already_in_channel"),  # a whole batch refused, no per-user list
        ]
        self.run_at(15, 5)
        self.assertEqual(self.client.conversations_invite.call_count, 3)
        (line,) = self.logged()
        self.assertIn("invited 8 people", line)
        self.assertIn("(3 were already in it)", line)
        self.assertIn("<@U7> (cant_invite)", line)

    def test_a_rate_limit_waits_and_tries_that_batch_once_more(self):
        limited = _Refused("ratelimited", headers={"Retry-After": "7"})
        self.client.conversations_invite.side_effect = [limited, {"ok": True}, limited, limited, {"ok": True}]
        self.run_at(15, 5)
        self.assertEqual(self.client.conversations_invite.call_count, 5)  # never a third try
        self.assertEqual(self.sleeps.count(7), 2)
        self.assertIn("invited 7 people", self.logged()[0])
        self.assertIn("(ratelimited)", self.logged()[0])


if __name__ == "__main__":
    unittest.main()
