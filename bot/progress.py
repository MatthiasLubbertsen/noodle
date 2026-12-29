"""the "on it" message: when a reply needs tools and isn't ready ONIT_SECONDS after the
first tool call started, noodle says it's on it, keeps typing, and the real answer follows as
its own message. fast tool calls stay one message: nothing is sent if the answer is ready
before the timer.

who writes it: the main model's own text, if it sent some along with the tool call (some do,
"lemme check"), else a cheap model (ONIT_MODEL) writes one short line in noodle's voice. never a
hand-written list. if both fail nothing is sent, the typing indicator still shows.

only in dms and in threads, never as a top-level message in a channel (noise).
"""
import logging
import re
import threading

import config
from bot import state
from bot.netlog import log_hcai

logger = logging.getLogger("noodle")

ONIT_SECONDS = 4.0

PROMPT = (
    "you are noodle, a friendly slack bot. you write lowercase only, casual, like a friend texting, "
    "with a light dry streak. someone asked you something and you're working on it, it takes a moment. "
    "write ONE short message (max 10 words) saying you're on it, ideally hinting at what you're doing. "
    "no results, no promises of how long, no questions, no emoji, no greeting, no quotes, no names of "
    "tools or functions, no swearing (never damn, hell, god, omg, gosh, jeez or any form of them). "
    "just the message.\n\nwhat they asked: {ask}\nwhat you're doing: {doing}"
)

# plain words for what a tool does, so the cheap model can hint at it without a function name
_DOING = {
    "run_code": "running some code",
    "fetch_url": "reading a web page",
    "web_search": "searching the web",
    "summarize_thread": "reading a slack thread",
    "search_slack_messages": "searching slack",
    "fetch_slack_message": "reading a slack message",
    "search_memory": "digging through your memory",
    "get_journal": "reading the journal",
    "github": "looking at github",
    "parcels": "checking where a parcel is",
    "maintenance": "starting a maintenance job",
    "hackatime": "checking coding time",
    "sailors_log": "setting up coding updates for a channel",
    "get_weather": "checking the weather",
    "freedom": "talking to freedom",
}


def allowed(origin: dict | None) -> bool:
    """dms and threads only: a top-level channel message never gets an "on it"."""
    return bool(origin and origin.get("channel") and (origin.get("is_dm") or origin.get("thread_ts")))


def _cheap_line(ask: str, tools: list[str]) -> str | None:
    doing = ", ".join(dict.fromkeys(_DOING.get(t, "looking something up") for t in tools)) or "looking something up"
    try:
        raw = state.client.chat.completions.with_raw_response.create(
            model=config.ONIT_MODEL,
            messages=[{"role": "user", "content": PROMPT.format(ask=ask[:400], doing=doing)}],
            temperature=0.9,
            max_tokens=40,
        )
    except Exception as exc:  # noqa: BLE001
        log_hcai("chat", str(getattr(exc, "status_code", "error")), detail="on it")
        return None
    log_hcai("chat", str(raw.status_code), detail="on it")
    try:
        return raw.parse().choices[0].message.content or None
    except Exception:  # noqa: BLE001
        return None


def _tidy(text: str | None) -> str | None:
    """one short line, cleaned like any reply, or None if nothing usable is left."""
    from bot.llm import _strip_leaked_tool_names
    from bot.slack_text import _clean_reply

    if not text:
        return None
    text = _strip_leaked_tool_names(_clean_reply(text)).strip().strip('"').strip()
    text = re.sub(r"\s*\n\s*", " ", text)
    if not text or len(text) > 200:
        return None
    return text


class OnIt:
    """one per reply. start() at the first tool round, finish() when the answer is ready."""

    def __init__(self, origin: dict | None, ask: str):
        self.origin = origin
        self.ask = ask
        self.enabled = allowed(origin)
        self.sent = False
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self._model_text: str | None = None
        self._tools: list[str] = []
        self._done = False

    def start(self, model_text: str | None, tools: list[str]) -> None:
        """called for every tool round; the timer runs from the first one only."""
        if not self.enabled:
            return
        with self._lock:
            if self._done:
                return
            if model_text and not self._model_text:
                self._model_text = model_text
            self._tools.extend(t for t in tools if t not in self._tools)
            if self._timer is None:
                self._timer = threading.Timer(ONIT_SECONDS, self._fire)
                self._timer.daemon = True
                self._timer.start()

    def finish(self) -> None:
        with self._lock:
            self._done = True
            if self._timer is not None:
                self._timer.cancel()

    def _fire(self) -> None:
        with self._lock:
            if self._done:
                return
            model_text = self._model_text
            tools = list(self._tools)
        text = _tidy(model_text) or _tidy(_cheap_line(self.ask, tools))
        channel = self.origin["channel"]
        thread_ts = self.origin.get("thread_ts")
        # posted while holding the lock: finish() waits for it, so the "on it" can never land
        # after the answer (the answer is only posted once ask_noodle has returned)
        with self._lock:
            if self._done or not text:
                # the answer got there while the line was being written: say nothing
                if not text:
                    logger.info("on it: no line to send (model text and cheap model both empty)")
                return
            try:
                payload = {"channel": channel, "text": text}
                if thread_ts:
                    payload["thread_ts"] = thread_ts
                state.app.client.chat_postMessage(**payload)
                self.sent = True
                logger.info("on it: sent %r (tools %s)", text, ", ".join(tools))
            except Exception:  # noqa: BLE001
                logger.exception("on it: could not post")
                return
        # posting a message clears "noodle is typing..." in slack: show it again right away
        # instead of waiting for the next refresh
        try:
            from bot import rtm

            rtm.send_typing(channel, thread_ts)
        except Exception:  # noqa: BLE001
            logger.debug("on it: could not re-send typing", exc_info=True)
