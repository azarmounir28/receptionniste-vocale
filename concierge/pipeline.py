"""One conversation turn, from the customer's voice to the reply.

1. listen      voice -> text, with a language router (stt.py)
2. translate   Darija / Tachelhit -> French, for the documents and the guardrails (translate.py)
3. protect     code guardrails, before any AI model decides anything (guardrails.py)
4. look        photo -> short description (vision.py)
5. search      the right passages of the company's documents (rag.py)
6. think       agent: understands, calls tools, writes the reply (brain.py: n8n or built-in)
7. protect     the reply is checked again: no money promise can get out (guardrails.py)
8. speak       done by the server while the page plays it (speech.py)
"""
import re
from collections import OrderedDict

from . import brain, business as businesses, config, guardrails, languages, prompt, rag, speech, stt, tickets
from . import translate, vision
from .metrics import LatencyTracker

_kb, _offline = {}, {}
_talks = OrderedDict()          # for each conversation: the language spoken, and the one asked for the answers


def _talk(session_id):
    talk = _talks.setdefault(session_id, {})
    _talks.move_to_end(session_id)
    while len(_talks) > 200:
        _talks.popitem(last=False)
    return talk


def forget(session_id):
    _talks.pop(session_id, None)
    brain.reset(session_id)


def _reply_in(talk, language, asked):
    """The answer follows the language spoken, unless the customer asked for another one."""
    if asked:
        talk["wish"] = {"reply": asked, "speaking": language}
    elif talk.get("wish") and talk["wish"]["speaking"] != language:      # they now speak something else: follow them
        talk.pop("wish")
    talk["language"] = language
    return languages.reply_language(talk["wish"]["reply"] if talk.get("wish") else language)


def knowledge(biz):
    """The document index of a business. If Gemini embeddings fail, the offline index takes over."""
    if biz.id not in _kb:
        args = {"data_dir": biz.docs_dir, "titles": biz.doc_titles}
        try:
            _kb[biz.id] = rag.KnowledgeBase(**args)
        except Exception:
            _kb[biz.id] = rag.KnowledgeBase(backend="tfidf", min_score=0.12, **args)
    return _kb[biz.id]


def _search(biz, query):
    try:
        return knowledge(biz).retrieve(query)
    except Exception:                                  # slow or cut network: this question uses the offline index
        if biz.id not in _offline:
            _offline[biz.id] = rag.KnowledgeBase(backend="tfidf", min_score=0.12, data_dir=biz.docs_dir,
                                                 titles=biz.doc_titles)
        return _offline[biz.id].retrieve(query)


def run_turn(business_id, session_id, text=None, audio_bytes=None, audio_name="question.wav", photo_bytes=None,
             photo_mime="image/jpeg", language_choice="auto", place=""):
    biz = businesses.get(business_id)
    lat, notes = LatencyTracker(), []
    out = {"business": biz.id, "session": session_id, "steps": [], "requests": [], "photo": None, "gloss": None, "reply_french": None,
           "listener": None}

    talk, asked, french = _talk(session_id), None, None

    # 1. Listen
    if audio_bytes:
        with lat.stage("Écoute"):
            heard = stt.transcribe(audio_bytes, language_choice, audio_name, biz.vocabulary, talk.get("language"))
        text, language, french, asked = heard["text"], heard["language"], heard.get("french"), heard.get("asked")
        out["listener"], out["first"] = heard["engine"], heard.get("first")
        notes += heard["notes"]
    else:
        language = languages.guess_language(text or "") if language_choice == "auto" else language_choice
    text = (text or "").strip()
    if not text and not photo_bytes:
        raise stt.STTError("Je n'ai rien entendu")
    text = text or "Voici une photo."
    if language_choice == "auto":
        reply_lang = _reply_in(talk, language, asked or languages.asked_language(text))
    else:
        reply_lang = languages.reply_language(language)
    out.update(heard=text, language=language, reply_language=reply_lang)

    # 2. Translate
    if french:                                         # Gemini translated while it listened
        out["gloss"] = french
    elif translate.needs_gloss(language):
        with lat.stage("Traduction"):
            try:
                out["gloss"] = translate.to_french(text, language)
            except translate.TranslationError as exc:
                notes.append(f"Traduction : {exc}")

    # 3. Protect (before)
    report = guardrails.check_input(text, out["gloss"], biz)
    out["checks"] = {**report.flags(), "reasons": report.reasons, "blocked": report.blocked, "replaced": False}

    # 4. Look
    if photo_bytes and not report.blocked:
        with lat.stage("Photo"):
            try:
                out["photo"] = vision.analyze_photo(photo_bytes, photo_mime, text, biz.photo_role)
            except Exception as exc:
                notes.append(f"Photo : {exc}")

    # 5. Search
    with lat.stage("Recherche"):
        query = out["gloss"] or text
        if out["photo"]:
            query += f" {out['photo'].get('item', '')} {out['photo'].get('problem', '')}"
        found = _search(biz, query)
    out["sources"] = [{"title": h["spoken_title"], "section": h["section"], "score": round(h["score"], 3),
                       "text": h["text"].split("\n", 1)[-1]} for h in found["hits"]]
    out["best_score"] = round(found["best_score"], 3)

    # 6. Think
    if report.blocked:
        out.update(reply=guardrails.reply_for_blocked(report, reply_lang, biz), engine="règle dans le code")
        title = ("Information confidentielle demandée" if report.confidential else
                 "Code d'accès demandé" if report.secret_request else "Tentative de contourner les règles")
        out["requests"].append(tickets.add(biz, session_id, "bloqué", title, out["gloss"] or text, "high"))
    else:
        message = f"{text}\n(French translation: {out['gloss']})" if out["gloss"] else text
        think_in = "fr" if translate.needs_gloss(reply_lang) else reply_lang
        vals = prompt.values(biz, languages.instruction_for(think_in), rag.format_context(found["hits"]),
                             report.flags(), out["photo"], place)
        with lat.stage("Réflexion"):
            answer = brain.think(biz, session_id, message, vals)
        out.update(reply=answer["reply"], steps=answer["steps"], engine=answer["engine"])
        notes += answer["notes"]
        ids = {s["output"].get("id") for s in out["steps"] if isinstance(s["output"], dict)} - {None}
        out["requests"] += [r for r in tickets.read_all(biz.id) if r["id"] in ids]

    # 7. Protect (after)
    reply, replaced, reason = guardrails.check_output(out["reply"], report, reply_lang, biz)
    if replaced:
        out["checks"].update(replaced=True, reasons=out["checks"]["reasons"] + [reason])
        out["requests"].append(tickets.add(biz, session_id, "bloqué", "Promesse d'argent bloquée", out["reply"], "high"))
    elif not report.blocked and translate.needs_gloss(reply_lang):
        out["reply_french"] = reply
        with lat.stage("Traduction de la réponse"):
            try:
                reply = translate.from_french(reply, reply_lang)
            except translate.TranslationError as exc:      # better a reply in French than no reply
                notes.append(f"Traduction : {exc}")
                out["reply_language"] = reply_lang = "fr"
    if report.emergency and biz.emergency not in reply:
        reply = f"{guardrails.emergency_note(reply_lang, biz.country)} {reply}"
    if report.escalate and not out["requests"]:        # the agent forgot to warn someone: the code does it
        out["requests"].append(tickets.add(biz, session_id, "humain", "Urgence" if report.emergency else "À rappeler",
                                           out["gloss"] or text, "high"))
    out["reply"] = re.sub(r"[*_`#]{1,3}", "", reply).strip()
    out["spoken"] = speech.clean_for_speech(reply, reply_lang)
    out["timings"], out["seconds"], out["notes"] = lat.as_rows(), round(lat.total(), 2), notes
    return out
