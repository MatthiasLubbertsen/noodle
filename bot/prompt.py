import re

import config
from bot import features, state


def load_prompt(chat: bool = True) -> str:
    """the persona prompt without the parts that don't apply. those parts are wrapped in
    <!-- if:NAME --> ... <!-- endif:NAME --> in prompts/system_prompt.md, the markers themselves
    never reach the model. NAME is a feature from bot/features.py (dropped when it's off), or
    "chat": tools, memory and answering people, which a one-off scheduled message has none of."""
    text = config.SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")

    def section(m: re.Match) -> str:
        on = chat if m.group(1) == "chat" else features.enabled(m.group(1))
        return m.group(2) if on else ""

    return re.sub(r"<!-- if:(\w+) -->\n?(.*?)<!-- endif:\1 -->\n?", section, text, flags=re.DOTALL)


def load_into_state() -> None:
    """both versions: SYSTEM_PROMPT for replies, VOICE_PROMPT for scheduled one-off messages."""
    state.SYSTEM_PROMPT = load_prompt()
    state.VOICE_PROMPT = load_prompt(chat=False)
