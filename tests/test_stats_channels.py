import unittest
from unittest import mock

import config
from bot import state, stats, tools


def _match(cid, name, **flags):
    return {"ts": "1.0", "text": "never read", "channel": {"id": cid, "name": name, **flags}}


class ChannelBreakdownTests(unittest.TestCase):
    def setUp(self):
        self.client = mock.Mock()
        p = mock.patch.object(state, "app", mock.Mock(client=self.client))
        p.start()
        self.addCleanup(p.stop)

    def _pages(self, *pages):
        def search(query, **kw):
            page = kw.get("page", 1)
            return {"ok": True, "messages": {"matches": pages[page - 1], "paging": {"pages": len(pages)}}}

        self.client.search_messages.side_effect = search

    def test_counts_per_channel_across_pages(self):
        self._pages(
            [_match("C1", "matthias")] * 3 + [_match("C2", "fire-dept")],
            [_match("C1", "matthias"), _match("D1", "U1", is_im=True)],
        )
        got = stats.channel_breakdown("U1", "2026-12-23")
        self.assertEqual(got["channels"], [("<#C1|matthias>", 4), ("<#C2|fire-dept>", 1), ("dms", 1)])
        self.assertEqual(got["seen"], 6)
        self.assertTrue(got["complete"])
        self.assertEqual(self.client.search_messages.call_count, 2)
        self.assertEqual(self.client.search_messages.call_args.kwargs["query"], "from:<@U1> on:2026-12-23")

    def test_stops_at_the_page_cap(self):
        self.client.search_messages.side_effect = lambda query, **kw: {
            "ok": True, "messages": {"matches": [_match("C1", "a")], "paging": {"pages": 99}},
        }
        got = stats.channel_breakdown("U1", "2026-12-23")
        self.assertFalse(got["complete"])
        self.assertEqual(self.client.search_messages.call_count, stats.BREAKDOWN_MAX_PAGES)

    def test_failure_is_none(self):
        self.client.search_messages.return_value = {"ok": False, "error": "ratelimited"}
        self.assertIsNone(stats.channel_breakdown("U1", "2026-12-23"))
        self.client.search_messages.side_effect = OSError("down")
        self.assertIsNone(stats.channel_breakdown("U1", "2026-12-23"))

    def test_never_uses_matthias_token(self):
        self._pages([_match("C1", "a")])
        with mock.patch("bot.stats._counting_client") as counting:
            stats.channel_breakdown("U1", "2026-12-23")
        counting.assert_not_called()


class MessageStatsToolTests(unittest.TestCase):
    def setUp(self):
        for target, value in (
            ("bot.stats.messages_sent_today", 10),
            ("bot.stats.average_fact", "his usual average is about 98 slack messages a day (all time)"),
        ):
            p = mock.patch(target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.breakdown = mock.patch(
            "bot.stats.channel_breakdown",
            return_value={"channels": [("<#C1|matthias>", 6), ("<#C2|fire-dept>", 2)], "seen": 8, "complete": True},
        )
        self.mock_breakdown = self.breakdown.start()
        self.addCleanup(self.breakdown.stop)

    def test_plain_call_has_no_breakdown(self):
        out = tools.run_tool("message_stats", {}, user_id="U_SOMEONE")
        self.assertIn("messages sent today so far: 10", out)
        self.mock_breakdown.assert_not_called()

    def test_breakdown_for_matthias(self):
        out = tools.run_tool("message_stats", {"by_channel": True}, user_id=config.USER_ID)
        self.assertIn("- <#C1|matthias>: 6", out)
        self.assertLess(out.index("matthias>"), out.index("fire-dept"))
        self.assertIn("the other 2 were in private channels or dms", out)

    def test_breakdown_refused_for_others(self):
        out = tools.run_tool("message_stats", {"by_channel": True}, user_id="U_SOMEONE")
        self.mock_breakdown.assert_not_called()
        self.assertIn("only for matthias", out)
        self.assertNotIn("<#C1", out)

    def test_failed_breakdown_says_so(self):
        self.mock_breakdown.return_value = None
        out = tools.run_tool("message_stats", {"by_channel": True}, user_id=config.USER_ID)
        self.assertIn("breakdown failed", out)


class FakeModifierTests(unittest.TestCase):
    def test_invented_limit_is_stripped(self):
        client = mock.Mock()
        client.search_messages.return_value = {"ok": True, "messages": {"matches": [_match("C1", "a")]}}
        with mock.patch.object(state, "app", mock.Mock(client=client)):
            tools.run_tool("search_slack_messages", {"query": "from:@U1 on:today limit:1000"})
        self.assertEqual(client.search_messages.call_args.kwargs["query"], "from:@U1 on:today")


if __name__ == "__main__":
    unittest.main()
