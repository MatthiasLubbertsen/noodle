import difflib
import logging
import re

import config
from bot import state
from bot.clean_words import scrub

logger = logging.getLogger("noodle")

# a reply this close to one of noodle's own recent messages is a repeat
REPEAT_RATIO = 0.9
_MIN_REPEAT_CHARS = 25


def _comparable(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", (text or "").lower()).split())


def repeats_recent_reply(text: str, history: list[dict]) -> bool:
    """true when `text` repeats (or nearly repeats) one of noodle's own recent
    assistant messages. real incident: "ow I did not make that" and "nah I won't
    do it rn" were both answered with the end-of-day wrap-up, word for word, from
    the last assistant turn in history. short replies are never flagged."""
    new = _comparable(text)
    if len(new) < _MIN_REPEAT_CHARS:
        return False
    # the whole live history, not just the last few turns: scheduled dms (the
    # wrap-up, morning messages) flood the dm, so a repeat of an older one slid
    # out of a small window and got sent again.
    for message in history:
        if message.get("role") != "assistant":
            continue
        old = _comparable(message.get("content") or "")
        if not old:
            continue
        if old == new or difflib.SequenceMatcher(None, old, new).ratio() >= REPEAT_RATIO:
            return True
    return False


def _is_dm(event: dict) -> bool:
    return event.get("channel_type") == "im" or str(event.get("channel", "")).startswith("D")


def _mention_in_text(text: str) -> bool:
    return any(f"<@{mid}>" in text for mid in state.MENTION_IDS)


def _matthias_day_pinged(text: str) -> bool:
    """did this message OPEN with an @matthias-day ping - the real daily
    recap, not just someone mentioning the group/ping in casual
    conversation? (e.g. "can i copy ur matthias-day idea for my channel" is
    NOT a ping, even though the text "matthias-day" appears in it - a real
    ping always starts with the mention, so anchoring the match to the
    start of the message is what tells the two apart.)
    """
    if not text:
        return False
    stripped = text.lstrip()
    if config.MATTHIAS_DAY_GROUP_ID and stripped.startswith(
        f"<!subteam^{config.MATTHIAS_DAY_GROUP_ID}"
    ):
        return True
    # also catches a plain typed "@matthias-day"/"matthias-day" that slack
    # didn't expand into a real mention - still only at the start.
    if re.match(r"@?matthias-day\b", stripped, re.IGNORECASE):
        return True
    # rare slack glitch: the mention sometimes renders as a literal "@…"
    # (a collapsed/broken autocomplete) instead of expanding at all - only
    # counted as a ping when immediately followed by "today", to avoid
    # matching an unrelated message that happens to start with "@someone".
    return bool(re.match(r"@…\s*today\b", stripped, re.IGNORECASE))


def _clean_text(text: str) -> str:
    # drop our OWN mention entirely (e.g. "@noodle") so the model never parrots
    # its own ping back.
    for mid in state.MENTION_IDS:
        text = re.sub(rf"<@{mid}(?:\|[A-Z0-9]+)?>", "", text)
    # IMPORTANT: leave every other slack mention exactly as slack sends it
    # (e.g. <#C0C78SG9L|hq> and <@U09UE480JHH|bob>). slack ONLY renders a real
    # mention when the full <...> form is used, so the model copies the id into
    # <#CHANNELID> / <@USERID> when it replies. we do NOT reformat mentions here.
    return re.sub(r"\s{2,}", " ", text).strip()


def strip_reasoning(text: str) -> str:
    """the model's text without any chain-of-thought / reasoning blocks."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL | re.IGNORECASE)
    return re.sub(r"<reasoning>.*?</reasoning>", "", text, flags=re.DOTALL | re.IGNORECASE)


def _clean_reply(text: str) -> str:
    # never forward any chain-of-thought / reasoning to slack
    if not text:
        return ""
    return slack_format(_no_dashes(strip_reasoning(text).strip()))


def slack_format(text: str) -> str:
    """slack formatting for ANY text noodle posts, model-written or not: github markdown and
    html turned into slack's own markup, urls as rich links. safe to run twice. real incident:
    a plain-text github fallback dm showed a bot comment's raw `### Screenshots <a href=...><img
    src=...` and bare urls, because only model replies were ever cleaned. it also scrubs the
    words matthias never wants to see (bot/clean_words.py), so nothing noodle posts carries
    them, whoever wrote it."""
    return scrub(_tidy_links(_slack_markdown(text or "")))


# html that shows up in github comments, readmes and the like. a fixed list of tag names, so
# slack's own <@U...>, <#C...>, <!subteam^...> and <url|label> are never touched.
_HTML_TAGS = (
    "a|abbr|b|blockquote|br|center|code|dd|del|details|div|dl|dt|em|font|h[1-6]|hr|i|img|"
    "ins|kbd|li|ol|p|picture|pre|s|samp|small|source|span|strike|strong|sub|summary|sup|"
    "table|tbody|td|tfoot|th|thead|tr|tt|u|ul|video"
)


def _strip_html(text: str) -> str:
    text = re.sub(r"<!--.*?(?:-->|$)", "", text, flags=re.DOTALL)
    # <a href="url">label</a> -> <url|label> (or the bare url when the label is only an image)
    def anchor(m: re.Match) -> str:
        url = m.group(1)
        label = re.sub(rf"</?(?:{_HTML_TAGS})\b[^>]*>", "", m.group(2), flags=re.IGNORECASE).strip()
        return f"<{url}|{label}>" if label else url

    text = re.sub(
        r"<a\b[^>]*?href=[\"']?(https?://[^\"'\s>]+)[^>]*>(.*?)</a\s*>",
        anchor, text, flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(rf"</?(?:{_HTML_TAGS})\b[^>]*>", "", text, flags=re.IGNORECASE)
    # a tag cut off at the end of a truncated text: `... <img src="https://raw.githubuserconte`
    return re.sub(rf"<(?:{_HTML_TAGS})\b[^>]*$", "", text, flags=re.IGNORECASE)


def _slack_markdown(text: str) -> str:
    """the model writes github markdown out of habit, slack shows it raw (real incident:
    "matthias just sent **130** messages" with the stars visible). `**x**`/`__x__` become
    slack's `*x*`, `~~x~~` becomes `~x~`, `[label](url)` becomes `<url|label>` and a
    `# heading` line becomes a bold line. images (`![alt](url)`) become plain links, html
    tags are stripped (an `<a href>` becomes a slack link), `---` rules disappear. code
    spans and code blocks are left alone."""

    def fix(part: str) -> str:
        part = _strip_html(part)
        part = re.sub(r"!\[([^\]\n]*)\]\((https?://[^)\s]+)\)", lambda m: f"<{m.group(2)}|{m.group(1)}>" if m.group(1) else m.group(2), part)
        part = re.sub(r"(?m)^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$\n?", "", part)
        part = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"*\1*", part)
        part = re.sub(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)", r"_\1_", part)
        part = re.sub(r"~~(?=\S)(.+?)(?<=\S)~~", r"~\1~", part)
        part = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", r"<\2|\1>", part)
        return re.sub(r"(?m)^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", r"*\1*", part)

    parts = re.split(r"(```.*?```|`[^`\n]*`)", text, flags=re.DOTALL)
    return "".join(p if p.startswith("`") else fix(p) for p in parts)


_URL = re.compile(r"<(https?://[^|>\s]+)(?:\|([^>]*))?>|(?<![<|/\w])(https?://[^\s<>|`]+)")


def _tidy_links(text: str) -> str:
    """every url goes out as slack's rich text link without the scheme in the visible part
    (`<https://go.example.com/docs|go.example.com/docs>`), never as a bare url, and a stray
    space before sentence punctuation after it ("link . it'll") is closed up. code spans are
    left alone."""

    def link(m: re.Match) -> str:
        if m.group(1):  # already <url> or <url|label>
            url, label = m.group(1), m.group(2)
            return f"<{url}|{label}>" if label else f"<{url}|{_shown(url)}>"
        url = m.group(3)
        trail = ""
        while url and url[-1] in ".,!?;:)":
            trail = url[-1] + trail
            url = url[:-1]
        return f"<{url}|{_shown(url)}>{trail}"

    parts = re.split(r"(`[^`]*`)", text)
    parts = [p if p.startswith("`") else _URL.sub(link, p) for p in parts]
    text = "".join(parts)
    return re.sub(r"(?<=>)[ \t]+(?=[.,!?](?:\s|$))", "", text)


def _shown(url: str) -> str:
    return re.sub(r"^https?://", "", url).rstrip("/")


def _no_dashes(text: str) -> str:
    """noodle never writes em dashes (or en dashes): the persona prompt says so, and this
    is the backstop for when the model does anyway. a dash between numbers is a range
    ("9\u201315" -> "9-15"), a dash at the end or start of a line just goes away, anything
    else reads as a comma. line breaks are never touched (they separate slack messages)."""
    dash = "[\u2013\u2014\u2015]"
    text = re.sub(rf"(?<=\d)[ \t]*{dash}[ \t]*(?=\d)", "-", text)
    text = re.sub(rf"[ \t]*{dash}[ \t]*(?=\n|$)", "", text)
    text = re.sub(rf"(?m)^[ \t]*{dash}[ \t]*", "", text)
    return re.sub(rf"[ \t]*{dash}[ \t]*", ", ", text)


def _parse_slack_ref(ref: str):
    # message permalink: archives/Cxxxx/p<10 digits><6 digits>
    m = re.search(r"archives/(C[0-9A-Z]+)/p(\d{10})(\d{1,6})", ref)
    if m:
        return m.group(1), f"{m.group(2)}.{m.group(3)}"
    # a channel mention pasted directly: <#Cxxxx> or <#Cxxxx|name>
    m_c = re.search(r"<#(C[0-9A-Z]+)", ref)
    if m_c:
        return m_c.group(1), None
    # bare channel id
    m_b = re.match(r"(C[0-9A-Z]+)$", ref.strip())
    if m_b:
        return m_b.group(1), None
    # query-string form: ?thread_ts=1493223429.243531&cid=C0C78SG9L
    m2 = re.search(r"cid=([C0-9A-Z]+)", ref)
    m3 = re.search(r"thread_ts=(\d+\.\d+)", ref)
    if m2 and m3:
        return m2.group(1), m3.group(1)
    # raw "C123:1493223429.243531"
    m4 = re.match(r"(C[0-9A-Z]+):(\d+\.\d+)", ref.strip())
    if m4:
        return m4.group(1), m4.group(2)
    # channel url without a specific message: archives/Cxxxx
    m5 = re.search(r"archives/(C[0-9A-Z]+)(?!/\w)", ref)
    if m5:
        return m5.group(1), None
    return None, None


def _channel_link(cid: str) -> str:
    # resolve a channel id to a slack-renderable link (<#C123|name>)
    try:
        info = state.app.client.conversations_info(channel=cid)
        if info.get("ok"):
            ch = info.get("channel", {}) or {}
            if ch.get("is_im"):
                return "dm"
            name = ch.get("name")
            if name:
                return f"<#{cid}|{name}>"
    except Exception:  # noqa: BLE001
        logger.exception("conversations_info failed for %s", cid)
    # fallback to the public flaron directory
    from bot import directory

    name = directory.lookup_channel_name(cid)
    if name:
        return f"<#{cid}|{name}>"
    return f"<#{cid}>"
