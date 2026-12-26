"""Match a name as it was heard with the names that really exist.

Speech recognition writes "Shive Kumar" or "Sivakumar" for a contact saved as "Shiva Kumar". Spelling differs, but the sound is close.
"""

import difflib
import re
import unicodedata

SOUNDS = [
    (r"ksh|x", "ks"), (r"sh|sch", "s"), (r"th", "t"), (r"dh", "d"), (r"bh", "b"), (r"ph", "f"), (r"gh", "g"), (r"kh|ck|q", "k"), (r"jh|z", "j"),
    (r"ch", "%"), (r"c", "k"), (r"%", "c"), (r"w", "v"), (r"ee|ie|ea|y", "i"), (r"oo|ou", "u"), (r"au|ow", "o"), (r"h(?=[^aeiou]|$)", ""),
]  # fmt: skip
SWAPS = [("sh", "s"), ("bh", "b"), ("th", "t"), ("dh", "d"), ("ph", "f"), ("v", "w"), ("ksh", "x"), ("k", "c"), ("ee", "i"), ("oo", "u"), ("j", "z")]


def simple(text: str) -> str:
    """Small letters and digits only, so that emoji, dots and accents do not matter. Telugu and Hindi letters stay."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(" " if unicodedata.category(letter)[0] in "PZSC" else letter for letter in text if unicodedata.category(letter) != "Mn" or ord(letter) > 0x36F)
    return re.sub(r"\s+", " ", text).strip()


def sound(word: str) -> str:
    """How a word sounds, roughly: Shiva and Siva are both 'siva'."""
    word = simple(word).replace(" ", "")
    for pattern, letters in SOUNDS:
        word = re.sub(pattern, letters, word)
    return re.sub(r"(.)\1+", r"\1", word)


def _alike(said: str, real: str) -> float:
    """Two single words."""
    if said == real:
        return 1
    a, b = sound(said), sound(real)
    if not a or not b:
        return 0
    if a == b:
        return 0.97
    bones, others = re.sub(r"(?<=.)[aeiou]", "", a), re.sub(r"(?<=.)[aeiou]", "", b)
    if bones == others and len(bones) > 1 and abs(len(a) - len(b)) < 3:
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio() * 0.95


def score(said: str, real: str) -> float:
    """How well a spoken name fits a real one, from 0 to 1. A part of the name, such as the first name, fits well too."""
    heard, words = simple(said).split(), simple(real).split()
    if not heard or not words:
        return 0
    if heard == words:
        return 1
    parts = [max(_alike(word, other) for other in words) for word in heard]
    whole = sum(parts) / len(parts) if min(parts) >= 0.7 else 0
    # "sivakumar" is "Shiva Kumar", and "data base" is "Database".
    joined = "".join(heard)
    for start in range(len(words)):
        for end in range(start + 1, min(len(words), start + 4) + 1):
            if end - start > 1 or len(heard) > 1:
                whole = max(whole, _alike(joined, "".join(words[start:end])) * 0.995)
    return whole - 0.008 if whole and len(words) > len(heard) else whole


def beginnings(said: str) -> list[str]:
    """What to type in a search box that only finds exact spellings: the first letters, spelled in the likely ways."""
    words = simple(said).split()
    if not words:
        return []
    first = words[0]
    found = [first[:4] if re.match(r"[sbtdpk]h", first) else first[:3]]
    for one, other in SWAPS:
        for old, new in ((one, other), (other, one)):
            at = first[:4].find(old)
            if at >= 0 and old + "h" not in first[:4] and not (at > 1 and len(old) == 1 and len(new) == 1):
                found.append((first[:at] + new + first[at + len(old) :])[: 4 if at == 0 and len(new) > 1 else 3])
    return list(dict.fromkeys(found))[:3]


def best(said: str, choices: list, name=lambda choice: choice, least: float = 0.8) -> tuple[list, bool]:
    """The choices that fit, best first, and whether the first one is clearly the one that was meant."""
    ranked = sorted(((score(said, name(choice)), number, choice) for number, choice in enumerate(choices)), key=lambda item: (-item[0], item[1]))
    ranked = [item for item in ranked if item[0] >= least]
    if not ranked:
        return [], False
    # Siva Kumar and Shiva Kumar sound the same, so the spelling that was heard does not decide between them.
    close = [item for item in ranked if ranked[0][0] - item[0] <= 0.075]
    return [item[2] for item in ranked], len(close) == 1 and ranked[0][0] >= 0.85
