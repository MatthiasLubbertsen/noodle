import unittest

from bot.slack_text import slack_format


class SlackFormatTests(unittest.TestCase):
    def test_html_anchor_becomes_slack_link(self):
        self.assertEqual(slack_format('see <a href="https://x.dev/a">this</a>'), "see <https://x.dev/a|this>")

    def test_image_only_anchor_and_img_tags(self):
        out = slack_format('<a href="https://x.dev/p.png"><img src="https://x.dev/p.png" width="3"></a>')
        self.assertEqual(out, "<https://x.dev/p.png|x.dev/p.png>")

    def test_cut_off_tag_is_dropped(self):
        self.assertEqual(slack_format('hi <img src="https://raw.githubuserconte'), "hi ")

    def test_slack_markup_untouched(self):
        text = "<@U123> <#C123|hq> <!subteam^S1|@x> <https://a.dev|a>"
        self.assertEqual(slack_format(text), text)

    def test_markdown_image_heading_rule(self):
        self.assertEqual(slack_format("## hi\n---\n![pic](https://a.dev/p.png)"), "*hi*\n<https://a.dev/p.png|pic>")

    def test_bare_url_and_bold(self):
        self.assertEqual(slack_format("**new** https://github.com/a/b/pull/1"),
                         "*new* <https://github.com/a/b/pull/1|github.com/a/b/pull/1>")

    def test_idempotent(self):
        text = "**x** https://a.dev ## no\n# head"
        self.assertEqual(slack_format(slack_format(text)), slack_format(text))

    def test_code_left_alone(self):
        self.assertEqual(slack_format("`<b>x</b>`"), "`<b>x</b>`")


if __name__ == "__main__":
    unittest.main()
