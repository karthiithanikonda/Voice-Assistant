"""Clean up what the student said and turn number words into digits."""

import re
from dataclasses import dataclass, field

UNITS = {
    word: number
    for number, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen".split()
    )
}
TENS = {
    word: number * 10 for number, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)
}
SCALES = {
    "hundred": 100, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "million": 1_000_000,
    "crore": 10_000_000, "crores": 10_000_000, "billion": 1_000_000_000,
}  # fmt: skip
NUMBER_WORD = re.compile(
    rf"\b(?:{'|'.join([*UNITS, *TENS, *SCALES])})(?:[\s-]+(?:and\s+)?(?:{'|'.join([*UNITS, *TENS, *SCALES])})\b)*"
    r"(?:\s+point(?:\s+(?:zero|one|two|three|four|five|six|seven|eight|nine))+)?\b",
    re.I,
)


@dataclass
class Reply:
    """What the assistant says aloud, what it shows, and what the page can add to it."""

    say: str
    show: str = ""  # Markdown; the spoken words are shown when this is empty
    kind: str = "chat"
    data: dict = field(default_factory=dict)
    ok: bool = True


def _one_number(match: re.Match) -> str:
    text = match.group()
    words = re.split(r"[\s-]+", text.lower())
    decimals = ""
    if "point" in words:
        at = words.index("point")
        decimals = "." + "".join(str(UNITS[word]) for word in words[at + 1 :])
        words = words[:at]
    words = [word for word in words if word != "and"]
    values = [UNITS.get(word, TENS.get(word)) for word in words]
    # "one two three" is dictated digit by digit.
    if len(words) > 1 and all(value is not None and value < 10 for value in values):
        return "".join(map(str, values)) + decimals
    total = part = 0
    for word in words:
        if word == "hundred":
            part = max(part, 1) * 100
        elif word in SCALES:
            total += max(part, 1) * SCALES[word]
            part = 0
        else:
            part += UNITS.get(word, TENS.get(word, 0))
    return f"{total + part}{decimals}"


def digits(text: str) -> str:
    """'twenty five plus two lakh' becomes '25 plus 200000'."""
    text = NUMBER_WORD.sub(_one_number, text)
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)  # 1,00,000
    return re.sub(
        r"\b(\d+(?:\.\d+)?)\s+(hundred|thousand|lakhs?|million|crores?|billion)\b",
        lambda m: f"{float(m[1]) * SCALES[m[2].lower()]:.10g}".replace("e+", "*10^"),
        text,
        flags=re.I,
    )


POLITE = re.compile(
    r"^(?:(?:please|kindly|ok|okay|now|so|just|and|then|also|hey|bro|um|uh|yeah|yes|hello|hi)[\s,]+(?=\w+ \w|open|close|play|pause|stop)|"
    r"(?:can|could|would|will) you (?:please )?|"
    r"i (?:want|need|would like) (?:you )?to (?!know\b|learn\b|be\b)|i'd like (?:you )?to |(?:let's|let us) |go and |go ahead and )",
    re.I,
)


def tidy(text: str, name: str = "Nova") -> str:
    """Remove the wake word, polite phrases and extra spaces."""
    text = re.sub(r"\s+", " ", text.replace("\u2019", "'")).strip()
    text = strip_wake(text, name)[1]
    while (shorter := POLITE.sub("", text)) != text:
        text = shorter
    if match := re.fullmatch(rf"((?:close|exit|quit|stop|shut down|good ?bye|bye)(?: the)?) {re.escape(name)}((?: app| application)?)[.!]*", text, re.I):
        return f"{match[1]} nova{match[2]}"
    text = re.sub(rf"(?:[\s,]+(?:please|for me|right now|quickly|{re.escape(name)}))+[.!?]*$", "", text, flags=re.I)
    return re.sub(r"(?<=[\w)])[.?!]+$", "", text).strip()


# What a command or a question can start with, after the assistant's name.
STARTS = re.compile(
    r"(?:please|can|could|would|will|open|close|play|pause|stop|search|find|google|visit|go|start|launch|show|tell|give|set|turn|mute|unmute|increase|"
    r"decrease|create|make|add|take|remind|wake|arrange|organi[sz]e|sort|clean|undo|lock|minimi[sz]e|suggest|solve|calculate|convert|differentiate|"
    r"integrate|explain|define|describe|help|weather|time|what|what's|who|where|when|why|how|which)\b",
    re.I,
)


def _sound(text: str) -> str:
    """Only the consonants matter, because speech recognition often mixes up vowels, v and w."""
    return re.sub(r"[^a-z]", "", re.sub(r"[aeiou]+", "a", text.lower().replace("w", "v").replace("y", "")))


def _misheard(text: str, name: str) -> str | None:
    """'Innova open YouTube' and 'pehnawa open YouTube' are 'Nova' and 'Hey Nova'. Returns what follows the name."""
    words, wanted = text.split(), _sound(name)
    for count in range(1, min(4, len(words))):
        rest = " ".join(words[count:])
        if len(wanted) > 2 and _sound("".join(words[:count])).endswith(wanted) and STARTS.match(rest):
            return rest
    return None


def strip_wake(text: str, name: str) -> tuple[bool, str]:
    """Find 'Nova' or 'Hey Nova' at the start. Returns whether it was there, and the rest."""
    found = re.match(rf"\s*(?:(?:hey|hi|hello|ok|okay)[\s,]+)?{re.escape(name)}\b[\s,.!?]*", text, re.I)
    if not found:
        rest = _misheard(text, name)
        return rest is not None, text if rest is None else rest
    rest = text[found.end() :].strip()
    return True, rest or ("hello" if re.match(r"\s*(?:hey|hi|hello)\b", text, re.I) else "")


def number(value: float) -> str:
    """Write a number without a pointless '.0' or a long tail."""
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}"
    return f"{value:,.6g}" if abs(value) < 1 else f"{value:,.4f}".rstrip("0").rstrip(".")


def plain(markdown: str, limit: int = 420) -> str:
    """The part of a written answer that makes sense when read aloud."""
    text = re.sub(r"```.*?(?:```|$)", " ", markdown, flags=re.S)
    text = re.sub(r"\$\$.*?\$\$|^\s*\|.*$", " ", text, flags=re.S | re.M)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*(?:#+|[-*+]|\d+\.|>)\s+", "", text, flags=re.M)
    text = re.sub(r"\s+", " ", re.sub(r"[*_`#$\\]+", "", text)).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(mark) for mark in (". ", "? ", "! ", "। "))
    return cut[: end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…"
