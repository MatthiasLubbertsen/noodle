"""listenbrainz replaces last.fm (which started answering 403) for now playing, music
stats, the wrap-up's tracks line and the weekly music recap. all calls go through
get_json, mocked here, so no test touches the network."""
import io
import unittest
from unittest import mock

import config
from bot import features, httpjson, listenbrainz, tools, weekly


def _listen(track, artist, ts=None, album=None):
    meta = {"track_name": track, "artist_name": artist}
    if album:
        meta["release_name"] = album
    listen = {"track_metadata": meta}
    if ts is not None:
        listen["listened_at"] = ts
    return listen


def _payload(listens, **extra):
    return {"payload": {"count": len(listens), "listens": listens, **extra}}


class Base(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(config, "LISTENBRAINZ_USER", "someone")
        patcher.start()
        self.addCleanup(patcher.stop)


class FeatureTests(unittest.TestCase):
    def test_username_alone_turns_it_on(self):
        with mock.patch.object(config, "LISTENBRAINZ_USER", "someone"):
            self.assertTrue(features.enabled("listenbrainz"))
            self.assertTrue(features.tool_enabled("now_playing"))
            self.assertTrue(features.tool_enabled("music_stats"))

    def test_no_username_no_tools(self):
        with mock.patch.object(config, "LISTENBRAINZ_USER", ""):
            self.assertFalse(features.tool_enabled("now_playing"))
            self.assertFalse(features.tool_enabled("music_stats"))
            self.assertIsNone(listenbrainz.listens_today())
            self.assertIn("isn't configured", listenbrainz.now_playing())

    def test_lastfm_feature_is_gone(self):
        with self.assertRaises(KeyError):
            features.enabled("lastfm")


class NowPlayingTests(Base):
    def test_playing_and_recent(self):
        def fake(url, params=None, **_):
            if url.endswith("/user/someone/playing-now"):
                return _payload([_listen("Song A", "Artist A", album="Album A")], playing_now=True)
            self.assertEqual(params, {"count": 5})
            return _payload([_listen("Song B", "Artist B", 100), _listen("Song C", "Artist C", 90)])

        with mock.patch("bot.listenbrainz.get_json", side_effect=fake):
            out = listenbrainz.now_playing()
        self.assertEqual(
            out,
            "playing right now: Song A by Artist A (Album A)\n"
            "recently played:\n- Song B by Artist B\n- Song C by Artist C",
        )

    def test_nothing_playing(self):
        def fake(url, params=None, **_):
            if url.endswith("playing-now"):
                return _payload([])
            return _payload([_listen("Song B", "Artist B", 100)])

        with mock.patch("bot.listenbrainz.get_json", side_effect=fake):
            out = listenbrainz.now_playing()
        self.assertTrue(out.startswith("nothing playing right now\nrecently played:\n- Song B by Artist B"))

    def test_no_listens_at_all(self):
        with mock.patch("bot.listenbrainz.get_json", return_value=_payload([])):
            self.assertEqual(listenbrainz.now_playing(), "no listens found on listenbrainz")

    def test_failure_is_soft_and_logged_as_failed(self):
        with mock.patch("bot.listenbrainz.get_json", side_effect=OSError("down")), \
             mock.patch.object(config, "USER_ID", "U1"), \
             mock.patch("bot.tools.log_tool") as log, \
             self.assertLogs("noodle", "ERROR"):
            out = tools._now_playing("U1")
        self.assertEqual(out, "listenbrainz lookup failed, check logs")
        log.assert_called_with("now_playing", "", "failed")

    def test_username_is_url_quoted(self):
        with mock.patch.object(config, "LISTENBRAINZ_USER", "a b/c"):
            self.assertTrue(listenbrainz._user_url("listens").endswith("/user/a%20b%2Fc/listens"))


class CountTests(Base):
    def test_pages_backwards_until_the_start(self):
        calls = []

        def fake(url, params=None, **_):
            calls.append(params)
            if params["max_ts"] == 2000:
                return _payload([_listen("x", "y", ts) for ts in range(1999, 1999 - 3, -1)])  # full page
            return _payload([_listen("x", "y", 1996), _listen("x", "y", 1000), _listen("x", "y", 999)])

        with mock.patch.object(listenbrainz, "PAGE_SIZE", 3), \
             mock.patch("bot.listenbrainz.get_json", side_effect=fake):
            listens = listenbrainz.listens_between(1000, 2000)
        self.assertEqual([c["max_ts"] for c in calls], [2000, 1997])
        self.assertEqual([t["listened_at"] for t in listens], [1999, 1998, 1997, 1996, 1000])

    def test_short_page_stops(self):
        with mock.patch("bot.listenbrainz.get_json", return_value=_payload([_listen("x", "y", 1500)])) as get:
            self.assertEqual(listenbrainz.listen_count(1000, 2000), 1)
        get.assert_called_once()

    def test_page_cap(self):
        full = _payload([_listen("x", "y", 1500)] * 2)
        with mock.patch.object(listenbrainz, "PAGE_SIZE", 2), \
             mock.patch.object(listenbrainz, "MAX_PAGES", 3), \
             mock.patch("bot.listenbrainz.get_json", return_value=full) as get, \
             self.assertLogs("noodle", "WARNING"):
            listenbrainz.listens_between(1000, 2000)
        self.assertEqual(get.call_count, 3)

    def test_failure_is_none_not_a_crash(self):
        with mock.patch("bot.listenbrainz.get_json", side_effect=OSError("403")), \
             self.assertLogs("noodle", "ERROR"):
            self.assertIsNone(listenbrainz.listens_today())


class TopTests(Base):
    def test_each_kind(self):
        payloads = {
            "artists": {"artists": [{"artist_name": "A", "listen_count": 9}]},
            "recordings": {"recordings": [{"track_name": "T", "artist_name": "A", "listen_count": 4}]},
            "releases": {"releases": [{"release_name": "R", "artist_name": "A", "listen_count": 2}]},
        }

        def fake(url, params=None, allow_empty=False):
            self.assertTrue(allow_empty)
            self.assertEqual(params, {"range": "this_month", "count": 3})
            return {"payload": payloads[url.rsplit("/", 1)[1]]}

        with mock.patch("bot.listenbrainz.get_json", side_effect=fake):
            self.assertEqual(listenbrainz.top("artists", "this_month", 3), ["A (9 plays)"])
            self.assertEqual(listenbrainz.top("tracks", "this_month", 3), ["T by A (4 plays)"])
            self.assertEqual(listenbrainz.top("albums", "this_month", 3), ["R by A (2 plays)"])

    def test_not_computed_yet_is_empty_not_failed(self):
        with mock.patch("bot.listenbrainz.get_json", return_value=None):
            self.assertEqual(listenbrainz.top("artists", "this_week"), [])

    def test_bad_range(self):
        self.assertIsNone(listenbrainz.top("artists", "7day"))

    def test_top_of_counts_listens(self):
        listens = [_listen("one", "A"), _listen("two", "A"), _listen("one", "A"), _listen("x", "B")]
        self.assertEqual(listenbrainz.top_of(listens, "artists"), ["A (3 plays)", "B (1 plays)"])
        self.assertEqual(listenbrainz.top_of(listens, "tracks", 1), ["one by A (2 plays)"])


class MusicStatsToolTests(Base):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(config, "USER_ID", "U1"), mock.patch("bot.tools.log_tool")):
            p.start()
            self.addCleanup(p.stop)

    def test_default_range_is_this_week(self):
        with mock.patch("bot.listenbrainz.top", return_value=["A (9 plays)"]) as top:
            out = tools._music_stats({}, "U1")
        top.assert_called_once_with("artists", "this_week", 10)
        self.assertEqual(out, "top artists (this_week):\n1. A (9 plays)")

    def test_not_computed_yet_says_so(self):
        with mock.patch("bot.listenbrainz.top", return_value=[]):
            self.assertIn("no artists stats for year yet", tools._music_stats({"period": "year"}, "U1"))

    def test_old_lastfm_period_rejected(self):
        self.assertIn("period one of", tools._music_stats({"period": "7day"}, "U1"))

    def test_others_cant(self):
        self.assertIn("only matthias", tools._music_stats({}, "U2"))

    def test_schema_offers_listenbrainz_ranges(self):
        spec = next(t for t in tools.TOOLS if t["function"]["name"] == "music_stats")
        self.assertEqual(spec["function"]["parameters"]["properties"]["period"]["enum"], list(listenbrainz.RANGES))


class WeeklyRecapTests(Base):
    def test_facts_from_the_raw_listens(self):
        listens = [_listen("one", "A", 10), _listen("one", "A", 9), _listen("two", "B", 8)]
        with mock.patch("bot.weekly.listenbrainz.listens_between", return_value=listens), \
             mock.patch("bot.weekly.listenbrainz.listen_count", return_value=5), \
             mock.patch("bot.weekly.remember_facts") as remember, \
             mock.patch("bot.weekly.complete", return_value="nice week") as complete:
            self.assertEqual(weekly.build_music_recap(), "nice week")
        facts = remember.call_args[0][1]
        self.assertIn("tracks played in the last 7 days: 3", facts)
        self.assertIn("tracks played the 7 days before that: 5", facts)
        self.assertIn("top artists this week: A (2 plays); B (1 plays)", facts)
        self.assertIn("top tracks this week: one by A (2 plays); two by B (1 plays)", facts)
        self.assertIn(facts, complete.call_args[0][0])

    def test_silent_week_or_failure_sends_nothing(self):
        with mock.patch("bot.weekly.listenbrainz.listens_between", return_value=[]), \
             mock.patch("bot.weekly.listenbrainz.listen_count", return_value=4), \
             mock.patch("bot.weekly.complete") as complete:
            self.assertIsNone(weekly.build_music_recap())
        with mock.patch("bot.weekly.listenbrainz.listens_between", side_effect=OSError("down")), \
             mock.patch("bot.weekly.complete") as complete, \
             self.assertLogs("noodle", "ERROR"):
            self.assertIsNone(weekly.build_music_recap())
        complete.assert_not_called()


class EmptyBodyTests(unittest.TestCase):
    def _resp(self, body):
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(body)
        return resp

    def test_allow_empty_returns_none(self):
        with mock.patch("urllib.request.urlopen", return_value=self._resp(b"")):
            self.assertIsNone(httpjson.get_json("https://example.invalid", allow_empty=True))

    def test_empty_still_raises_by_default(self):
        with mock.patch("urllib.request.urlopen", return_value=self._resp(b"")):
            with self.assertRaises(ValueError):
                httpjson.get_json("https://example.invalid")

    def test_json_still_parsed(self):
        with mock.patch("urllib.request.urlopen", return_value=self._resp(b'{"a": 1}')):
            self.assertEqual(httpjson.get_json("https://example.invalid", allow_empty=True), {"a": 1})


if __name__ == "__main__":
    unittest.main()
