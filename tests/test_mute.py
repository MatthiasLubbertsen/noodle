"""bot/mute.py: which messages count as "shut up noodle", and that the mute survives a restart."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from bot import mute, state

BOT = "UNOODLE"


class IsStop(unittest.TestCase):
    def setUp(self):
        state.MENTION_IDS = {BOT}

    def test_the_phrases_count_when_noodle_is_named(self):
        for text in (
            "shut up noodle",
            "Shut up, Noodle.",
            "noodle shut up",
            "shut the heck up noodle",
            "sybau noodle",
            "shut your mouth up noodle",
            "shut yo rude ass up noodle",
            "shut your ass up noodle",
            "stfu noodle",
            "please leave the thread noodle",
            "noodle leave this thread",
            f"<@{BOT}> shut up",
        ):
            self.assertTrue(mute.is_stop(text), text)

    def test_a_shut_up_aimed_at_a_person_does_not_count(self):
        for text in ("shut up", "shut up bob", "sybau lol", "please leave the thread", "noodle soup is good"):
            self.assertFalse(mute.is_stop(text), text)

    def test_plain_mentions_and_questions_are_not_stops(self):
        self.assertFalse(mute.is_stop("noodle, what's the weather"))
        self.assertFalse(mute.is_stop(""))


class StopByModel(unittest.TestCase):
    def setUp(self):
        state.MENTION_IDS = {BOT}

    def test_only_messages_naming_noodle_reach_the_model(self):
        with mock.patch.object(mute, "ask_jev", return_value=0.99) as jev:
            self.assertFalse(mute.stop_by_model("be quiet already"))
            self.assertFalse(mute.stop_by_model("shut up bob"))
            jev.assert_not_called()
            self.assertTrue(mute.stop_by_model("be quiet noodle"))
            jev.assert_called_once()

    def test_the_model_decides_by_its_probability(self):
        with mock.patch.object(mute, "ask_jev", return_value=0.9):
            self.assertTrue(mute.stop_by_model("go away noodle"))
        with mock.patch.object(mute, "ask_jev", return_value=0.3):
            self.assertFalse(mute.stop_by_model("noodle what's a good pasta"))

    def test_a_failed_check_means_noodle_keeps_talking(self):
        with mock.patch.object(mute, "ask_jev", return_value=None):
            self.assertFalse(mute.stop_by_model("be quiet noodle"))


class Persistence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(config, "MUTED_PATH", Path(tmp.name) / "muted.json")
        p.start()
        self.addCleanup(p.stop)
        self.path = config.MUTED_PATH
        state.PARTICIPATING_THREADS = set()
        state.MUTED = set()

    def test_mutes_survive_a_restart(self):
        mute.silence("C222", None)
        mute.silence("C222", "1700.1")
        state.MUTED = set()  # as if the process restarted
        state.MUTED = mute.load()
        self.assertEqual(state.MUTED, {"C222", "1700.1"})

    def test_silencing_a_thread_leaves_it(self):
        state.PARTICIPATING_THREADS.add("1700.1")
        self.assertEqual(mute.silence("C222", "1700.1"), "1700.1")
        self.assertNotIn("1700.1", state.PARTICIPATING_THREADS)
        self.assertIn("1700.1", state.MUTED)

    def test_unmute_clears_and_saves(self):
        mute.silence("C222", None)
        mute.unmute("C222")
        self.assertEqual(state.MUTED, set())
        self.assertEqual(mute.load(), set())

    def test_a_corrupt_file_starts_unmuted_instead_of_crashing(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(mute.load(), set())


if __name__ == "__main__":
    unittest.main()
