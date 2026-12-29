"""the embeddings the ai endpoint couldn't do get queued, not lost."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from bot import embed_queue, history_store

VECTOR = [0.1, 0.2, 0.3]


class _both:
    """one `with` that holds several patchers."""

    def __init__(self, patchers):
        self.patchers = patchers

    def __enter__(self):
        for p in self.patchers:
            p.start()

    def __exit__(self, *exc):
        for p in self.patchers:
            p.stop()
        return False


class EmbedQueue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, value in (
            ("DATA_DIR", self.dir),
            ("MEMORY_DB_PATH", self.dir / "m.db"),
            ("EMBED_QUEUE_PATH", self.dir / "embed_queue.json"),
        ):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)
        history_store.init_db()

    def embedding_is(self, value):
        """both modules import embed_text by name, so both have to be patched."""
        return mock.patch.multiple(
            "bot.history_store", embed_text=mock.Mock(return_value=value)
        ), mock.patch.multiple("bot.embed_queue", embed_text=mock.Mock(return_value=value))

    def down(self):
        """the provider is out: every embedding call comes back None."""
        return _both(self.embedding_is(None))

    def up(self, vector=VECTOR):
        return _both(self.embedding_is(vector))

    def rows(self):
        conn = sqlite3.connect(config.MEMORY_DB_PATH)
        try:
            return conn.execute(
                "SELECT content, embedding, created_at, permalink FROM messages ORDER BY id"
            ).fetchall()
        finally:
            conn.close()

    # --- a normal row: stored now, embedded later ---

    def test_a_failed_embedding_is_queued_and_backfilled(self):
        with self.down():
            history_store.append_message("dm:U1", "dm", "assistant", "hello there")
        content, embedding, _, _ = self.rows()[0]
        self.assertEqual(content, "hello there")
        self.assertIsNone(embedding)  # stored, just not searchable yet
        self.assertEqual(embed_queue.count(), 1)

        with self.up():
            self.assertEqual(embed_queue.drain(), 1)
        self.assertEqual(embed_queue.count(), 0)
        self.assertEqual(json.loads(self.rows()[0][1]), VECTOR)
        self.assertEqual(len(self.rows()), 1)  # backfilled in place, not duplicated

    # --- a require_embedding row: not stored at all, so the text itself is queued ---

    def test_require_embedding_queues_the_whole_row(self):
        with self.down():
            history_store.append_message(
                "matthias_day:2026-11-30",
                "matthias_day",
                "user",
                "- shipped the thing",
                created_at="2026-11-30T20:00:00+01:00",
                permalink="https://slack/p1",
                require_embedding=True,
            )
        self.assertEqual(self.rows(), [])  # no dead, never-searchable row
        self.assertEqual(embed_queue.count(), 1)

        with self.up():
            embed_queue.drain()
        content, embedding, created_at, permalink = self.rows()[0]
        self.assertEqual(content, "- shipped the thing")
        self.assertEqual(json.loads(embedding), VECTOR)
        # it lands on the day it happened, not the day the provider came back
        self.assertEqual(created_at, "2026-11-30T20:00:00+01:00")
        self.assertEqual(permalink, "https://slack/p1")
        self.assertEqual(embed_queue.count(), 0)

    def test_a_queued_insert_is_not_duplicated_by_the_backfill_script(self):
        with self.down():
            history_store.append_message(
                "matthias_day:2026-11-30", "matthias_day", "user", "- shipped the thing",
                permalink="https://slack/p1", require_embedding=True,
            )
        with self.up():
            history_store.append_message(  # the usual backfill run, provider back first
                "matthias_day:2026-11-30", "matthias_day", "user", "- shipped the thing",
                permalink="https://slack/p1", require_embedding=True,
            )
            embed_queue.drain()
        self.assertEqual(len(self.rows()), 1)

    # --- the outage itself ---

    def test_nothing_drains_while_the_provider_is_still_down(self):
        with self.down():
            history_store.append_message("dm:U1", "dm", "assistant", "one")
            history_store.append_message("dm:U1", "dm", "assistant", "two")
            self.assertEqual(embed_queue.drain(), 0)
        self.assertEqual(embed_queue.count(), 2)

    def test_draining_does_not_requeue_itself(self):
        with self.down():
            history_store.append_message("dm:U1", "dm", "assistant", "one")
            history_store.append_message(
                "j:1", "matthias_day", "user", "two", require_embedding=True
            )
        with self.up():
            embed_queue.drain()
        self.assertEqual(embed_queue.count(), 0)
        with self.down():  # a second pass has nothing left to find
            self.assertEqual(embed_queue.drain(), 0)
        self.assertEqual(embed_queue.count(), 0)

    def test_the_queue_survives_a_restart(self):
        with self.down():
            history_store.append_message("dm:U1", "dm", "assistant", "remember me")
        # a fresh process reads the same file and finds the work waiting
        self.assertEqual(len(embed_queue.pending()), 1)
        self.assertEqual(embed_queue.pending()[0]["content"], "remember me")

    def test_the_queue_file_is_written_atomically(self):
        with self.down():
            history_store.append_message("dm:U1", "dm", "assistant", "hi")
        self.assertTrue(config.EMBED_QUEUE_PATH.exists())
        self.assertFalse(config.EMBED_QUEUE_PATH.with_suffix(".json.tmp").exists())
        self.assertEqual(
            len(json.loads(config.EMBED_QUEUE_PATH.read_text(encoding="utf-8"))["pending"]), 1
        )

    def test_a_garbled_queue_file_does_not_break_the_worker(self):
        config.EMBED_QUEUE_PATH.write_text("{half a fi", encoding="utf-8")
        self.assertEqual(embed_queue.pending(), [])
        with self.down():
            history_store.append_message("dm:U1", "dm", "assistant", "hi")
        self.assertEqual(embed_queue.count(), 1)

    def test_a_row_deleted_while_queued_is_dropped(self):
        with self.down():
            history_store.append_message("dm:U1", "dm", "assistant", "doomed")
        history_store.delete_containing("doomed")
        with self.up():
            embed_queue.drain()
        self.assertEqual(embed_queue.count(), 0)
        self.assertEqual(self.rows(), [])

    def test_a_failed_re_embed_after_an_edit_is_queued(self):
        with self.up():
            history_store.append_message("dm:U1", "dm", "assistant", "old text")
        with self.down():
            self.assertEqual(history_store.replace_content("old text", "new text"), 1)
        self.assertEqual(embed_queue.count(), 1)
        with self.up():
            embed_queue.drain()
        content, embedding, _, _ = self.rows()[0]
        self.assertEqual(content, "new text")
        self.assertEqual(json.loads(embedding), VECTOR)


if __name__ == "__main__":
    unittest.main()
