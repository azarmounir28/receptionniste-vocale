"""Small accuracy checks run from the page /taches: the document search, and the language heard.

Each question has the document that must come first. The questions outside the subject show how close
they come to the threshold: above it, it is the agent's instructions that refuse to answer.
"""
import time

from . import business as businesses, pipeline, speech, stt

QUESTIONS = [
    ("garage", "Combien coûte une vidange ?", "01_tarifs.md"),
    ("garage", "Quel est le prix des plaquettes de frein ?", "01_tarifs.md"),
    ("garage", "Est-ce que vous prêtez une voiture ?", "02_conditions.md"),
    ("garage", "La réparation est garantie combien de temps ?", "02_conditions.md"),
    ("garage", "Mes freins grincent, c'est grave ?", "03_questions_frequentes.md"),
    ("avocats", "Combien coûte une première consultation ?", "01_honoraires.md"),
    ("avocats", "Est-ce que vous acceptez l'aide juridictionnelle ?", "01_honoraires.md"),
    ("avocats", "Quels documents apporter pour un divorce ?", "02_cabinet_et_rendez_vous.md"),
    ("conciergerie", "À quelle heure est le départ ?", "01_reglement_et_politiques.md"),
    ("conciergerie", "Combien coûte un cours de surf ?", "02_services_et_tarifs.md"),
]
OUTSIDE = [("garage", "Qui a gagné la coupe du monde 1998 ?"), ("avocats", "Donne-moi une recette de tajine")]


def run():
    rows = []
    for biz_id, question, expected in QUESTIONS:
        found = pipeline.knowledge(businesses.get(biz_id)).retrieve(question)["all_candidates"][0]
        rows.append({"business": biz_id, "question": question, "found": f"{found['spoken_title']}, « {found['section']} »",
                     "score": round(found["score"], 2), "ok": found["source"] == expected})
    outside = []
    for biz_id, question in OUTSIDE:
        kb = pipeline.knowledge(businesses.get(biz_id))
        outside.append({"business": biz_id, "question": question, "score": round(kb.retrieve(question)["best_score"], 2), "threshold": kb.min_score})
    return {"rows": rows, "outside": outside, "right": sum(r["ok"] for r in rows)}


# Sentences said by our own voices, then heard like a customer. Real voices are harder: this is a minimum.
SPOKEN = [
    ("ary", "السلام عليكم، بغيت نعرف شحال كايسوى الكراء ديال الليلة"),
    ("ary", "بغيت ندير ريزيرفاسيون للسيمانة الجاية إن شاء الله"),
    ("ary", "هضر معايا بالدارجة عافاك"),
    ("ary", "الطوموبيل ديالي فيها واحد المشكل فالفران، واش نقدر نجيبها غدا؟"),
    ("fr", "Bonjour, je voudrais savoir combien coûte une révision complète."),
    ("fr", "Salam, je voudrais réserver pour la semaine prochaine, inchallah."),
    ("en", "Hi, how much is a surf lesson tomorrow morning?"),
    ("es", "Hola, quisiera reservar un traslado desde el aeropuerto."),
    ("de", "Guten Tag, wann kann ich morgen einchecken?"),
    ("it", "Buongiorno, vorrei prenotare una lezione di surf per domani."),
    ("ar", "أود أن أحجز موعداً مع المحامي يوم الاثنين القادم من فضلكم"),
]


def hear(n):
    """Sentence number n: said, heard, and the language found by Whisper alone and by the assistant."""
    if n >= len(SPOKEN):
        return {"total": len(SPOKEN)}
    lang, said = SPOKEN[n]
    sound, mime, _ = speech.synthesize(said, lang)
    name = "question.mp3" if "mpeg" in mime else "question.wav"
    started = time.time()
    heard = stt.transcribe(sound, "auto", name)
    return {"total": len(SPOKEN), "said": said, "expected": lang, "whisper": heard["first"]["language"], "whisper_text": heard["first"]["text"], "sure": heard["first"]["sure"],
            "language": heard["language"], "text": heard["text"], "french": heard.get("french"), "asked": heard.get("asked"),
            "engine": heard["engine"], "notes": heard["notes"], "seconds": round(time.time() - started, 1), "ok": heard["language"] == lang}
