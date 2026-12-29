"""The eight languages of the assistant, and how each one is heard, understood and spoken.

Three levels of support, stated honestly on screen:
- well covered: French, English, Spanish, German, Italian, Modern Standard Arabic
  (Whisper hears them well, edge-tts speaks them naturally);
- feasible: Moroccan Darija (dedicated models exist but still make mistakes);
- experimental: Tachelhit, the Amazigh language of the Souss (very few models exist).
"""
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str            # internal code (ISO 639-1, or ISO 639-3 when there is no 639-1 code)
    name: str            # name shown in the interface (French)
    whisper: str | None  # code Whisper uses for this language, None if Whisper does not support it
    script: str          # "latn" or "arab": the alphabet replies are written in
    tts: str             # "edge" (edge-tts voice) or "mms" (local Meta MMS-TTS model)
    voice: str           # edge-tts voice name, or Hugging Face model id for MMS-TTS
    level: str           # "bien couverte", "faisable" or "expérimentale"
    instruction: str     # told to the LLM: in which language and style to reply


LANGUAGES = {
    "fr": Language("fr", "Français", "fr", "latn", "edge", "fr-FR-DeniseNeural", "bien couverte",
                   "Reply in French, as in France (soixante-dix, quatre-vingt-dix)."),
    "en": Language("en", "English", "en", "latn", "edge", "en-GB-SoniaNeural", "bien couverte",
                   "Reply in English."),
    "es": Language("es", "Español", "es", "latn", "edge", "es-ES-ElviraNeural", "bien couverte",
                   "Reply in Spanish."),
    "de": Language("de", "Deutsch", "de", "latn", "edge", "de-DE-KatjaNeural", "bien couverte",
                   "Reply in German."),
    "it": Language("it", "Italiano", "it", "latn", "edge", "it-IT-ElsaNeural", "bien couverte",
                   "Reply in Italian."),
    "ar": Language("ar", "العربية (arabe standard)", "ar", "arab", "edge", "ar-MA-MounaNeural", "bien couverte",
                   "Reply in Modern Standard Arabic, written in Arabic script."),
    "ary": Language("ary", "Darija", "ar", "arab", "edge", "ar-MA-JamalNeural", "faisable",
                    "Reply in Moroccan Darija (not Modern Standard Arabic), written in Arabic script, with simple "
                    "everyday words. Keep the French words Moroccans commonly use (check-in, réservation, "
                    "transfert). Write numbers as digits."),
    "shi": Language("shi", "Tachelhit", None, "latn", "mms", "facebook/mms-tts-shi", "expérimentale",
                    "Reply in Tachelhit (Tashelhiyt, the Amazigh language of the Souss region of Morocco), "
                    "written in Latin letters, in very short and simple sentences."),
}

UI_ORDER = ["auto", "fr", "en", "es", "de", "it", "ar", "ary", "shi"]

# Languages whose transcript is translated into French before retrieval and guardrail checks:
# the business documents are in French, and Darija or Tachelhit text matches them poorly otherwise.
GLOSS_LANGUAGES = {"ary", "shi"}


def label(code):
    """Name shown in the interface, with the level of support."""
    if code == "auto":
        return "Détection automatique"
    lang = LANGUAGES.get(code)
    if not lang:
        return code
    return lang.name if lang.level == "bien couverte" else f"{lang.name} ({lang.level})"


def reply_language(heard, tachelhit_reply=False):
    """Language of the answer. Tachelhit replies are optional: by default a Tachelhit speaker is
    answered in Darija, which nearly every Tachelhit speaker understands and which our voices speak."""
    if heard == "shi" and not tachelhit_reply:
        return "ary"
    return heard if heard in LANGUAGES else "fr"


def instruction_for(reply_code):
    """Sentence put in the LLM prompt, so that it answers in the right language and alphabet."""
    lang = LANGUAGES.get(reply_code)
    return lang.instruction if lang else "Reply in the language of the guest's message."


# ------------------------------------------------------------------ Darija detection
# Words that exist in Darija but not in Modern Standard Arabic (Arabic script), and their usual
# spellings in Latin letters ("arabizi"). One of them is enough to tell Darija from MSA.
DARIJA_ARABIC = {
    "واش", "كاين", "كاينة", "كاينين", "بغيت", "بغينا", "بغيتي", "ديال", "ديالي", "ديالك", "ديالنا", "شنو",
    "اشنو", "شنا", "دابا", "بزاف", "مزيان", "مزيانة", "عافاك", "كيفاش", "علاش", "شحال", "غادي", "غادين",
    "واخا", "ماشي", "هادشي", "هاد", "هادي", "فاش", "نتا", "نتي", "ليا", "ليك", "دروك", "حنا", "نتوما",
    "كنبغي", "كيبغي", "مشا", "كتعرف", "خصني", "خاصني", "بلاصة", "لاباس", "بسلامة", "بزواف", "فالنهار", "صافي",
}
DARIJA_LATIN = {
    "wach", "wash", "kayn", "kayna", "kayen", "bghit", "bghina", "dyal", "dial", "dyali", "chno", "achno",
    "daba", "bzaf", "bezzaf", "mzyan", "mezyan", "3afak", "kifach", "kifash", "3lach", "ch7al", "chhal",
    "ghadi", "wakha", "machi", "hadchi", "smhli", "labas", "l9it", "7na", "khasni", "khassni", "blasa",
    "bghiti", "3ndkom", "3andkom", "kanbghi",
}
TACHELHIT_LATIN = {"azul", "tanmmirt", "manzakin", "mamnk", "riɣ", "righ"}

GERMAN = {"ich", "und", "nicht", "ist", "wir", "bitte", "danke", "wann", "wie", "haben", "eine", "für",
          "kann", "morgen", "zimmer", "können"}
ITALIAN = {"il", "che", "non", "sono", "una", "per", "grazie", "quando", "come", "vorrei", "domani",
           "camera", "posso", "dove", "quanto"}
FRENCH = {"le", "la", "les", "est", "je", "vous", "pour", "une", "des", "quelle", "comment", "pas",
          "est-ce", "merci", "quel", "nous"}
ENGLISH = {"the", "is", "are", "what", "how", "can", "you", "my", "for", "please", "thanks", "where",
           "when", "would", "tomorrow"}
SPANISH = {"el", "los", "las", "es", "que", "como", "para", "una", "por", "donde", "gracias", "puedo",
           "quiero", "mañana"}

ARABIC_CHARS = re.compile(r"[\u0600-\u06FF]")

# "Parle-moi en darija", "answer in English", "هضر معايا بالدارجة": the customer chooses the language of the answers
# but not "Vous parlez anglais ?", which is only a question
_ASK = r"(?:(?<!vous )(?<!tu )(?<!you )(?:parl\w*|speak)|répon\w*|repon\w*|answer|reply|talk|habla\w*|hd[ea]r\w*|jaw[ae]?b\w*|هضر\w*|جاوب\w*|تكلم\w*|معي|معايا)"
_NAMES = {"ary": r"darija|الدارجة|بالدارجة|بالدريجة|الدريجة|marocain", "shi": r"tachel?[h7]it|tacheli[h7]it|amazighe?|تشلحيت|الشلحة",
          "ar": r"arabe|arabic|العربية|بالعربية", "fr": r"français|francais|french|الفرنسية|بالفرنسية",
          "en": r"anglais|english|inglés|الإنجليزية", "es": r"espagnol|spanish|español", "de": r"allemand|german|deutsch",
          "it": r"italien|italian|italiano"}


def _arabic_tokens(text):
    tokens = re.findall(r"[\u0621-\u065F\u066E-\u06D3]+", text)      # letters only: "بزاف،" must give "بزاف"
    out = set()
    for t in tokens:
        out.add(t)
        if len(t) > 3 and t[0] in "وف":        # conjunction stuck to the word: "وبغيت" -> "بغيت"
            out.add(t[1:])
    return out


def _latin_tokens(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return set(re.findall(r"[a-z0-9ɣ'-]+", text))


def darija_score(text):
    """Number of Darija-only words in a text (Arabic script or Latin letters)."""
    return len(_arabic_tokens(text) & DARIJA_ARABIC) + len(_latin_tokens(text) & DARIJA_LATIN)


def looks_like_darija(text):
    return darija_score(text) >= 1


def refine_arabic(text, whisper_code):
    """Whisper reports both Standard Arabic and Darija as "ar": decide from the words."""
    if whisper_code == "ar" and looks_like_darija(text):
        return "ary"
    return whisper_code


def asked_language(text):
    """The language the customer asks to be answered in, or None."""
    for code, names in _NAMES.items():
        if re.search(rf"{_ASK}.{{0,25}}?(?:{names})", text or "", re.IGNORECASE):
            return code
    return None


# What the assistant says by itself during a phone call: while it thinks, when nobody speaks, before it hangs up
CALL_LINES = {
    "fr": ("Un instant, je regarde.", "Vous êtes toujours là ?", "Je vous laisse. À bientôt !"),
    "en": ("One moment, let me check.", "Are you still there?", "I'll let you go. Goodbye!"),
    "es": ("Un momento, lo miro.", "¿Sigue ahí?", "Le dejo. ¡Hasta pronto!"),
    "de": ("Einen Moment, ich sehe nach.", "Sind Sie noch da?", "Ich lege jetzt auf. Bis bald!"),
    "it": ("Un momento, controllo.", "È ancora in linea?", "La lascio. A presto!"),
    "ar": ("لحظة من فضلك.", "هل ما زلت معي؟", "سأنهي المكالمة. إلى اللقاء!"),
    "ary": ("بلاتي، غادي نشوف ليك.", "واش باقي معايا؟", "غادي نخليك. بسلامة!"),
}


def guess_language(text):
    """Language of a typed message (spoken messages get theirs from the speech recogniser)."""
    if not text:
        return "fr"
    if ARABIC_CHARS.search(text):
        return "ary" if looks_like_darija(text) else "ar"
    words = _latin_tokens(text)
    scores = {"fr": len(words & FRENCH), "en": len(words & ENGLISH), "es": len(words & SPANISH),
              "de": len(words & GERMAN), "it": len(words & ITALIAN)}
    best = max(scores, key=scores.get)
    # "azul" is also Spanish for blue: a Tachelhit or Darija marker wins only over weaker evidence
    shi, ary = len(words & TACHELHIT_LATIN), len(words & DARIJA_LATIN)
    if shi and shi >= scores[best]:
        return "shi"
    if ary and ary >= scores[best]:
        return "ary"
    return best if scores[best] > 0 else "fr"
