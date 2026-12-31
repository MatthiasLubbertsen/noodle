import unittest
from unittest import mock

from bot import github, github_watch


def _n(**subject):
    return {"id": "1", "reason": "state_change", "updated_at": "t",
            "repository": {"full_name": "a/b"},
            "subject": {"title": "fix it", "type": "PullRequest",
                        "url": "https://api.github.com/repos/a/b/pulls/7", **subject}}


class SubjectDetailTests(unittest.TestCase):
    def test_merged_pr_says_merged(self):
        with mock.patch("bot.github._get", return_value={"state": "closed", "merged": True}):
            self.assertEqual(github.subject_detail(_n()), "merged")

    def test_closed_unmerged_pr(self):
        with mock.patch("bot.github._get", return_value={"state": "closed", "merged": False}):
            self.assertEqual(github.subject_detail(_n()), "closed (not merged)")

    def test_failure_is_empty_not_an_error(self):
        with mock.patch("bot.github._get", side_effect=OSError("down")):
            self.assertEqual(github.subject_detail(_n()), "")

    def test_facts_include_the_state(self):
        with mock.patch("bot.github.subject_detail", return_value="merged"):
            self.assertIn("now merged", github_watch.format_facts([_n()]))


class ArchivedRepoTests(unittest.TestCase):
    """real incident: hackclub/guides was archived, the dm only said a pr there was closed."""

    PR = {"state": "closed", "merged": False}

    def _get(self, repo):
        def get(path, *_a, **_k):
            if path == "/repos/a/b":
                if isinstance(repo, Exception):
                    raise repo
                return repo
            return self.PR
        return mock.patch("bot.github._get", side_effect=get)

    def test_archived_repo_is_in_the_facts(self):
        with self._get({"archived": True}):
            self.assertEqual(github.subject_detail(_n()), "closed (not merged); " + github.ARCHIVED_NOTE)
            self.assertIn(github.ARCHIVED_NOTE, github_watch.format_facts([_n()]))

    def test_normal_repo_says_nothing_about_it(self):
        with self._get({"archived": False}):
            self.assertEqual(github.subject_detail(_n()), "closed (not merged)")

    def test_unreadable_repo_keeps_the_pr_state(self):
        with self._get(OSError("down")):
            self.assertEqual(github.subject_detail(_n()), "closed (not merged)")

    def test_repo_action_says_archived(self):
        repo = {"full_name": "a/b", "stargazers_count": 0, "forks_count": 0, "open_issues_count": 0,
                "default_branch": "main", "pushed_at": "t", "private": False, "html_url": "u", "archived": True}
        with self._get(repo), mock.patch("bot.github.configured", return_value=True):
            self.assertIn(github.ARCHIVED_NOTE, github.query("repo", repo="a/b"))

    def test_manual_reason_cannot_read_as_manually_closed(self):
        with self._get({"archived": True}):
            facts = github_watch.format_facts([{**_n(), "reason": "manual"}])
        self.assertNotIn("manual", facts)
        self.assertIn("he follows this thread", facts)


class CommentCleanupTests(unittest.TestCase):
    def test_html_and_headings_are_gone_before_cutting(self):
        body = ('### Screenshots (demo data) for `ed84f424`\n<a href="https://raw.githubusercontent.com/x/01.png">'
                '<img src="https://raw.githubusercontent.com/x/01.png" width="300"></a> ' + "word " * 60)
        out = github._plain_comment(body)
        self.assertNotIn("<", out)
        self.assertNotIn("###", out)
        self.assertTrue(out.startswith("Screenshots (demo data)"))
        self.assertLessEqual(len(out), 203)


class OwnPrTests(unittest.TestCase):
    def _run(self, items, author):
        saved = {}
        with mock.patch("bot.github.notifications", return_value=items), \
             mock.patch("bot.github._get", return_value={"user": {"login": author}}), \
             mock.patch("bot.github_watch._load_seen", return_value={}), \
             mock.patch("bot.github_watch._save_seen", side_effect=saved.update), \
             mock.patch("config.GITHUB_USER", "MatthiasLubbertsen"):
            return github_watch.new_notifications(), saved

    def test_own_pr_is_skipped_and_marked_seen(self):
        got, saved = self._run([_n()], "matthiaslubbertsen")
        self.assertEqual(got, [])
        self.assertEqual(saved, {"1": "t"})

    def test_someone_elses_pr_still_comes_through(self):
        got, _ = self._run([_n()], "someone")
        self.assertEqual(len(got), 1)

    def test_ci_failure_still_comes_through(self):
        ci = {"id": "2", "reason": "ci_activity", "updated_at": "t", "repository": {"full_name": "a/b"},
              "subject": {"title": "CI failed", "type": "CheckSuite", "url": None}}
        got, _ = self._run([ci], "matthiaslubbertsen")
        self.assertEqual(got, [ci])


if __name__ == "__main__":
    unittest.main()
