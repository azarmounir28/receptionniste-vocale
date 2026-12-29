"""Mouth: clean the reply for the ear, then synthesise it.

"Writing for the ear": a TTS engine reads every character. Markdown symbols, URLs,
file names and table pipes sound absurd when spoken, so they are removed, and units
are spelled out the way a person would say them.
"""
import asyncio
import io
import re
import tempfile
from pathlib import Path

from . import audio, config, languages

UNITS = {
    "fr": [(r"(\d)\s?MAD\b", r"\1 dirhams"), (r"\bMAD\b", "dirhams"), (r"(\d)\s?€", r"\1 euros"),
           (r"\b(\d{1,2})h(\d{2})\b", r"\1 heures \2"), (r"\b(\d{1,2})h\b", r"\1 heures"),
           (r"\b24h/24\b", "24 heures sur 24"), (r"\bn°\s?", "numéro "), (r"(\d)\s?%", r"\1 pour cent"),
           (r"\bmin\b", "minutes"), (r"\bMb/s\b", "mégabits par seconde"), (r"&", " et "),
           (r"\b(\d) 00 h\b", r"\1 heures"), (r" heures 00\b", " heures")],
    "en": [(r"(\d)\s?MAD\b", r"\1 dirhams"), (r"\bMAD\b", "dirhams"), (r"(\d)\s?€", r"\1 euros"),
           (r"(\d)\s?%", r"\1 percent"), (r"&", " and "), (r"\bn°\s?", "number ")],
    "es": [(r"(\d)\s?MAD\b", r"\1 dírhams"), (r"\bMAD\b", "dírhams"), (r"(\d)\s?€", r"\1 euros"),
           (r"(\d)\s?%", r"\1 por ciento"), (r"&", " y ")],
    "de": [(r"(\d)\s?MAD\b", r"\1 Dirham"), (r"\bMAD\b", "Dirham"), (r"(\d)\s?€", r"\1 Euro"),
           (r"(\d)\s?%", r"\1 Prozent"), (r"&", " und "), (r"\b(\d{1,2})h(\d{2})\b", r"\1 Uhr \2"),
           (r"\b(\d{1,2})h\b", r"\1 Uhr"), (r" Uhr 00\b", " Uhr")],
    "it": [(r"(\d)\s?MAD\b", r"\1 dirham"), (r"\bMAD\b", "dirham"), (r"(\d)\s?€", r"\1 euro"),
           (r"(\d)\s?%", r"\1 per cento"), (r"&", " e "), (r"\b(\d{1,2})h(\d{2})\b", r"\1 e \2"),
           (r"\b(\d{1,2})h\b", r"\1"), (r" e 00\b", "")],
    # Arabic script: the Moroccan voices read digits correctly, only the symbols are spelled out
    "ar": [(r"(\d)\s?MAD\b", r"\1 درهم"), (r"\bMAD\b", "درهم"), (r"(\d)\s?€", r"\1 يورو"),
           (r"(\d)\s?%", r"\1 في المئة")],
    "ary": [(r"(\d)\s?MAD\b", r"\1 درهم"), (r"\bMAD\b", "درهم"), (r"(\d)\s?€", r"\1 أورو"),
            (r"(\d)\s?%", r"\1 فالمية")],
    "shi": [],
}

EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]+")


def clean_for_speech(text, lang="fr"):
    t = text
    t = re.sub(r"```.*?```", " ", t, flags=re.S)                       # code blocks
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)?[^)]+\)", r"\1", t)         # [label](url) -> label
    t = re.sub(r"https?://\S+|www\.\S+", "", t)                          # bare URLs
    t = re.sub(r"\[(?:Source|source)[^\]]*\]", "", t)                   # [Source 2 | ...] tags
    t = re.sub(r"\(?\b\d{2}_[a-z_]+\.md\b(?:,? ?(?:chunk|section) ?\d+)?\)?", "", t)  # file names
    t = re.sub(r"^\s*\|?\s*:?-{3,}.*$", "", t, flags=re.M)               # table separators
    t = re.sub(r"\s*\|\s*", ", ", t)                                      # table pipes -> pauses
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)                          # headings
    t = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", t, flags=re.M)            # bullets and numbering
    t = re.sub(r"(\*\*|__|\*|_|`|~~)", "", t)                             # emphasis marks
    t = EMOJI.sub("", t)
    for pattern, repl in UNITS.get(lang, UNITS["en"]):
        t = re.sub(pattern, repl, t)
    t = re.sub(r"\n{2,}", ". ", t)
    t = re.sub(r"\n", " ", t)
    t = re.sub(r"\s+([,.!?;:])", r"\1", t)
    t = re.sub(r"([,.])\s*([,.])+", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip(" ,")


def sentences(text, shortest=30):
    """The reply cut into sentences. On a phone each one is made and played in turn: the first sound comes sooner."""
    parts = []
    for part in re.split(r"(?<=[.!?؟…])\s+", text.strip()):
        if parts and len(parts[-1]) < shortest:                         # "Bonjour !" goes with what follows
            parts[-1] += " " + part
        elif part:
            parts.append(part)
    if len(parts) > 1 and len(parts[-1]) < 12:
        parts[-2] += " " + parts.pop()
    return parts


def voice_for(lang):
    """edge-tts voice for a language (the French voice when the language has none)."""
    spec = languages.LANGUAGES.get(lang)
    if spec and spec.tts == "edge":
        return spec.voice
    return config.VOICES.get(lang, languages.LANGUAGES["fr"].voice)


async def stream(text, lang="fr"):
    """The voice in small pieces, as soon as they are ready."""
    import edge_tts
    async for chunk in edge_tts.Communicate(text, voice_for(lang), rate="+4%").stream():
        if chunk["type"] == "audio":
            yield chunk["data"]


async def _edge_tts(text, lang):
    buf = io.BytesIO()
    async for data in stream(text, lang):
        buf.write(data)
    return buf.getvalue()


def synthesize(text, lang="fr"):
    """Return (audio_bytes, mime, engine).
    Tachelhit: local MMS-TTS. Other languages: edge-tts, with the offline Windows voice as fallback."""
    spec = languages.LANGUAGES.get(lang)
    if spec and spec.tts == "mms":
        try:
            return _mms_tts(text, spec.voice)
        except Exception as exc:                  # not installed: say it, then read it with a Latin voice
            mms_error = exc
        audio_bytes, mime, engine = synthesize(text, "fr")
        return audio_bytes, mime, f"{engine} · MMS-TTS indisponible ({mms_error})"
    try:
        data = asyncio.run(_edge_tts(text, lang))
        if data:
            return data, "audio/mpeg", f"edge-tts ({voice_for(lang)})"
    except Exception as exc:                      # no internet, service change, ...
        error = exc
    else:
        error = RuntimeError("edge-tts returned no audio")
    try:
        import pyttsx3                            # uses the voices installed in Windows (SAPI5)
        engine = pyttsx3.init()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reply.wav"
            engine.save_to_file(text, str(path))
            engine.runAndWait()
            return path.read_bytes(), "audio/wav", "pyttsx3 (offline)"
    except Exception:
        raise RuntimeError(f"No TTS engine available: {error}")


_mms_models = {}


def _mms_tts(text, model_id):
    """Meta MMS-TTS (VITS), small enough to run on a laptop CPU. Licence CC-BY-NC 4.0: non-commercial."""
    import torch
    from transformers import AutoTokenizer, VitsModel
    if model_id not in _mms_models:
        _mms_models[model_id] = (AutoTokenizer.from_pretrained(model_id), VitsModel.from_pretrained(model_id).eval())
    tokenizer, model = _mms_models[model_id]
    inputs = tokenizer(text.lower(), return_tensors="pt")
    with torch.no_grad():
        waveform = model(**inputs).waveform[0].numpy()
    return audio.float_to_wav(waveform, model.config.sampling_rate), "audio/wav", f"MMS-TTS ({model_id}, local)"
