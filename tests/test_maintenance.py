"""noodle runs the backfill jobs itself from his dm (bot/maintenance.py, tools._maintenance)."""
import pathlib
import tempfile
import threading
import unittest
from unittest import mock

import config
from bot import history_store, maintenance, tools
from scripts import backfill_embeddings

DM = {"is_dm": True, "channel": "D1"}


class GuardTests(unittest.TestCase):
    def run_tool(self, args, user=None, origin=DM, prompt="backfill embeddings"):
        with mock.patch("bot.maintenance.start", return_value="started x") as start:
            out = tools.run_tool("maintenance", args, user_prompt=prompt,
                                 user_id=user or config.USER_ID, origin=origin)
        return out, start

    def test_starts_when_asked(self):
        out, start = self.run_tool({"action": "backfill_embeddings"})
        self.assertEqual(out, "started x")
        start.assert_called_once()

    def test_not_matthias(self):
        out, start = self.run_tool({"action": "backfill_embeddings"}, user="UOTHER")
        self.assertIn("only matthias", out)
        start.assert_not_called()

    def test_not_in_a_channel(self):
        out, start = self.run_tool({"action": "backfill_embeddings"}, origin={"is_dm": False, "channel": "C1"})
        self.assertIn("dm", out)
        start.assert_not_called()

    def test_not_asked_for(self):
        out, start = self.run_tool({"action": "backfill_journal"}, prompt="lol nice")
        start.assert_not_called()
        self.assertIn("didn't ask", out)

    def test_rebuild_is_never_passed(self):
        out, start = self.run_tool({"action": "backfill_journal", "rebuild": True}, prompt="backfill the journal and rebuild it")
        self.assertNotIn("rebuild", start.call_args[0][1])

    def test_journal_job_never_rebuilds(self):
        with mock.patch("scripts.backfill_matthias_day.run", return_value="ok") as run, \
             mock.patch.object(maintenance.state, "app", mock.Mock()):
            maintenance._run_job("backfill_journal", {"rebuild": True})
        self.assertEqual(run.call_args.kwargs, {})


class JobTests(unittest.TestCase):
    def setUp(self):
        maintenance._running = None
        maintenance._last = None

    def test_one_job_at_a_time_and_result_dm(self):
        gate = threading.Event()
        done = threading.Event()
        sent = []

        def slow(job, opts):
            gate.wait(5)
            return "embedding backfill: 3 of 3 row(s) embedded"

        def report(job, summary, ok, took):
            sent.append(summary)
            done.set()

        with mock.patch("bot.maintenance._run_job", side_effect=slow), \
             mock.patch("bot.maintenance._report", side_effect=report):
            self.assertTrue(maintenance.start("backfill_embeddings").startswith("started"))
            self.assertIn("still running", maintenance.start("backfill_journal"))
            gate.set()
            self.assertTrue(done.wait(5))
        self.assertEqual(sent, ["embedding backfill: 3 of 3 row(s) embedded"])
        self.assertIn("nothing running", maintenance.status())
        self.assertIn("3 of 3", maintenance.status())

    def test_crash_is_reported(self):
        done = threading.Event()
        sent = []
        with mock.patch("bot.maintenance._run_job", side_effect=RuntimeError("boom")), \
             mock.patch("bot.maintenance._report", side_effect=lambda j, s, ok, t: (sent.append((s, ok)), done.set())):
            maintenance.start("backfill_fifty_days")
            self.assertTrue(done.wait(5))
        self.assertIn("failed: RuntimeError: boom", sent[0][0])
        self.assertFalse(sent[0][1])

    def test_report_is_model_written_with_plain_fallback(self):
        posted = []
        with mock.patch("bot.oneshot.complete", return_value="done, 2.4k messages embedded"), \
             mock.patch("bot.oneshot.remember_facts"), \
             mock.patch("bot.scheduler._post_dm", side_effect=posted.append):
            maintenance._report("backfill_embeddings", "embedding backfill: 2400 of 2400 row(s) embedded", True, "")
        self.assertEqual(posted, ["done, 2.4k messages embedded"])
        posted.clear()
        with mock.patch("bot.oneshot.complete", return_value=None) as complete, \
             mock.patch("bot.oneshot.remember_facts"), \
             mock.patch("bot.scheduler._post_dm", side_effect=posted.append):
            maintenance._report("backfill_fifty_days", "backfill_fifty_days failed: RuntimeError: boom", False, "")
        self.assertIn("FAILED", complete.call_args[0][0])
        self.assertEqual(posted, ["backfill_fifty_days failed: RuntimeError: boom"])

    def test_unknown_job(self):
        self.assertIn("unknown job", maintenance.start("rm_rf"))


class EveryJobIsAScriptTests(unittest.TestCase):
    """the dm job must run the script's own run(), so the two can't drift apart."""

    def test_each_job_calls_its_script(self):
        scripts = {
            "backfill_journal": "scripts.backfill_matthias_day",
            "backfill_embeddings": "scripts.backfill_embeddings",
            "backfill_fifty_days": "scripts.backfill_fifty_days",
            "fix_late_recaps": "scripts.fix_late_recaps",
        }
        self.assertEqual(set(scripts), set(maintenance.JOBS))
        for job, module in scripts.items():
            with self.subTest(job=job), mock.patch(f"{module}.run", return_value="ran") as run, \
                 mock.patch.object(maintenance.state, "app", mock.Mock()):
                self.assertEqual(maintenance._run_job(job, {}), "ran")
                run.assert_called_once()


class EmbeddingBackfillTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(config, "MEMORY_DB_PATH", pathlib.Path(self.tmp.name) / "m.db")
        self.patch.start()
        history_store.init_db()
        with mock.patch("bot.history_store.embed_text", return_value=None):
            for text in ("a", "b", "c"):
                history_store.append_message("dm:x", "dm", "user", text)

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_fills_missing(self):
        self.assertEqual(history_store.count_missing_embeddings(), 3)
        with mock.patch("scripts.backfill_embeddings.embed_text", side_effect=[[1.0], None, [0.5]]):
            out = backfill_embeddings.run()
        self.assertIn("2 of 3", out)
        self.assertIn("1 failed", out)
        self.assertEqual(history_store.count_missing_embeddings(), 1)

    def test_endpoint_down_stops(self):
        with mock.patch("scripts.backfill_embeddings.embed_text", return_value=None):
            out = backfill_embeddings.run()
        self.assertIn("failing", out)


if __name__ == "__main__":
    unittest.main()
