"""Ears: speech-to-text, with a language router.

Which engine hears which language (see languages.py):
- French, English, Spanish, German, Italian, Standard Arabic: Whisper large-v3-turbo on Groq
  (free tier, no GPU needed), or local faster-whisper with STT_BACKEND=local.
- Darija, Tachelhit: Whisper does not know them. It writes Darija as French or English words that mean
  nothing. So in automatic mode, when Whisper hesitates, Gemini listens to the sound too: it says which language
  it is, writes it and translates it into French. If it is late or out of quota, Whisper's answer is used.
- DARIJA_STT and TACHELHIT_STT can be set to "local" (Hugging Face models on this computer).
"""
import base64
import io
import re
from concurrent.futures import ThreadPoolExecutor

import requests

from . import audio, config, gemini, languages, web

GROQ_URL = f"{config.GROQ_BASE}/audio/transcriptions"

MIME = {"webm": "audio/webm", "wav": "audio/wav", "mp3": "audio/mpeg", "m4a": "audio/mp4", "mp4": "audio/mp4",
        "ogg": "audio/ogg", "opus": "audio/ogg", "flac": "audio/flac", "aac": "audio/aac"}


def _mime(filename):
    return MIME.get(filename.rsplit(".", 1)[-1].lower(), "audio/wav")


WHISPER_NAMES = {"french": "fr", "english": "en", "spanish": "es", "arabic": "ar", "german": "de",
                 "italian": "it", "portuguese": "pt", "dutch": "nl"}

EARS = """You are the ears of a telephone receptionist. Listen to this recording and answer with these four lines, nothing else:
LANGUAGE: ...
TEXT: ...
FRENCH: ...
REPLY_IN: ...

LANGUAGE: the language the person SPEAKS, one of: fr, en, es, de, it, ar, ary, shi.
{language_rule}
TEXT: exactly what is said, word for word. Darija and Arabic in Arabic script (French words inside Darija may stay in Latin letters), Tachelhit in Latin letters. Never invent, never translate it: if nobody speaks, write -.
FRENCH: a faithful French translation when the language is ar, ary or shi. Otherwise -.
REPLY_IN: only if the person explicitly asks to be answered in a language ("parle-moi en darija", "hder m3aya b darija", "in English please"), the code of that language. Otherwise -.
Names and words that may be said: {vocabulary}"""
CHOOSE = """- ary = Moroccan Darija. It is often full of French words ("bghit ndir une réservation l simana jaya inchallah"): if the small words and the verbs are Darija, it is ary. A greeting alone (salam alaykoum, sbah lkhir) is ary too.
- ar = Modern Standard Arabic, only when whole sentences are formal Arabic.
- shi = Tachelhit, the Amazigh language of the Souss, only when you clearly hear it (azul, righ, manik, mnck).
- fr = the sentence is built in French, whatever the accent, even with "salam" or "inchallah" in it.
- One or two words that exist in several languages (ok, oui, merci, a name, a number): use the language spoken just before, which was {previous}."""


class STTError(RuntimeError):
    pass


HINT = """- Another engine, which does not know Darija or Tachelhit, wrote: "{text}" ({language}). If it is a normal sentence and it matches the sound, that is the language: copy it, do not translate it. If its words mean nothing together, the person most likely speaks Darija: write what you really hear."""

_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ears")


def transcribe(audio_bytes, choice="auto", filename="question.wav", vocabulary="", previous=None):
    """Return {"text", "language", "engine", "notes"}, and when Gemini listened: "french", the translation, and
    "asked", the language the person asks to be answered in. choice = "auto" or a language code."""
    if not audio_bytes:
        raise STTError("Empty audio")
    if choice == "auto" and config.DARIJA_STT == "gemini" and config.GEMINI_API_KEY:
        return _two_ears(audio_bytes, filename, vocabulary, previous)
    if choice == "ary":
        return _darija(audio_bytes, filename)
    if choice == "shi":
        return _tachelhit(audio_bytes, filename)

    lang = languages.LANGUAGES.get(choice)
    hint = lang.whisper if lang else None
    heard = _whisper(audio_bytes, filename, hint, vocabulary)
    heard["language"] = languages.refine_arabic(heard["text"], heard["language"])

    # Darija recognised in automatic mode: re-hear it with the dedicated Darija engine
    if choice == "auto" and heard["language"] == "ary" and config.DARIJA_STT != "whisper":
        try:
            better = _darija(audio_bytes, filename)
            better["notes"].insert(0, f"Darija détectée dans la transcription Whisper : « {heard['text']} »")
            return better
        except STTError as exc:
            heard["notes"].append(f"Moteur darija indisponible ({exc}) : transcription Whisper conservée")
    return heard


MOROCCAN = re.compile(r"salam|inch.?a?llah|hamdou?llah|choukran|chokran|bsla?ma|wakha|darija|maroc", re.IGNORECASE)


def _two_ears(audio_bytes, filename, vocabulary, previous):
    """Whisper listens first: quick, and it spells French well. When it is sure, nothing else is needed.
    When it hesitates, or when the talk is Moroccan, Gemini listens to the sound and decides the language."""
    try:
        quick = _whisper(audio_bytes, filename, None, vocabulary)
    except STTError as exc:
        quick = {"text": "", "language": None, "sure": None, "notes": [f"Whisper : {exc}"]}
    first = {"language": quick["language"], "text": quick["text"], "sure": quick["sure"]}
    moroccan = previous in ("ary", "shi") or quick["language"] in ("ar", None) or MOROCCAN.search(quick["text"])
    if quick["text"] and not moroccan and (quick["sure"] or -9) > config.WHISPER_SURE:
        return {**quick, "first": first}
    try:
        heard = _pool.submit(_gemini_audio, audio_bytes, None, filename, vocabulary, previous, quick).result(timeout=config.LANGUAGE_WAIT)
    except Exception as exc:                                    # late, no quota, cut: Whisper answers alone
        if not quick["text"]:
            raise STTError(f"no engine could listen ({exc})") from exc
        if quick["language"] == "ar" or previous in ("ary", "shi"):
            quick["language"] = "ary"                           # spoken here, Arabic is Darija
        quick["notes"].append(f"Langue décidée par Whisper seul ({type(exc).__name__} {str(exc)[:120]})")
        return {**quick, "first": first}
    if heard["language"] == quick["language"] and quick["text"] and heard["language"] != "ar":
        heard["text"] = quick["text"]                           # same language: Whisper's spelling is better
    heard["notes"] += quick["notes"]
    return {**heard, "first": first}


# ------------------------------------------------------------------ Whisper
def _whisper(audio_bytes, filename, language=None, vocabulary=""):
    if config.STT_BACKEND == "local":
        return _whisper_local(audio_bytes, language, vocabulary)
    if not config.GROQ_API_KEY:
        raise STTError("GROQ_API_KEY is missing in .env")
    files = {"file": (filename, audio_bytes, _mime(filename))}
    data = {"model": config.STT_MODEL, "response_format": "verbose_json", "temperature": "0"}
    if vocabulary:
        data["prompt"] = vocabulary          # names and jargon of the business: better spelling
    if language:
        data["language"] = language
    try:
        r = web.post(GROQ_URL, headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                          files=files, data=data, timeout=(4, 20))
    except requests.RequestException as exc:
        raise STTError(f"Groq unreachable: {exc}") from exc
    if r.status_code == 429:
        raise STTError("Groq rate limit reached (429): wait a few seconds and retry")
    if r.status_code != 200:
        raise STTError(f"Groq error {r.status_code}: {r.text[:200]}")
    body = r.json()
    raw = str(body.get("language") or language or "fr").lower()
    code = WHISPER_NAMES.get(raw, raw[:2] or "fr")
    parts = body.get("segments") or []                           # how sure Whisper is of each part: 0 is perfect
    sure = min((p.get("avg_logprob", -9) for p in parts if p.get("text", "").strip()), default=None)
    return {"text": body.get("text", "").strip(), "language": code, "sure": sure and round(sure, 2),
            "engine": f"Whisper {config.STT_MODEL} (Groq)", "notes": []}


_local_whisper = None


def _whisper_local(audio_bytes, language=None, vocabulary=""):
    global _local_whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise STTError("Local Whisper needs: pip install faster-whisper") from exc
    if _local_whisper is None:
        _local_whisper = WhisperModel(config.LOCAL_WHISPER_SIZE, device="auto", compute_type="int8")
    segments, info = _local_whisper.transcribe(io.BytesIO(audio_bytes), initial_prompt=vocabulary or None,
                                               vad_filter=True, language=language)
    text = " ".join(s.text for s in segments).strip()
    return {"text": text, "language": info.language or language or "fr",
            "engine": f"faster-whisper {config.LOCAL_WHISPER_SIZE} (local)", "notes": [], "sure": None}


# ------------------------------------------------------------------ Darija
def _darija(audio_bytes, filename):
    if config.DARIJA_STT == "local":
        try:
            text = _hf_ctc(config.DARIJA_LOCAL_MODEL, audio_bytes)
            return {"text": text, "language": "ary", "engine": f"{config.DARIJA_LOCAL_MODEL} (local)", "notes": []}
        except STTError as exc:
            note = f"Modèle darija local indisponible ({exc}) : Gemini prend le relais"
            out = _gemini_audio(audio_bytes, "ary", filename)
            out["notes"].append(note)
            return out
    if config.DARIJA_STT == "whisper":
        out = _whisper(audio_bytes, filename, "ar")
        out["language"] = "ary"
        return out
    return _gemini_audio(audio_bytes, "ary", filename)


# ------------------------------------------------------------------ Tachelhit
def _tachelhit(audio_bytes, filename="question.wav"):
    if config.TACHELHIT_STT == "local":
        try:
            text = _mms(audio_bytes, "shi")
            return {"text": text, "language": "shi", "engine": f"Meta MMS {config.MMS_ASR_MODEL} (local)",
                    "notes": []}
        except STTError as exc:
            out = _gemini_audio(audio_bytes, "shi", filename)
            out["notes"].append(f"MMS local indisponible ({exc}) : Gemini prend le relais")
            return out
    return _gemini_audio(audio_bytes, "shi", filename)


# ------------------------------------------------------------------ engines
def _gemini_audio(audio_bytes, lang_code=None, filename="question.wav", vocabulary="", previous=None, quick=None):
    """Gemini listens to the sound itself (cloud, nothing to install). lang_code = None: it finds the language."""
    names = {"ary": "Moroccan Darija (ary)", "shi": "Tachelhit (shi)", None: "unknown"}
    rule = (f"Here it is {names.get(lang_code, lang_code)}, the customer said so." if lang_code
            else CHOOSE.format(previous=names.get(previous, previous)))
    if quick and quick["text"] and not lang_code:
        rule += "\n" + HINT.format(language=quick["language"], text=quick["text"])
    ask = EARS.format(language_rule=rule, vocabulary=vocabulary or "none")
    try:
        content, model = gemini.generate([{"role": "user", "parts": [
            {"inline_data": {"mime_type": _mime(filename), "data": base64.b64encode(audio_bytes).decode()}},
            {"text": ask}]}], thinking="minimal", model=config.EARS_MODEL)
    except gemini.GeminiError as exc:
        raise STTError(str(exc)) from exc
    said = {name: value.strip(" -\"") for name, value in
            re.findall(r"^\W*(LANGUAGE|TEXT|FRENCH|REPLY_IN)\W*:[ \t]*(.*)$", gemini.text_of(content), re.MULTILINE)}
    language = lang_code or said.get("LANGUAGE", "").lower()
    if language not in languages.LANGUAGES:
        raise STTError(f"unknown language: {language!r}")
    asked = said.get("REPLY_IN", "").lower()
    return {"text": said.get("TEXT", ""), "language": language, "engine": f"{model} (audio)", "notes": [],
            "french": said.get("FRENCH") or None, "asked": asked if asked in languages.LANGUAGES else None}


_hf_models = {}


def _hf_ctc(model_id, audio_bytes):
    """Any wav2vec2-style CTC model from Hugging Face, run on the CPU."""
    try:
        import torch
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
    except ImportError as exc:
        raise STTError("install requirements-local.txt (torch, transformers)") from exc
    samples = _samples(audio_bytes)
    if model_id not in _hf_models:
        try:
            processor = Wav2Vec2Processor.from_pretrained(model_id)
        except Exception:
            # some community models ship vocab.json without a saved processor
            from huggingface_hub import hf_hub_download
            from transformers import Wav2Vec2CTCTokenizer, Wav2Vec2FeatureExtractor
            vocab = hf_hub_download(model_id, "vocab.json")
            tokenizer = Wav2Vec2CTCTokenizer(vocab, unk_token="[UNK]", pad_token="[PAD]", word_delimiter_token="|")
            extractor = Wav2Vec2FeatureExtractor(feature_size=1, sampling_rate=16000, padding_value=0.0,
                                                 do_normalize=True, return_attention_mask=True)
            processor = Wav2Vec2Processor(feature_extractor=extractor, tokenizer=tokenizer)
        try:
            model = Wav2Vec2ForCTC.from_pretrained(model_id).eval()
        except Exception as exc:
            raise STTError(f"cannot load {model_id}: {exc}") from exc
        _hf_models[model_id] = (processor, model)
    processor, model = _hf_models[model_id]
    inputs = processor(samples, sampling_rate=audio.TARGET_RATE, return_tensors="pt", padding=True)
    with torch.no_grad():
        logits = model(inputs.input_values).logits
    return processor.batch_decode(torch.argmax(logits, dim=-1))[0].strip()


def _mms(audio_bytes, lang_code):
    """Meta MMS (1,000+ languages): one shared model plus a small adapter per language."""
    try:
        import torch
        from transformers import AutoProcessor, Wav2Vec2ForCTC
    except ImportError as exc:
        raise STTError("install requirements-local.txt (torch, transformers)") from exc
    samples = _samples(audio_bytes)
    key = ("mms", lang_code)
    if key not in _hf_models:
        try:
            processor = AutoProcessor.from_pretrained(config.MMS_ASR_MODEL, target_lang=lang_code)
            model = Wav2Vec2ForCTC.from_pretrained(config.MMS_ASR_MODEL, target_lang=lang_code,
                                                   ignore_mismatched_sizes=True).eval()
        except Exception as exc:
            raise STTError(f"MMS cannot load the '{lang_code}' adapter: {exc}") from exc
        _hf_models[key] = (processor, model)
    processor, model = _hf_models[key]
    inputs = processor(samples, sampling_rate=audio.TARGET_RATE, return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits
    return processor.decode(torch.argmax(logits, dim=-1)[0]).strip()


def _samples(audio_bytes):
    try:
        return audio.wav_to_mono16k(audio_bytes)
    except audio.AudioError as exc:
        raise STTError(str(exc)) from exc
