"""One place for every Gemini call (agent, translation, audio, photo).

A demo must not stop because one model is busy: if a model answers 404, 429 or 5xx, the next
one in the list is tried. Thinking is kept short because a voice conversation cannot wait.
"""
import requests

from . import config, web


class GeminiError(RuntimeError):
    pass


def models(first=None):
    return list(dict.fromkeys([first or config.FAST_MODEL, config.GEMINI_MODEL, config.FAST_MODEL]))


def generate(contents, system=None, tools=None, thinking="low", max_tokens=1500, as_json=False, timeout=15, model=None):
    """Return (content, model): content = {"role": "model", "parts": [...]} exactly as received.
    It must be sent back unchanged in a tool loop, because it carries the thought signatures."""
    if not config.GEMINI_API_KEY:
        raise GeminiError("La clé GEMINI_API_KEY est vide dans le fichier .env")
    last = "no model"
    for model in models(model):
        generation = {"maxOutputTokens": max_tokens, "thinkingConfig": {"thinkingLevel": thinking}}
        if as_json:
            generation["responseMimeType"] = "application/json"
        body = {"contents": contents, "generationConfig": generation}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            body["tools"] = [{"functionDeclarations": tools}]
        for attempt in range(2):
            try:
                r = web.post(f"{config.GEMINI_BASE}/models/{model}:generateContent",
                                  headers={"x-goog-api-key": config.GEMINI_API_KEY}, json=body, timeout=(4, timeout))
            except requests.RequestException as exc:
                raise GeminiError(f"Gemini est injoignable ({type(exc).__name__})") from exc
            if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in generation:
                generation.pop("thinkingConfig")            # a model without thinking levels
                continue
            break
        if r.status_code == 200:
            candidates = r.json().get("candidates") or [{}]
            content = candidates[0].get("content") or {}
            if content.get("parts"):
                return content, model
            last = f"{model}: empty answer ({candidates[0].get('finishReason', 'unknown')})"
            continue
        last = f"{model}: error {r.status_code}: {r.text[:180]}"
        if r.status_code not in (404, 429, 500, 502, 503, 504):
            break
    raise GeminiError(last)


def text_of(content):
    return "".join(p.get("text", "") for p in content.get("parts", []) if not p.get("thought")).strip()
