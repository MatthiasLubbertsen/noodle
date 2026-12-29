import datetime
import pathlib
import tempfile
import unittest
from unittest import mock

import config
from bot import stats
from bot.tz import AMSTERDAM_TZ


class AllTimeAverageTests(unittest.TestCase):
    def setUp(self):
        d = pathlib.Path(tempfile.mkdtemp())
        patches = [mock.patch("config.DATA_DIR", d), mock.patch("config.MESSAGE_AVERAGE_PATH", d / "avg.json")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.client = mock.Mock()
        first = datetime.datetime(2026, 12, 1, 12, tzinfo=AMSTERDAM_TZ).timestamp()

        def search(query, **kw):
            if kw.get("sort_dir") == "asc":
                return {"ok": True, "messages": {"matches": [{"ts": str(first)}]}}
            return {"ok": True, "messages": {"total": 800}}

        self.client.search_messages.side_effect = search
        p = mock.patch("bot.stats._counting_client", return_value=self.client)
        p.start()
        self.addCleanup(p.stop)

    def test_total_over_days_since_first_message(self):
        # 800 messages from dec 1 up to (not incl.) dec 9 = 8 days
        self.assertEqual(stats.average_per_day("U1", datetime.date(2026, 12, 9)), 100)
        self.assertIn("all time", stats.average_fact("U1", datetime.date(2026, 12, 9)))

    def test_cached_per_day(self):
        stats.average_per_day("U1", datetime.date(2026, 12, 9))
        stats.average_per_day("U1", datetime.date(2026, 12, 9))
        self.assertEqual(self.client.search_messages.call_count, 2)
        stats.average_per_day("U1", datetime.date(2026, 12, 10))
        self.assertEqual(self.client.search_messages.call_count, 3)  # first day stays cached

    def test_failed_search_is_none(self):
        self.client.search_messages.side_effect = OSError("down")
        self.assertIsNone(stats.average_per_day("U1", datetime.date(2026, 12, 9)))


if __name__ == "__main__":
    unittest.main()
