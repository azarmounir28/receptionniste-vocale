"""Central configuration, read once from environment variables (.env file).

Every secret comes from the environment: nothing is hard-coded in the code
or in the n8n export.
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv is optional: plain environment variables also work
    load_dotenv = None

ROOT = Path(__file__).resolve().parent.parent
if load_dotenv:
    load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "businesses" / "conciergerie" / "docs"   # default knowledge base (tests, calibration)
CACHE_DIR = ROOT / ".cache"
RUNTIME_DIR = ROOT / "runtime"
CACHE_DIR.mkdir(exist_ok=True)
RUNTIME_DIR.mkdir(exist_ok=True)


def _get(name, default=""):
    value = os.getenv(name, default)
    return value.strip() if isinstance(value, str) else value


# --- Keys and endpoints -------------------------------------------------------
GEMINI_API_KEY = _get("GEMINI_API_KEY")
GROQ_API_KEY = _get("GROQ_API_KEY")
N8N_WEBHOOK_URL = _get("N8N_WEBHOOK_URL", "http://127.0.0.1:5678/webhook/awal")

GEMINI_BASE = _get("GEMINI_BASE", "https://generativelanguage.googleapis.com/v1beta")
GROQ_BASE = _get("GROQ_BASE", "https://api.groq.com/openai/v1")
SERVER_PORT = int(_get("PORT") or _get("SERVER_PORT", "8600"))        # PORT is given by the hosting service
# --- Use from outside this computer (see access.py) ------------------------------
PUBLIC_DEMO = _get("PUBLIC_DEMO", "false").lower() == "true"          # true only on the hosted demo
ACCESS_CODE = _get("ACCESS_CODE")                                     # empty: a code is made on this computer

# --- Models -------------------------------------------------------------------
GEMINI_MODEL = _get("GEMINI_MODEL", "gemini-3.5-flash")              # vision, audio, translation
# Brain used by the app itself when n8n is not running: a fast model, then Groq as a spare
FAST_MODEL = _get("FAST_MODEL", "gemini-3.5-flash-lite")
GROQ_CHAT_MODEL = _get("GROQ_CHAT_MODEL", "openai/gpt-oss-120b")
BRAIN = _get("BRAIN", "auto")                                         # "auto", "n8n" or "python"
GEMINI_EMBEDDING_MODEL = _get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
STT_BACKEND = _get("STT_BACKEND", "groq")                             # "groq" (cloud) or "local"
STT_MODEL = _get("STT_MODEL", "whisper-large-v3-turbo")
LOCAL_WHISPER_SIZE = _get("LOCAL_WHISPER_SIZE", "base")

# --- Darija and Tachelhit (see concierge/languages.py) --------------------------
# Darija: "gemini" (cloud, nothing to install), "local" (Hugging Face model on the CPU) or "whisper"
DARIJA_STT = _get("DARIJA_STT", "gemini")
EARS_MODEL = _get("EARS_MODEL", "gemini-3.5-flash-lite")              # listens when Whisper hesitates: 2 to 3 s
WHISPER_SURE = float(_get("WHISPER_SURE", "-0.3"))                  # above it, Whisper is trusted alone (0 is perfect)
LANGUAGE_WAIT = float(_get("LANGUAGE_WAIT", "6"))                    # seconds given to Gemini to name the language
DARIJA_LOCAL_MODEL = _get("DARIJA_LOCAL_MODEL", "boumehdi/wav2vec2-large-xlsr-moroccan-darija")
# Tachelhit: "local" (Meta MMS, needs requirements-local.txt) or "gemini"
TACHELHIT_STT = _get("TACHELHIT_STT", "gemini")
MMS_ASR_MODEL = _get("MMS_ASR_MODEL", "facebook/mms-1b-all")
MMS_TTS_SHI = _get("MMS_TTS_SHI", "facebook/mms-tts-shi")
# French translation of Darija / Tachelhit messages, used for retrieval and the code guardrails
GLOSS_ENABLED = _get("GLOSS_ENABLED", "true").lower() == "true"

# --- RAG ----------------------------------------------------------------------
EMBEDDING_BACKEND = _get("EMBEDDING_BACKEND", "gemini")             # "gemini" or "tfidf" (offline)
EMBEDDING_DIM = int(_get("EMBEDDING_DIM", "768"))
CHUNK_SIZE = int(_get("CHUNK_SIZE", "700"))                          # characters
CHUNK_OVERLAP = int(_get("CHUNK_OVERLAP", "120"))                    # characters
TOP_K = int(_get("RAG_TOP_K", "4"))
# Below this cosine similarity, a chunk is not considered relevant
MIN_SCORE = float(_get("RAG_MIN_SCORE", "0.58" if EMBEDDING_BACKEND == "gemini" else "0.15"))

# --- Voice --------------------------------------------------------------------
TTS_ENABLED = _get("TTS_ENABLED", "true").lower() == "true"
VOICES = {
    "fr": "fr-FR-DeniseNeural",
    "en": "en-GB-SoniaNeural",
    "es": "es-ES-ElviraNeural",
    "ar": "ar-MA-MounaNeural",   # Moroccan Arabic voice
    "de": "de-DE-KatjaNeural",
    "it": "it-IT-ElsaNeural",
    "pt": "pt-PT-RaquelNeural",
    "nl": "nl-NL-ColetteNeural",
}

# --- Memory -------------------------------------------------------------------
MEMORY_WINDOW = int(_get("MEMORY_WINDOW", "10"))   # must match the n8n Window Buffer Memory setting
