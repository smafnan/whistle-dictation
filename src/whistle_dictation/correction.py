"""Post-recognition text correction: vocabulary near-misses, filler words and stutters.

The vocabulary matcher and filler lists are a Python port of Handy's
src-tauri/src/audio_toolkit/text.rs (https://github.com/cjpais/Handy),
Copyright (c) 2025 CJ Pais, used under the MIT License; see THIRD_PARTY.md.

Behaviour worth knowing:
- Accented Latin letters are folded before matching (ä→a, ß→ss, é→e), so "Müller"
  is a correction target for "Muller" or "Mueller". Words in other scripts
  (Cyrillic, CJK and so on) are never used as correction targets.
- Phonetic (Soundex) matches get a strong boost, so a common word that sounds like
  a dictionary entry is rewritten too: with "Lyft" in the dictionary, "lift"
  becomes "Lyft". Remove the entry or turn the setting off if that hurts.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

DEFAULT_THRESHOLD = 0.18
MAX_NGRAM = 3
MAX_CANDIDATE_LENGTH = 50

# Tokens that are not words in any supported language, so they are always safe to drop.
UNIVERSAL_FILLER_WORDS = ("uh", "uhm", "umm", "uhh", "uhhh", "ehh", "ehm", "ahm", "hmm", "hm", "mmm")
# Real words elsewhere (German "um", Spanish "ha"): only removed for the chosen language.
LANGUAGE_FILLER_WORDS = {"en": ("um", "ah", "eh"), "de": ("äh", "ähm"), "fr": ("euh",)}

_SOUNDEX_CODES = {**dict.fromkeys("bfpv", "1"), **dict.fromkeys("cgjkqsxz", "2"),
                  **dict.fromkeys("dt", "3"), "l": "4", **dict.fromkeys("mn", "5"), "r": "6"}


_FOLD = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "æ": "ae", "ø": "o", "œ": "oe", "ł": "l"})


def _match_key(word: str) -> str:
    """Comparison key: lowercase letters and digits with accents folded away, so
    "Müller", "Muller" and "Mueller" are near each other and German entries can match."""
    folded = unicodedata.normalize("NFKD", word.lower().translate(_FOLD))
    return "".join(char for char in folded if char.isalnum() and not unicodedata.combining(char))


def _is_fuzzy_key(key: str) -> bool:
    return bool(key) and key.isascii() and key.isalnum()


def _soundex(word: str) -> str:
    """American Soundex: first letter plus three digits; h/w do not separate equal codes."""
    word = word.lower()
    code = word[0].upper()
    previous = _SOUNDEX_CODES.get(word[0], "")
    for character in word[1:]:
        digit = _SOUNDEX_CODES.get(character, "")
        if digit and digit != previous:
            code += digit
        if character not in "hw":
            previous = digit
    return (code + "000")[:4]


def _levenshtein(left: str, right: str) -> int:
    previous = list(range(len(right) + 1))
    for row, left_char in enumerate(left, 1):
        current = [row]
        for column, right_char in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[column] + 1,
                               previous[column - 1] + (left_char != right_char)))
        previous = current
    return previous[-1]


@dataclass(frozen=True)
class _Key:
    index: int
    key: str


def _vocabulary_keys(words: list[str]) -> list[_Key]:
    keys = []
    for index, word in enumerate(words):
        primary = _match_key(word)
        if _is_fuzzy_key(primary):
            keys.append(_Key(index, primary))
        if "&" in word:
            expanded = _match_key(word.replace("&", " and "))
            if _is_fuzzy_key(expanded) and expanded != primary:
                keys.append(_Key(index, expanded))
    return keys


def _best_match(candidate: str, words: list[str], keys: list[_Key],
                threshold: float) -> tuple[str, float] | None:
    if not _is_fuzzy_key(candidate) or len(candidate) > MAX_CANDIDATE_LENGTH:
        return None
    best: tuple[str, float] | None = None
    for entry in keys:
        longest = max(len(candidate), len(entry.key))
        if abs(len(candidate) - len(entry.key)) > max(longest * 0.25, 2.0):
            continue
        score = _levenshtein(candidate, entry.key) / longest
        if (candidate.isalpha() and entry.key.isalpha()
                and _soundex(candidate) == _soundex(entry.key)):
            score *= 0.3
        if score < threshold and (best is None or score < best[1]):
            best = (words[entry.index], score)
    return best


def _split_punctuation(word: str) -> tuple[str, str]:
    start = next((index for index, character in enumerate(word) if character.isalnum()), len(word))
    end = next((index + 1 for index in range(len(word) - 1, -1, -1) if word[index].isalnum()), 0)
    return word[:start], word[end:] if end < len(word) else ""


def _preserve_case(original: str, replacement: str) -> str:
    letters = [character for character in original if character.isalpha()]
    if letters and all(character.isupper() for character in letters) and len(letters) > 1:
        return replacement.upper()
    if original[:1].isupper() and replacement:
        return replacement[0].upper() + replacement[1:]
    return replacement


def _best_span(words: list[str], index: int, vocabulary: list[str], keys: list[_Key],
               threshold: float) -> tuple[int, str, float] | None:
    best: tuple[int, str, float] | None = None
    for size in range(MAX_NGRAM, 0, -1):
        if index + size > len(words):
            continue
        span = words[index:index + size]
        # Never join across punctuation inside the span ("end. Next" is two phrases).
        if any(_split_punctuation(word)[1] for word in span[:-1]):
            continue
        match = _best_match("".join(_match_key(word) for word in span), vocabulary, keys, threshold)
        if match and (best is None or match[1] < best[2]):
            best = (size, match[0], match[1])
    return best


def apply_vocabulary(text: str, vocabulary: list[str], threshold: float = DEFAULT_THRESHOLD) -> str:
    """Replace 1–3 word spans that are near-misses of a dictionary entry.

    "Charge B" can become "ChargeBee"; matching ignores case and punctuation and the
    surrounding punctuation of the span is kept. Unlike Handy, a multi-word span is
    not taken when the span starting at its next word matches the same entry better,
    so a long entry cannot swallow the word before it ("to kubernetes").
    """
    if not vocabulary:
        return text
    keys = _vocabulary_keys(vocabulary)
    if not keys:
        return text
    words = text.split()
    result: list[str] = []
    index = 0
    while index < len(words):
        best = _best_span(words, index, vocabulary, keys, threshold)
        if best and best[0] > 1:
            following = _best_span(words, index + 1, vocabulary, keys, threshold)
            if following and following[1] == best[1] and following[2] < best[2]:
                best = None
        if best is None:
            result.append(words[index])
            index += 1
            continue
        size, replacement, _ = best
        prefix = _split_punctuation(words[index])[0]
        suffix = _split_punctuation(words[index + size - 1])[1]
        result.append(prefix + _preserve_case(words[index], replacement) + suffix)
        index += size
    return " ".join(result)


def _opens_sentence(kept: str) -> bool:
    stripped = kept.rstrip()
    return not stripped or stripped[-1] in ".!?…"


def _remove_matches(text: str, pattern: re.Pattern[str]) -> str:
    """Delete fillers; a capitalized sentence-opening filler hands its capital onward."""
    kept = ""
    resume = 0
    capital_owed = False

    def push(segment: str) -> None:
        nonlocal kept, capital_owed
        if capital_owed:
            for position, character in enumerate(segment):
                if character.isalnum():
                    segment = segment[:position] + character.upper() + segment[position + 1:]
                    capital_owed = False
                    break
        kept += segment

    for match in pattern.finditer(text):
        push(text[resume:match.start()])
        capital_owed |= match.group()[:1].isupper() and _opens_sentence(kept)
        resume = match.end()
    push(text[resume:])
    return kept


def _collapse_stutters(text: str) -> str:
    """Collapse a word said three or more times in a row ("I I I think") to one."""
    words = text.split()
    result: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        count = 1
        if word.isalpha():
            while index + count < len(words) and words[index + count].lower() == word.lower():
                count += 1
        result.append(word)
        index += count if count >= 3 else 1
    return " ".join(result)


def remove_fillers(text: str, language: str | None, extra: tuple[str, ...] | list[str] = ()) -> str:
    """Drop hesitation sounds and stutters. Language-ambiguous fillers need a known language.

    ``extra`` adds the user's own filler words or phrases to the built-in lists
    (Handy's custom list replaces them instead).
    """
    base = (language or "").split("-")[0].split("_")[0].lower()
    fillers = (*UNIVERSAL_FILLER_WORDS, *LANGUAGE_FILLER_WORDS.get(base, ()),
               *(word.strip() for word in extra if word.strip()))
    for filler in fillers:
        pattern = re.compile(rf"(?i)\b{re.escape(filler)}\b[,.]?")
        text = _remove_matches(text, pattern)
    return _collapse_stutters(re.sub(r"\s{2,}", " ", text).strip())
