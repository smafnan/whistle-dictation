"""Which of the user's languages a transcript is in, decided from the text itself.

Parakeet transcribes several languages without saying which one it heard, yet
filler removal, spoken commands and the overlay's language badge need to know.
With the candidates restricted to the languages the user actually speaks (often
just English and German) a function-word count is fast and reliable from about
three words up. Whisper models report their own detection, which is preferred
when present.
"""
from __future__ import annotations

import re

# Frequent function words per language; chosen to be distinctive against the others.
_WORDS = {
    "en": "the and is are was were not you he she we they it this that these those with for of to in on at from by as "
          "have has had do does did will would can could should my your our their his her its but or if so what when "
          "how why who which there here been be am i me yes no please thanks just about into over than then them",
    "de": "der die das und ist sind war waren nicht ich du er sie wir ihr es ein eine einen einem einer eines mit für "
          "von zu im am auf an aus bei nach über unter durch gegen ohne um bis als wie was wenn weil dass daß aber oder "
          "auch noch nur schon sehr mir mich dir dich uns euch ihm ihn ihnen mein dein sein kein keine haben hat hatte "
          "werden wird wurde kann können muss müssen soll will ja nein bitte danke heute morgen hier dort dann denn doch",
    "fr": "le la les un une des et est sont était pas je tu il elle nous vous ils elles ce cette ces avec pour de du "
          "dans sur à au aux par en que qui quoi où quand comment pourquoi mais ou donc si oui non merci mon ton son "
          "notre votre leur avoir être fait très plus bien aussi",
    "es": "el la los las un una unos unas y es son era no yo tú él ella nosotros ellos ellas este esta estos con para "
          "de del en por que qué quién cómo cuándo dónde pero o si sí gracias mi tu su nuestro tener ser estar hace "
          "muy más también porque como",
    "it": "il lo la i gli le un uno una e è sono era non io tu lui lei noi voi loro questo questa con per di del "
          "della in su da che chi come quando dove perché ma o se sì no grazie mio tuo suo nostro avere essere molto "
          "più anche",
    "nl": "de het een en is zijn was niet ik jij je hij zij wij jullie dit dat deze die met voor van naar in op aan uit "
          "bij over door maar of als ja nee alsjeblieft dank mijn jouw zijn haar ons hebben heeft wordt kan moet ook "
          "nog al wel geen",
    "pl": "i w z na do nie to jest są był się ja ty on ona my wy oni ten ta te że co jak kiedy gdzie dlaczego ale lub "
          "czy tak proszę dziękuję mój twój jego jej nasz mieć być bardzo też już jeszcze dla od po przez",
}
WORDS = {code: frozenset(words.split()) for code, words in _WORDS.items()}
# Letters that occur in one candidate and are strong evidence for it.
_LETTERS = {"de": "äöüß", "fr": "çœêèàùâîôû", "es": "ñ¿¡áíóú", "it": "ìòàèé", "pl": "ąćęłńśźżó", "nl": ""}
_TOKEN = re.compile(r"[^\W\d_]+")
LANGUAGE_NAMES = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian",
                  "nl": "Dutch", "pl": "Polish"}


def text_language(text: str, candidates: list[str] | tuple[str, ...]) -> str | None:
    """Best candidate language for the text, or None when the evidence is absent or tied."""
    candidates = [code for code in candidates if code in WORDS]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    words = _TOKEN.findall(text.lower())
    if not words:
        return None
    scores = {}
    for code in candidates:
        letters = _LETTERS.get(code, "")
        scores[code] = (sum(word in WORDS[code] for word in words)
                        + 2 * sum(any(char in letters for char in word) for word in words))
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if ranked[0][1] == 0 or ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


def choose_language(reported: str | None, text: str, spoken: list[str], hint: str | None) -> str | None:
    """The language to treat a transcript as: the fixed hint, else what the recognizer
    reported if it is one the user speaks, else a guess from the text, else the first."""
    if hint:
        return hint
    reported = (reported or "").split("-")[0].lower() or None
    if reported and (not spoken or reported in spoken):
        return reported
    guess = text_language(text, spoken) if spoken else None
    return guess or (spoken[0] if spoken else reported)


# A sentence of ordinary punctuated text per language. Given to Whisper as prior
# context it makes the output punctuated and capitalised instead of bare lowercase
# (measured on German audiobook clips: punctuated 3/15 without it, 15/15 with it).
_STYLE = {"en": "Hello, how are you?", "de": "Hallo, wie geht es Ihnen?", "fr": "Bonjour, comment allez-vous ?",
          "es": "Hola, ¿cómo estás?", "it": "Ciao, come stai?", "nl": "Hallo, hoe gaat het?",
          "pl": "Cześć, jak się masz?"}
PROMPT_LIMIT = 240  # characters; a long prompt displaces the audio context


def style_prompt(languages: list[str], keywords: list[str]) -> str:
    """Prior text for Whisper: punctuation style in the user's languages, then their words."""
    sentences = [_STYLE[code] for code in languages if code in _STYLE] or [_STYLE["en"]]
    prompt = " ".join(sentences)
    if keywords:
        prompt += " " + ", ".join(keywords) + "."
    return prompt[:PROMPT_LIMIT]
