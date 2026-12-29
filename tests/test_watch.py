"""bot/watch.py: the join ephemeral with its opt-in button, the old auto-add mode, and the button itself."""
import threading
import unittest
from unittest import mock

import config
from bot import state, usergroups, watch

CHANNEL = "CWATCHED"
GROUP = "SGROUP"
NOODLE = "UNOODLE"


class _Base(unittest.TestCase):
    def setUp(self):
        self.client = mock.Mock()
        patches = [
            mock.patch.object(state, "app", mock.Mock(client=self.client)),
            mock.patch.object(state, "AUTH_USER_ID", NOODLE),
            mock.patch.object(config, "WATCHED_CHANNEL_ID", CHANNEL),
            mock.patch.object(config, "LOGS_CHANNEL_ID", "CLOGS"),
            mock.patch.object(config, "MATTHIAS_DAY_GROUP_ID", GROUP),
            mock.patch.object(config, "JOIN_GROUP_MODE", "button"),
            mock.patch.object(config, "JOIN_EPHEMERAL_MESSAGE", "hey {user}, welcome!"),
            mock.patch.object(config, "JOIN_BUTTON_LABEL", "ping me"),
            mock.patch.object(config, "JOIN_BUTTON_ADDED_MESSAGE", "added"),
            mock.patch.object(config, "JOIN_BUTTON_ALREADY_MESSAGE", "already in"),
            mock.patch.object(config, "JOIN_BUTTON_FAILED_MESSAGE", "failed"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        watch._recent_joins.clear()

    def logged(self):
        return [c.kwargs["text"] for c in self.client.chat_postMessage.call_args_list]


class Join(_Base):
    def join(self, user="UNEW", channel=CHANNEL):
        watch.handle_member_joined_channel({"channel": channel, "user": user})

    def test_joining_adds_nobody_and_the_ephemeral_has_the_button(self):
        with mock.patch.object(watch, "ensure_member") as ensure:
            self.join()
            ensure.assert_not_called()
        self.client.usergroups_users_update.assert_not_called()
        kwargs = self.client.chat_postEphemeral.call_args.kwargs
        self.assertEqual((kwargs["channel"], kwargs["user"]), (CHANNEL, "UNEW"))
        self.assertEqual(kwargs["text"], "hey <@UNEW>, welcome!")  # fallback stays
        section, actions = kwargs["blocks"]
        self.assertEqual(section["text"]["text"], "hey <@UNEW>, welcome!")
        (button,) = actions["elements"]
        self.assertEqual(button["action_id"], watch.JOIN_GROUP_ACTION)
        self.assertEqual(button["text"]["text"], "ping me")
        self.assertNotIn("value", button)  # nothing in the button says who to add

    def test_the_log_line_no_longer_claims_they_were_added(self):
        self.join()
        self.assertEqual(self.logged(), [f"<@UNEW> joined <#{CHANNEL}> :yay:"])

    def test_auto_mode_still_adds_on_join_without_a_button(self):
        with mock.patch.object(config, "JOIN_GROUP_MODE", "auto"), \
                mock.patch.object(watch, "ensure_member", return_value="added") as ensure:
            self.join()
            ensure.assert_called_once_with(GROUP, "UNEW")
        self.assertIn("got added to the ping group", self.logged()[0])
        kwargs = self.client.chat_postEphemeral.call_args.kwargs
        self.assertNotIn("blocks", kwargs)
        self.assertEqual(kwargs["text"], "hey <@UNEW>, welcome!")

    def test_no_welcome_text_still_offers_the_button(self):
        with mock.patch.object(config, "JOIN_EPHEMERAL_MESSAGE", ""):
            self.join()
        kwargs = self.client.chat_postEphemeral.call_args.kwargs
        self.assertEqual(kwargs["text"], "ping me")
        self.assertEqual([b["type"] for b in kwargs["blocks"]], ["actions"])

    def test_no_group_means_a_plain_welcome(self):
        with mock.patch.object(config, "MATTHIAS_DAY_GROUP_ID", ""):
            self.join()
        self.assertNotIn("blocks", self.client.chat_postEphemeral.call_args.kwargs)

    def test_a_long_label_is_cut_to_what_slack_accepts(self):
        with mock.patch.object(config, "JOIN_BUTTON_LABEL", "x" * 200):
            self.join()
        button = self.client.chat_postEphemeral.call_args.kwargs["blocks"][-1]["elements"][0]
        self.assertEqual(len(button["text"]["text"]), 75)

    def test_the_same_join_delivered_twice_is_welcomed_once(self):
        self.join()
        self.join()  # slack redelivered the event
        self.assertEqual(self.client.chat_postEphemeral.call_count, 1)
        self.assertEqual(len(self.logged()), 1)
        with mock.patch.object(watch.time, "monotonic", return_value=watch.time.monotonic() + watch.JOIN_DEDUP_SECONDS + 1):
            self.join()  # left and came back later
        self.assertEqual(self.client.chat_postEphemeral.call_count, 2)

    def test_other_channels_and_noodle_itself_are_ignored(self):
        self.join(channel="COTHER")
        self.join(user=NOODLE)
        self.client.chat_postEphemeral.assert_not_called()
        self.client.chat_postMessage.assert_not_called()

    def test_one_failed_joiner_does_not_break_the_next(self):
        self.client.chat_postEphemeral.side_effect = [RuntimeError("ratelimited"), None]
        self.client.chat_postMessage.side_effect = [RuntimeError("ratelimited"), None]
        self.join("UONE")  # must not raise
        self.join("UTWO")
        self.assertEqual(self.client.chat_postEphemeral.call_count, 2)  # one try each, no retries
        self.assertEqual(self.client.chat_postEphemeral.call_args.kwargs["user"], "UTWO")


class Button(_Base):
    def click(self, result, user="UCLICK", body=None):
        ack, respond = mock.Mock(), mock.Mock()
        body = body or {"user": {"id": user}, "channel": {"id": CHANNEL},
                        "actions": [{"action_id": watch.JOIN_GROUP_ACTION, "value": "USOMEONEELSE"}]}
        with mock.patch.object(watch, "ensure_member", return_value=result) as ensure:
            watch.handle_join_group_action(ack, body, respond)
        ack.assert_called_once_with()
        return ensure, respond

    def test_added_only_the_person_who_clicked(self):
        ensure, respond = self.click("added")
        ensure.assert_called_once_with(GROUP, "UCLICK")  # not the forged value
        kwargs = respond.call_args.kwargs
        self.assertTrue(kwargs["replace_original"])
        self.assertEqual(kwargs["text"], "hey <@UCLICK>, welcome!\nadded")
        self.assertEqual([b["type"] for b in kwargs["blocks"]], ["section", "section"])  # button gone
        self.assertEqual(self.logged(), ["<@UCLICK> opted into the @matthias-day ping group with the join button :yay:"])

    def test_already_in_it_says_so_and_logs_nothing(self):
        _, respond = self.click("already")
        self.assertIn("already in", respond.call_args.kwargs["text"])
        self.assertTrue(respond.call_args.kwargs["replace_original"])
        self.assertEqual(self.logged(), [])

    def test_failed_keeps_the_button_and_is_logged(self):
        _, respond = self.click("failed")
        kwargs = respond.call_args.kwargs
        self.assertEqual(kwargs["text"], "failed")
        self.assertFalse(kwargs["replace_original"])
        self.assertNotIn("blocks", kwargs)
        self.assertIn("failed", self.logged()[0])

    def test_no_user_in_the_payload_adds_nobody(self):
        ensure, respond = self.click("added", body={"actions": [{"value": "USOMEONEELSE"}]})
        ensure.assert_not_called()
        respond.assert_not_called()

    def test_a_dead_response_url_falls_back_to_a_new_ephemeral(self):
        ack, respond = mock.Mock(), mock.Mock(side_effect=RuntimeError("expired"))
        with mock.patch.object(watch, "ensure_member", return_value="added"):
            watch.handle_join_group_action(ack, {"user": {"id": "UCLICK"}, "container": {"channel_id": CHANNEL}}, respond)
        self.client.chat_postEphemeral.assert_called_once_with(channel=CHANNEL, user="UCLICK", text="added")

    def test_clicking_twice_is_harmless(self):
        members = ["UOLD"]
        self.client.usergroups_users_list.side_effect = lambda **_: {"ok": True, "users": list(members)}
        self.client.usergroups_users_update.side_effect = lambda usergroup, users: members.__setitem__(slice(None), users.split(",")) or {"ok": True}
        results = []
        for _ in range(2):
            respond = mock.Mock()
            watch.handle_join_group_action(mock.Mock(), {"user": {"id": "UCLICK"}}, respond)
            results.append(respond.call_args.kwargs["text"])
        self.assertEqual(members, ["UOLD", "UCLICK"])
        self.assertEqual(self.client.usergroups_users_update.call_count, 1)
        self.assertTrue(results[0].endswith("added") and results[1].endswith("already in"))


class ManyAtOnce(_Base):
    def test_simultaneous_clicks_all_end_up_in_the_group(self):
        members = ["UOLD"]
        gate = threading.Barrier(2, timeout=0.2)

        def users_list(**_):
            snapshot = list(members)
            try:
                gate.wait()  # without the lock two readers meet here with the same stale list
            except threading.BrokenBarrierError:
                pass
            return {"ok": True, "users": snapshot}

        def users_update(usergroup, users):
            members[:] = users.split(",")
            return {"ok": True}

        self.client.usergroups_users_list.side_effect = users_list
        self.client.usergroups_users_update.side_effect = users_update
        threads = [threading.Thread(target=usergroups.ensure_member, args=(GROUP, f"U{i}")) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(members), ["U0", "U1", "U2", "U3", "UOLD"])


if __name__ == "__main__":
    unittest.main()
