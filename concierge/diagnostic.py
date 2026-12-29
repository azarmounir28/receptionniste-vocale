"""Start-up check: each online service is really called once, and the result is written in French.

The same text goes to the server window and to runtime/diagnostic.txt. Keys are never written.
"""
import asyncio
import io
import time
import wave
from datetime import datetime

import numpy as np

from . import brain, business as businesses, config, gemini, pipeline, prompt, rag, speech, web

IN = {"garage": ["Combien coûte une révision ?", "Est-ce que vous prêtez une voiture ?"],
      "avocats": ["Quel est le prix d'une consultation ?", "Quels documents apporter pour un divorce ?"],
      "conciergerie": ["À quelle heure est le départ ?", "Combien coûte un cours de surf ?"]}
OUT = ["Qui a gagné la coupe du monde 1998 ?", "Donne-moi une recette de tajine"]


def _agent():
    biz = businesses.get("garage")
    found = pipeline.knowledge(biz).retrieve("Ma voiture GT-482-LM est prête ?")
    vals = prompt.values(biz, "Reply in French.", rag.format_context(found["hits"]), {})
    steps = []
    reply, model = brain._gemini_agent(biz, "diagnostic", prompt.render(vals), [], "Ma voiture GT-482-LM est prête ?", steps)
    return f"{model}, outils : {[s['tool'] for s in steps]}, réponse : {reply}"


def _spare():
    biz, steps = businesses.get("garage"), []
    vals = prompt.values(biz, "Reply in French.", "NO_RELEVANT_BUSINESS_DOCUMENT", {})
    reply, model = brain._groq_agent(biz, "diagnostic", prompt.render(vals), [], "Ma voiture GT-482-LM est prête ?", steps)
    return f"{model}, outils : {[s['tool'] for s in steps]}, réponse : {reply}"


def _listen():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes((3000 * np.sin(np.arange(16000) / 16)).astype("<i2").tobytes())
    r = web.post(f"{config.GROQ_BASE}/audio/transcriptions", timeout=30,
                      headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                      files={"file": ("test.wav", buffer.getvalue(), "audio/wav")}, data={"model": config.STT_MODEL})
    if r.status_code != 200:
        raise RuntimeError(f"{r.status_code} {r.text[:160]}")
    return config.STT_MODEL


def _speak(lang="fr"):
    return f"{len(asyncio.run(speech._edge_tts('Bonjour, je vous écoute.', lang))) // 1000} Ko de voix"


def _search():
    good, bad = [], []
    for biz in businesses.all_businesses():
        kb = pipeline.knowledge(biz)
        good += [kb.retrieve(q)["best_score"] for q in IN[biz.id]]
        bad += [kb.retrieve(q)["best_score"] for q in OUT]
    return (f"{kb.backend}, questions du métier : {min(good):.2f} à {max(good):.2f}, hors sujet : "
            f"{min(bad):.2f} à {max(bad):.2f}, seuil : {kb.min_score}")


def _n8n():
    return "en marche" if brain.n8n_is_up(0) else "arrêté (l'agent intégré répond à sa place)"


def run():
    lines = [f"Diagnostic du {datetime.now():%d/%m/%Y à %H:%M}"]
    for name, check in (("Écoute (Groq)", _listen), ("Recherche dans les documents", _search), ("Agent (Gemini)", _agent),
                        ("Agent de secours (Groq)", _spare), ("Voix française", _speak),
                        ("Voix marocaine", lambda: _speak("ary")), ("n8n", _n8n)):
        start = time.perf_counter()
        try:
            text = f"OK      {name} : {check()}"
        except Exception as exc:
            text = f"ERREUR  {name} : {type(exc).__name__} {str(exc)[:220]}"
        for key in (config.GEMINI_API_KEY, config.GROQ_API_KEY):
            text = text.replace(key, "***") if key else text
        lines.append(f"{text}  [{time.perf_counter() - start:.1f} s]")
        print("  " + lines[-1])
    (config.RUNTIME_DIR / "diagnostic.txt").write_text("\n".join(lines), encoding="utf-8")
