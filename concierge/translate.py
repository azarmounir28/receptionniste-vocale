"""Translation between French and Darija / Tachelhit.

Why: the business documents are written in French, and the code guardrails read French best.
Translating the message first makes retrieval and guardrails work for Darija and Tachelhit too.
The agent then thinks and answers in French, and only the final sentence is translated back:
asked to do everything at once, the model mixed French, Latin letters and Arabic letters.
"""
import re
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import config, gemini, languages, web

PATIENCE = 3.0        # seconds given to Gemini alone; after that Groq translates too and the first answer is used
_pool = ThreadPoolExecutor(max_workers=6)

PROMPT = ("Translate this {lang} message from a customer of a business into French. "
          "Keep names, numbers and dates exactly. Answer with the French translation only.\n\nMessage: {text}")
BACK = ("Translate this reply from a receptionist into {lang}, the way people really talk on the phone in Morocco. "
        "Write only in {script}, also for names and French words commonly used in Morocco. Keep every number, "
        "price, date and time, written with digits. Translate the names of documents too (\"notre grille de tarifs\" becomes \"لائحة الأثمنة ديالنا\"). Same meaning, nothing added. Answer with the translation only."
        "\n\nReply: {text}")
SCRIPTS = {"ary": "Arabic script", "shi": "Latin letters (standard Amazigh Latin alphabet)"}
NAMES = {"ary": "Moroccan Darija", "shi": "Tachelhit (Amazigh language of the Souss)"}


class TranslationError(RuntimeError):
    pass


def needs_gloss(lang_code):
    return config.GLOSS_ENABLED and lang_code in languages.GLOSS_LANGUAGES


def _gemini(prompt):
    content, _model = gemini.generate([{"role": "user", "parts": [{"text": prompt}]}], thinking="minimal", timeout=8)
    return gemini.text_of(content)


def _groq(prompt):
    r = web.post(f"{config.GROQ_BASE}/chat/completions", timeout=(4, 8), headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                 json={"model": config.GROQ_CHAT_MODEL, "messages": [{"role": "user", "content": prompt}],
                       "reasoning_effort": "low", "max_completion_tokens": 900})
    r.raise_for_status()
    return (r.json()["choices"][0]["message"].get("content") or "").strip()


def _ask(prompt):
    """Gemini first. If it is late or fails, Groq translates as well: a Moroccan customer must not be answered in French."""
    running, notes = {_pool.submit(_gemini, prompt)}, []
    spare = bool(config.GROQ_API_KEY)
    while running:
        done, running = wait(running, timeout=PATIENCE if spare else 12, return_when=FIRST_COMPLETED)
        for job in done:
            try:
                if job.result():
                    return job.result()
                notes.append("réponse vide")
            except Exception as exc:
                notes.append(str(exc)[:160])
        if spare:
            spare = False
            running.add(_pool.submit(_groq, prompt))
        elif not done:
            notes.append("trop lent")
            break
    raise TranslationError(" ; ".join(notes))


def to_french(text, lang_code):
    return _ask(PROMPT.format(lang=NAMES.get(lang_code, lang_code), text=text))


def from_french(text, lang_code):
    prompt = BACK.format(lang=NAMES[lang_code], script=SCRIPTS[lang_code], text=text)
    for _ in range(2):                                 # one more try if French words were left in Latin letters
        reply = _ask(prompt)
        if lang_code != "ary" or not re.search(r"[A-Za-zÀ-ÿ]{4,}", reply):
            break
        prompt += f"\n\nYour first try mixed two alphabets: {reply}\nWrite it again with Arabic letters only."
    return reply
