import re


def chunk_response(text: str):
    """split a reply into slack messages: one message per paragraph.

    paragraphs are separated by a blank line. a paragraph is NEVER cut
    mid-way, no matter how long - slack's own per-message limit is far
    bigger than anything the model realistically writes.
    """
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    # a paragraph that is only a link (or links) belongs to the sentence before it, not in a
    # message of its own. real incident: "pr #101 does x." and the bare link went out as two
    # messages after he asked for the link in the text.
    merged: list[str] = []
    for p in parts:
        if merged and _ONLY_LINKS.fullmatch(p):
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged or [text.strip()]


_ONLY_LINKS = re.compile(r"(?:\s*(?:<https?://[^>]+>|https?://\S+)[.,!]?)+\s*")
