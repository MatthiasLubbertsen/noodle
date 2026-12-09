import unittest
from unittest import mock

from bot import github
from bot.chunk import chunk_response


class ChunkLinkTests(unittest.TestCase):
    def test_lone_link_joins_previous(self):
        self.assertEqual(
            chunk_response("pr #101 does x.\n\n<https://github.com/a/b/pull/101|github.com/a/b/pull/101>"),
            ["pr #101 does x. <https://github.com/a/b/pull/101|github.com/a/b/pull/101>"],
        )

    def test_labelled_link_with_spaces(self):
        self.assertEqual(chunk_response("hi\n\n<https://a.dev|the pr>"), ["hi <https://a.dev|the pr>"])

    def test_normal_paragraphs_stay_split(self):
        self.assertEqual(chunk_response("a\n\nsee https://a.dev"), ["a", "see https://a.dev"])

    def test_link_only_reply_is_kept(self):
        self.assertEqual(chunk_response("https://a.dev"), ["https://a.dev"])


class LinkedContextTests(unittest.TestCase):
    def test_reads_each_pr_once(self):
        text = "summarize <https://github.com/o/r/pull/101|https://github.com/o/r/pull/101>"
        with mock.patch("bot.github._issue", return_value="pr #101 real desc") as issue:
            self.assertEqual(github.linked_context(text), "pr #101 real desc")
        issue.assert_called_once_with("o/r", "101")

    def test_no_link_no_call(self):
        with mock.patch("bot.github._issue") as issue:
            self.assertEqual(github.linked_context("hi https://github.com/o/r"), "")
        issue.assert_not_called()

    def test_failure_is_empty(self):
        with mock.patch("bot.github._issue", side_effect=OSError):
            self.assertEqual(github.linked_context("github.com/o/r/issues/3"), "")


if __name__ == "__main__":
    unittest.main()
