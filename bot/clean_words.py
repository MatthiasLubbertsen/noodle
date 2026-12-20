"""words noodle must never write, and the guard that keeps them out of slack.

matthias never wants "damn" or "hell" in any form (dammit, goddamn, hella, what the hell,
minced or half-written ones like darn, heck, d*mn, h3ll), nor god, jesus, christ, lord or
anything religious as an exclamation (oh my god, omg, ong, on god, gosh, jeez). real incident,
dec 18: the admin watcher's promotion dm went out as "damn, getting a key to the kingdom?
behave yourself now."

two layers, since the prompt rule alone can drift:
- find_banned() on the model's raw text: the callers (llm.ask_noodle, oneshot.complete) ask
  the model once more with RETRY_NOTE when it slipped.
- scrub() on everything noodle posts (slack_format runs it, so every model reply and every
  scheduled dm passes through it): deterministic, rewrites the common phrases and deletes
  the rest, then tidies the punctuation around what it removed. a no-op on clean text.

whole words only, so hello, shell, he'll, christmas, amsterdam and damage are fine. slack's
own <...> markup (mentions, channels, link urls) and bare urls are never touched; a link's
visible label is.
"""
import re

RETRY_NOTE = (
    "your reply used a word you must never write: damn or hell in any form (dammit, goddamn, "
    "hella, what the hell, darn, dang, heck, d*mn, h*ll), or god, jesus, christ, lord or "
    "anything religious as an exclamation (oh my god, omg, ong, on god, gosh, jeez, good lord). "
    "write the same reply again without any of them. don't swap in another swear and don't "
    "mention this rule."
)

# (word, stretch): stretch allows a repeated letter (daaamn, helllll, omggg). off for words
# where a doubled letter is a normal word (god -> good).
_WORDS = [
    # damn and its minced / half-written forms
    ("damn", True), ("damns", True), ("damned", True), ("damning", True), ("damnit", True),
    ("damnation", True), ("dammit", True), ("damit", True), ("dammed", False), ("dmn", True),
    ("dayum", True), ("dang", True), ("danged", True), ("dangit", True), ("darn", True),
    ("darned", True), ("darnit", True),
    ("goddamn", True), ("goddamned", True), ("goddammit", True), ("goddamnit", True),
    ("goddam", True), ("godamn", True), ("godammit", True),
    # hell and its minced / half-written forms
    ("hell", True), ("hells", True), ("hellish", True), ("hella", True), ("hellfire", True),
    ("hellhole", True), ("hellbent", True), ("hel", False), ("heck", True), ("heckin", True),
    ("hecking", True),
    # religious exclamations
    ("god", False), ("gods", False), ("godly", False), ("gawd", True), ("godawful", True),
    ("godforsaken", True), ("omg", True), ("omfg", True), ("ong", False), ("gosh", True),
    ("golly", True), ("jesus", True), ("jeez", True), ("geez", True), ("jeezus", True),
    ("jeesh", True), ("jeepers", True), ("christ", True), ("lord", False), ("lordy", False),
    # dutch ones, he's dutch
    ("verdomme", True), ("godverdomme", True), ("jezus", True),
]

_LEET = {"a": "a@4", "e": "e3", "i": "i1!", "o": "o0", "s": "s5$", "l": "l1", "g": "g9", "t": "t7"}
_SEP = r"[-._]?"
_EDGE_BEFORE = r"(?<![a-z0-9_])"
_EDGE_AFTER = r"(?![a-z0-9_])"


def _letter(ch: str, interior: bool, stretch: bool) -> str:
    cls = "[" + re.escape(_LEET.get(ch, ch)) + "]"
    if stretch:
        cls += "+"
    if interior:
        # h*ll, d*mn, g*d: a starred letter in the middle (never the first or last one)
        cls = f"(?:{cls}|\\*+)"
    return cls


def _word_pattern(word: str, stretch: bool) -> str:
    last = len(word) - 1
    return _SEP.join(_letter(ch, 0 < i < last, stretch) for i, ch in enumerate(word))


# longest first, so goddamn wins over god and hellish over hell
_WORD_RE = re.compile(
    _EDGE_BEFORE
    + "(?:"
    + "|".join(_word_pattern(w, s) for w, s in sorted(_WORDS, key=lambda ws: -len(ws[0])))
    + ")"
    + _EDGE_AFTER,
    re.IGNORECASE,
)

# exclamations whose words are fine on their own (holy, heavens): banned only as a phrase
_EXCLAMATIONS = re.compile(
    r"\bholy (?:cow|moly|molly|crap|shit|smokes|guacamole)\b|\b(?:good|thank) heavens\b"
    r"|\bheavens'? sake\b|\bheavens to\b",
    re.IGNORECASE,
)

_H = r"(?:hell|heck|h\*ll)"
_G = r"(?:god|gosh|lord|g\*d)"
_D = r"(?:god ?damn|damn|darn|dang|d\*mn)"
# common phrases get a natural replacement before single words are deleted. "\x00" marks a
# removal, so the tidy step only ever touches the text around something it took out.
_PHRASES = [
    (rf"\ba {_H} of (an?)\b", r"quite \1"),
    (rf"\b{_H} (yes|yeah|yea|no|nah|nope)\b", r"\1"),
    (rf"\b(?:in )?the {_H}\b", "\x00"),
    (rf"\b(?:as|like) {_H}\b", "\x00"),
    (rf"\bgo to {_H}\b", "go away"),
    (rf"\bto {_H} with\b", "forget"),
    (rf"\b(?:oh )?my {_G}\b", "wow"),
    (rf"\b(?:good|dear|oh) (?:god|lord|heavens|gosh)\b", "wow"),
    (r"\bom(?:f)?g+\b", "wow"),
    (r"\bfor (?:god|christ|heaven|goodness)'?s sake\b", "\x00"),
    (rf"\bthank {_G}\b", "luckily"),
    (r"\bthank heavens\b", "luckily"),
    (r"\bholy (?:cow|moly|molly|crap|shit|smokes|guacamole)\b", "wow"),
    (r"\bheavens to \w+\b", "wow"),
    (r"\bgod (?:only )?knows\b", "who knows"),
    (r"\bon god\b", "fr"),
    (r"\bong\b", "fr"),
    (r"\bjesus christ\b", "\x00"),
    (rf"\b{_D} it\b", "\x00"),
]
_PHRASES = [(re.compile(p, re.IGNORECASE), r) for p, r in _PHRASES]

# slack markup (<@U..>, <#C..|name>, <url|label>) and bare urls: never scrubbed, except a
# link's label
_SKIP = re.compile(r"(<[^<>\n]*>|https?://[^\s<>()]+)")


def _scannable(text: str) -> str:
    """the text with slack markup and urls blanked out (link labels kept)."""
    def blank(m: re.Match) -> str:
        token = m.group(0)
        if token.startswith("<") and "|" in token and not token.startswith(("<@", "<#", "<!")):
            return " " + token[token.index("|") + 1 : -1] + " "
        return " "
    return _SKIP.sub(blank, text or "")


def find_banned(text: str) -> list[str]:
    """every banned word in text, as written. [] when it's clean."""
    text = _scannable(text)
    return [m.group(0) for m in _EXCLAMATIONS.finditer(text)] + [m.group(0) for m in _WORD_RE.finditer(text)]


def _remove(segment: str) -> str:
    for pattern, repl in _PHRASES:
        segment = pattern.sub(repl, segment)
    return _WORD_RE.sub("\x00", segment)


_STARTS = ".!?"


def _tidy(text: str) -> str:
    """close the gaps left by removed words, only around the "\x00" markers."""
    text = re.sub(r"\x00(?:[ \t]*\x00)+", "\x00", text)
    # a line that was nothing but the removed word(s) goes away entirely
    text = "\n".join(
        ln for ln in text.split("\n") if "\x00" not in ln or ln.replace("\x00", "").strip(" \t,;:.!?")
    )
    out = ""
    pos = 0
    for m in re.finditer(r"[ \t]*\x00[ \t]*", text):
        out += text[pos : m.start()]
        pos = m.end()
        before = out.rstrip(" \t")
        prev = before[-1:] if before else ""
        rest = text[pos:]
        nxt = rest[:1]
        if prev == "(" and nxt == ")":
            # "(damn)" -> nothing, not "()"
            out = before[:-1].rstrip(" \t")
            pos += 1
            if out and text[pos : pos + 1] not in ("", "\n", " ", ",", ".", "!", "?"):
                out += " "
        elif prev in ("", "\n", "(") or prev in _STARTS:
            # removed at the start of a sentence: drop the comma that followed it ("damn, ok")
            punct = re.match(r"[,;:!]+[ \t]*", rest)
            if punct:
                pos += punct.end()
                nxt = text[pos : pos + 1]
            if prev in _STARTS and nxt not in ("", "\n"):
                out = before + " "
            else:
                out = before
        elif nxt in ("", "\n") or nxt in ",.!?;:)":
            # removed at the end of a clause: "cool as hell." -> "cool."
            if prev in ",;:" and nxt in ("", "\n", ".", "!", "?"):
                before = before[:-1]
            out = before
        else:
            out = before + " "
    out += text[pos:]
    return out.strip()


def scrub(text: str) -> str:
    """text with every banned word rewritten or removed. clean text comes back unchanged."""
    if not text or not find_banned(text):
        return text
    parts = _SKIP.split(text)
    for i, part in enumerate(parts):
        if i % 2 == 0:
            parts[i] = _remove(part)
        elif part.startswith("<") and "|" in part and not part.startswith(("<@", "<#", "<!")):
            url, label = part[1:-1].split("|", 1)
            label = _tidy(_remove(label)) or url
            parts[i] = f"<{url}|{label}>"
    return _tidy("".join(parts))
