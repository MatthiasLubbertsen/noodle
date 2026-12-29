"""tool calls are stored with the reply and replayed after a restart (dec 28 incident: a history of
bare "subscribed!" claims made the model claim instead of calling the parcels tool, three times)."""
import json
import pathlib
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import config
from bot import history_store, llm, parcels, state
from bot.memory import trim_memory

TRACK = {"action": "track", "code": "LW000000003NL", "carrier": "postnl", "country": "DE",
         "postcode": "10115", "name": "gift"}


def resp(content, tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content=content, tool_calls=tool_calls), finish_reason="stop")])


def call(name, args, id_="c1"):
    return SimpleNamespace(id=id_, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


class Db(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [mock.patch.object(config, "MEMORY_DB_PATH", pathlib.Path(self.tmp.name) / "m.db"),
                        mock.patch("bot.history_store.embed_text", return_value=None)]
        for p in self.patches:
            p.start()
        history_store.init_db()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()


class RecordTests(unittest.TestCase):
    def test_private_args_are_dropped_and_result_cut(self):
        rec = history_store.tool_record("parcels", dict(TRACK, link="https://x"), "x" * 1000)
        self.assertNotIn("postcode", rec["args"])
        self.assertNotIn("link", rec["args"])
        self.assertEqual(rec["args"]["code"], "LW000000003NL")
        self.assertTrue(rec["result"].endswith("[...]"))
        self.assertLess(len(rec["result"]), 420)


class ReplayTests(Db):
    def test_round_trip(self):
        history_store.append_message("dm:x", "dm", "user", "track this one")
        rec = history_store.tool_record("parcels", TRACK, "saved, announced by the sender")
        history_store.append_message("dm:x", "dm", "assistant", "on it, it's announced", tools=[rec])
        history_store.append_message("dm:x", "dm", "assistant", "good morning")  # a scheduled dm, no tools
        got = history_store.load_history("dm:x")
        self.assertEqual([m["role"] for m in got], ["user", "assistant", "tool", "assistant", "assistant"])
        tc = got[1]["tool_calls"][0]
        self.assertEqual(tc["function"]["name"], "parcels")
        self.assertNotIn("10115", tc["function"]["arguments"])
        self.assertEqual(got[2]["tool_call_id"], tc["id"])
        self.assertEqual(got[2]["content"], "saved, announced by the sender")
        self.assertEqual(got[3]["content"], "on it, it's announced")

    def test_trim_keeps_calls_with_their_results(self):
        for i in range(15):
            history_store.append_message("dm:x", "dm", "user", f"q{i}")
            rec = history_store.tool_record("get_weather", {}, "sunny")
            history_store.append_message("dm:x", "dm", "assistant", f"a{i}", tools=[rec])
        got = history_store.load_history("dm:x")
        trim_memory(got)
        self.assertEqual(got[0]["role"], "user")
        ids = {c["id"] for m in got if m.get("tool_calls") for c in m["tool_calls"]}
        self.assertEqual(ids, {m["tool_call_id"] for m in got if m["role"] == "tool"})

    def test_old_db_gets_the_column(self):
        path = pathlib.Path(self.tmp.name) / "old.db"
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conv_key TEXT NOT NULL, "
                     "kind TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, user_id TEXT, "
                     "embedding TEXT, created_at TEXT NOT NULL)")
        conn.execute("INSERT INTO messages (conv_key, kind, role, content, created_at) "
                     "VALUES ('dm:x', 'dm', 'assistant', 'old reply', '2026-01-01T00:00:00+01:00')")
        conn.commit()
        conn.close()
        with mock.patch.object(config, "MEMORY_DB_PATH", path):
            history_store.init_db()
            self.assertEqual(history_store.load_history("dm:x"), [{"role": "assistant", "content": "old reply"}])

    def test_broken_tools_json_is_ignored(self):
        self.assertEqual(history_store._replay(1, "not json"), [])
        self.assertEqual(history_store._replay(1, json.dumps([{"args": {}}])), [])


class LoopTests(unittest.TestCase):
    def test_reply_is_stored_with_its_tool_calls(self):
        stored = []
        with mock.patch.object(state, "SYSTEM_PROMPT", "x"), \
             mock.patch("bot.llm._call_chat", side_effect=[resp("", [call("parcels", TRACK)]), resp("tracking it")]), \
             mock.patch("bot.llm.run_tool", return_value="saved, announced by the sender"), \
             mock.patch("bot.llm.available_tools", return_value=[{"function": {"name": "parcels"}}]), \
             mock.patch("bot.llm._remember", side_effect=lambda *a, **k: stored.append((a, k))), \
             mock.patch("bot.llm.load_assistant_replies", return_value=[]):
            state.MEMORY.pop("dm:tools", None)
            out = llm.ask_noodle("dm:tools", "track LW000000003NL", user_id=config.USER_ID)
        self.assertEqual(out, "tracking it")
        reply = [k for a, k in stored if a[1] == "assistant"][0]
        self.assertEqual(reply["tools"][0]["name"], "parcels")
        self.assertNotIn("postcode", reply["tools"][0]["args"])

    def test_reply_without_tools_stores_none(self):
        stored = []
        with mock.patch.object(state, "SYSTEM_PROMPT", "x"), \
             mock.patch("bot.llm._call_chat", side_effect=[resp("hey")]), \
             mock.patch("bot.llm.available_tools", return_value=[]), \
             mock.patch("bot.llm._remember", side_effect=lambda *a, **k: stored.append((a, k))), \
             mock.patch("bot.llm.load_assistant_replies", return_value=[]):
            state.MEMORY.pop("dm:plain", None)
            llm.ask_noodle("dm:plain", "hi", user_id=config.USER_ID)
        reply = [k for a, k in stored if a[1] == "assistant"][0]
        self.assertFalse(reply["tools"])


class PostcodeCountryTests(unittest.TestCase):
    def test_international_postcode_names_its_country(self):
        self.assertEqual(parcels.postcode_country("HR-21000"), "HR")
        self.assertEqual(parcels.postcode_country("de 10115"), "DE")
        self.assertEqual(parcels.postcode_country("NL-1234AB"), "")
        self.assertEqual(parcels.postcode_country("1234 AB"), "")
        self.assertEqual(parcels.postcode_country("21000"), "")

    def test_track_with_only_a_prefixed_postcode(self):
        seen = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(config, "PARCELS_PATH", pathlib.Path(tmp.name) / "parcels.json"), \
             mock.patch.object(config, "DATA_DIR", pathlib.Path(tmp.name)), \
             mock.patch.object(config, "PARCEL_POSTCODE", ""), \
             mock.patch.object(parcels, "_postnl", side_effect=lambda p: seen.append(dict(p)) or
                               parcels._snap("registered")):
            parcels.track({"code": "LW000000004NL", "carrier": "postnl", "postcode": "HR-21000"})
        self.assertEqual((seen[0]["country"], seen[0]["postcode"]), ("HR", "21000"))


class PostnlAbroadKeyTests(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(parcels._postnl_keys({"code": "X1", "country": "NL", "postcode": "1234AB"}), ["X1-NL-1234AB"])
        self.assertEqual(parcels._postnl_keys({"code": "X1", "country": "HR", "postcode": "21000"}),
                         ["X1-HR-21000", "X1-HR-HR-21000", "X1-HR"])

    def test_falls_through_to_the_key_that_finds_it(self):
        asked = []
        def fake(url, *a, **k):
            asked.append(url.rsplit("/", 1)[1])
            return {"colli": {"X1": {"barcode": "X1"}}} if url.endswith("-HR-HR-21000") else {"colli": {}}
        with mock.patch.object(parcels, "get_json", side_effect=fake), \
             mock.patch.object(parcels, "read_postnl", return_value="read"):
            self.assertEqual(parcels._postnl({"code": "X1", "country": "HR", "postcode": "21000"}), "read")
        self.assertEqual(asked, ["X1-HR-21000", "X1-HR-HR-21000"])


if __name__ == "__main__":
    unittest.main()
