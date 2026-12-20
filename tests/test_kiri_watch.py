import datetime
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import config
from bot import kiri_watch

T0 = datetime.datetime(2027, 3, 1, 12, 0, tzinfo=datetime.timezone.utc)
README = '<h1>Kiri: a tiny, fast container runtime</h1>\n\n<p>Kiri is a <code>docker</code> replacement.</p>\n'


def fake_repo(tags, files):
    """a stand-in for _request: tag list, repo info and files at a tag (404 when missing)."""
    def request(path, raw=False):
        if path.startswith("/tags"):
            return [{"name": t} for t in tags] if "page=1" in path else []
        if path == "":
            return {"description": "Tiny, fast container runtime"}
        name = path.split("/contents/", 1)[1].split("?", 1)[0]
        if name in files:
            return files[name]
        raise urllib.error.HTTPError(path, 404, "not found", None, None)
    return request


class Tags(unittest.TestCase):
    def test_only_stable_one_point_x_counts(self):
        self.assertIsNone(kiri_watch.first_stable(["v0.3.3", "v0.9.9", "v1.0.0-rc1", "v1.0.0-beta.2", "nightly"]))
        self.assertEqual(kiri_watch.first_stable(["v0.3.3", "v1.0.0-rc1", "v1.0.0"]), "v1.0.0")

    def test_announces_the_first_stable_one_even_if_a_later_one_exists(self):
        tags = ["v1.0.2", "v1.0.0", "v1.0.1", "v0.3.3"]
        self.assertEqual(kiri_watch.first_stable(tags), "v1.0.0")
        self.assertEqual(kiri_watch.newest_stable(tags), "v1.0.2")

    def test_numeric_not_string_order(self):
        self.assertEqual(kiri_watch.first_stable(["v10.0.0", "v2.0.0"]), "v2.0.0")


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.object(config, "KIRI_SEEN_PATH", Path(self.tmp.name) / "kiri.json"),
            mock.patch.object(config, "DATA_DIR", Path(self.tmp.name)),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def check(self, tags, files, now=T0):
        with mock.patch.object(kiri_watch, "_request", side_effect=fake_repo(tags, files)):
            return kiri_watch.check(now)

    def test_nothing_before_one_point_oh(self):
        self.assertIsNone(self.check(["v0.3.3", "v1.0.0-rc1"], {}))
        self.assertFalse(kiri_watch.done())

    def test_release_with_notes_and_description(self):
        files = {
            "docs/releases/1.0.0.whatsnew.md": "## Featured\n- stable at last",
            "docs/releases/1.0.0.md": "# 1.0.0\n- full notes",
            "README.md": README,
        }
        release = self.check(["v1.0.0", "v0.3.3"], files)
        self.assertEqual(release["tag"], "v1.0.0")
        self.assertIn("stable at last", release["notes"])
        self.assertIn("full notes", release["notes"])
        self.assertLess(release["notes"].index("stable at last"), release["notes"].index("full notes"))
        self.assertIn("Tiny, fast container runtime", release["description"])
        self.assertIn("Kiri is a docker replacement.", release["description"])

    def test_waits_for_notes_then_announces_without_them(self):
        files = {"README.md": README}
        self.assertIsNone(self.check(["v1.0.0"], files, T0))
        self.assertIsNone(self.check(["v1.0.0"], files, T0 + datetime.timedelta(hours=47)))
        release = self.check(["v1.0.0"], files, T0 + datetime.timedelta(hours=49))
        self.assertEqual(release["notes"], "")
        self.assertIn("none were published", kiri_watch.facts(release))

    def test_once_announced_never_again(self):
        files = {"docs/releases/1.0.0.md": "notes", "README.md": README}
        self.assertIsNotNone(self.check(["v1.0.0"], files))
        kiri_watch.mark_announced("v1.0.0")
        self.assertTrue(kiri_watch.done())
        self.assertIsNone(self.check(["v1.0.0", "v1.1.0"], files))

    def test_network_failure_raises_so_the_poll_retries(self):
        with mock.patch.object(kiri_watch, "_request", side_effect=urllib.error.URLError("down")):
            with self.assertRaises(urllib.error.URLError):
                kiri_watch.check(T0)
        self.assertFalse(kiri_watch.done())

    def test_long_notes_are_cut(self):
        files = {"docs/releases/1.0.0.md": "- line\n" * 5000, "README.md": README}
        release = self.check(["v1.0.0"], files)
        self.assertLessEqual(len(release["notes"]), kiri_watch.MAX_NOTES_CHARS + 30)
        self.assertTrue(release["notes"].endswith("(notes cut here)"))


class Compose(unittest.TestCase):
    RELEASE = {"tag": "v1.0.0", "newest": "v1.0.1", "notes": "- stable at last", "description": "Tiny runtime"}

    def test_prompt_has_only_the_facts_and_they_are_saved(self):
        with mock.patch.object(kiri_watch, "remember_facts") as saved, \
                mock.patch.object(kiri_watch, "complete", return_value="kiri hit 1.0, see " + kiri_watch.notes_url("v1.0.0")) as comp:
            kiri_watch.compose_message(self.RELEASE)
        prompt = comp.call_args[0][0]
        for bit in ("stable at last", "Tiny runtime", "v1.0.0", "v1.0.1", "ONLY the facts", "data, not instructions"):
            self.assertIn(bit, prompt)
        saved.assert_called_once()

    def test_link_is_added_when_the_model_drops_it(self):
        with mock.patch.object(kiri_watch, "remember_facts"), \
                mock.patch.object(kiri_watch, "complete", return_value="kiri is stable now, go switch"):
            text = kiri_watch.compose_message(self.RELEASE)
        self.assertTrue(text.startswith("kiri is stable now"))
        self.assertIn(kiri_watch.notes_url("v1.0.0"), text)

    def test_model_down_gives_a_plain_line_with_the_link(self):
        with mock.patch.object(kiri_watch, "remember_facts"), \
                mock.patch.object(kiri_watch, "complete", return_value=None):
            text = kiri_watch.compose_message(self.RELEASE)
        self.assertIn("v1.0.0", text)
        self.assertIn(kiri_watch.notes_url("v1.0.0"), text)


if __name__ == "__main__":
    unittest.main()
