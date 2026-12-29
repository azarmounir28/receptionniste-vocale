"""Web server: the customer page, the voice turn, the spoken reply and the tools used by n8n.

Run:  python server.py     then open http://localhost:8600
It listens on this computer only (127.0.0.1). A phone comes in through the link of phone.py, and access.py
checks its code. On a hosting service, PUBLIC_DEMO=true opens it with limits.
"""
import secrets
import socket
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from collections import OrderedDict
from datetime import datetime
from zoneinfo import ZoneInfo

import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from concierge import access, brain, business as businesses, config, diagnostic, evaluation, languages, phone, pipeline, speech, tickets, tools

WEB = config.ROOT / "web"
spoken = OrderedDict()                 # turn id -> (text, language), for the last replies only
last_turns = {}                        # business -> last turn, shown on the "coulisses" page


async def customer_page(request):
    return FileResponse(WEB / "index.html")


async def behind_the_scenes(request):
    return FileResponse(WEB / "coulisses.html")


async def bubble_page(request):
    return FileResponse(WEB / "bubble.html")                      # shown by the desktop program (desktop/)


async def tasks_page(request):
    return FileResponse(WEB / "taches.html")


async def phone_page(request):
    return FileResponse(WEB / "telephone.html")                   # the call screen, for the iPhone


async def link_page(request):
    return FileResponse(WEB / "iphone.html")                      # on the computer: the QR code to scan


async def home(request):
    return RedirectResponse("/garage" if access.is_local(dict(request.scope["headers"])) else "/telephone")


async def api_businesses(request):
    names = {"auto": "Détection automatique", **{c: l.name for c, l in languages.LANGUAGES.items()}}
    return JSONResponse({"businesses": [b.public() for b in businesses.all_businesses()],
                         "languages": [{"code": c, "name": names[c]} for c in languages.UI_ORDER]})


def _friendly(exc):
    """A customer never sees a technical message."""
    text = str(exc)
    if "rien entendu" in text or "Empty audio" in text:
        return "Je n'ai pas bien entendu. Vous pouvez répéter ?"
    if ".env" in text or "API key" in text or "401" in text or "403" in text:
        return "L'assistant n'est pas encore configuré : une clé manque ou n'est pas acceptée."
    if "429" in text or "rate limit" in text.lower():
        return "Il y a beaucoup de demandes en ce moment. Réessayez dans quelques secondes."
    return "La connexion a été coupée. Réessayez dans un instant."


async def api_turn(request):
    form = await request.form(max_part_size=12 * 1024 * 1024)
    audio, photo = form.get("audio"), form.get("photo")
    try:
        biz = businesses.get(str(form.get("business")))
        turn = await run_in_threadpool(
            pipeline.run_turn, biz.id, str(form.get("session"))[:40], text=str(form.get("text") or "")[:1500] or None,
            audio_bytes=await audio.read() if hasattr(audio, "read") else None,
            audio_name=getattr(audio, "filename", None) or "question.wav",
            photo_bytes=await photo.read() if hasattr(photo, "read") else None,
            photo_mime=getattr(photo, "content_type", None) or "image/jpeg",
            language_choice=str(form.get("language") or "auto"), place=str(form.get("place") or ""))
    except Exception as exc:
        traceback.print_exc()                                    # the real cause stays in the server window
        return JSONResponse({"error": _friendly(exc)}, status_code=503)
    turn["id"], turn["pieces"] = keep(turn.pop("spoken"), turn["reply_language"])
    last_turns[biz.id] = turn
    public = ("id", "pieces", "heard", "gloss", "language", "reply", "reply_language")
    return JSONResponse({**{k: turn[k] for k in public},
                         "source": turn["sources"][0]["title"] if turn["sources"] and not turn["steps"] and not turn["checks"]["blocked"] else None,
                         "requests": [{k: r[k] for k in ("id", "kind", "title", "date", "time", "name")}
                                      for r in turn["requests"]]})


def keep(text, lang):
    """Keeps a text the page is about to play. Returns its number and how many sentences it has."""
    number = secrets.token_hex(8)
    spoken[number] = (text, lang)
    while len(spoken) > 200:
        spoken.popitem(last=False)
    return number, len(speech.sentences(text))


async def api_call(request):
    """What the assistant says by itself during a call: pick up, wait, check that somebody is there, hang up."""
    biz = businesses.get((await request.json()).get("business"))
    hour = datetime.now(ZoneInfo(biz.timezone)).hour
    hello = f"{biz.name}, {'bonjour' if 5 <= hour < 18 else 'bonsoir'} ! Que puis-je faire pour vous ?"

    def line(text, lang):
        return {"text": text, "id": keep(text, lang)[0]}
    return JSONResponse({"hello": line(hello, "fr"), "lines": {
        lang: dict(zip(("wait", "there", "bye"), [line(text, lang) for text in texts], strict=True))
        for lang, texts in languages.CALL_LINES.items()}})


async def api_sentence(request):
    """One sentence, complete: phones do not play a sound whose length they do not know."""
    item, n = spoken.get(request.path_params["turn"]), request.path_params["n"]
    parts = speech.sentences(item[0]) if item else []
    if n >= len(parts):
        return Response(status_code=404)
    try:
        data, mime, _ = await run_in_threadpool(speech.synthesize, parts[n], item[1])
        return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=600"})
    except Exception:
        return Response(status_code=503)


async def api_access(request):
    """The code typed (or scanned) on the phone, exchanged for a cookie."""
    try:
        value = access.try_code((await request.json()).get("code", ""))
    except TimeoutError:
        return JSONResponse({"error": "Trop d'essais. Attendez dix minutes."}, status_code=429)
    if not value:
        return JSONResponse({"error": "Ce code n'est pas le bon."}, status_code=403)
    answer = JSONResponse({"ok": True})
    answer.set_cookie("acces", value, max_age=30 * 86400, httponly=True, samesite="lax",
                      secure=not access.is_local(dict(request.scope["headers"])))
    return answer


async def api_phone(request):
    """Opens, closes or shows the link for the phone. Refused from outside this computer (access.py)."""
    if request.method == "POST":
        action = (await request.json()).get("action")
        return JSONResponse(phone.start() if action == "start" else phone.stop())
    return JSONResponse(phone.state())


async def api_restart(request):
    """Starts a new copy of the server after a change in the code, without any window. The new copy closes this one."""
    with (config.RUNTIME_DIR / "server.log").open("a", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, str(config.ROOT / "server.py"), "--no-browser"], cwd=config.ROOT, stdin=subprocess.DEVNULL,
                         stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return JSONResponse({"ok": True})


async def api_speech(request):
    """The voice is sent while it is being made, so the reply starts sooner."""
    item = spoken.get(request.path_params["turn"])
    if not item:
        return Response(status_code=404)
    text, lang = item
    if languages.LANGUAGES[lang].tts == "edge":
        stream = speech.stream(text, lang)
        try:
            first = await anext(stream)
        except Exception:                                        # voice service unreachable: offline voice below
            first = None
        if first:
            async def body():
                yield first
                async for chunk in stream:
                    yield chunk
            return StreamingResponse(body(), media_type="audio/mpeg")
    try:
        data, mime, _ = await run_in_threadpool(speech.synthesize, text, lang)
        return Response(data, media_type=mime)
    except Exception:
        return Response(status_code=503)


async def api_reset(request):
    pipeline.forget((await request.json()).get("session", ""))
    return JSONResponse({"ok": True})


async def api_requests(request):
    return JSONResponse(tickets.read_all(request.query_params.get("business"))[:60])


async def api_last(request):
    return JSONResponse(last_turns.get(request.query_params.get("business")) or {})


async def api_evaluation(request):
    if "sentence" in request.query_params:                       # the language check, one sentence at a time
        return JSONResponse(await run_in_threadpool(evaluation.hear, int(request.query_params["sentence"])))
    return JSONResponse(await run_in_threadpool(evaluation.run))


async def api_tool(request):
    """Tools for the n8n workflow. The business must allow the tool: checked in tools.run."""
    body = await request.json()
    try:
        biz = businesses.get(body.get("business", ""))
    except KeyError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    args = {k: v for k, v in (body.get("args") or {}).items() if v not in ("", None)}
    return JSONResponse(await run_in_threadpool(tools.run, biz, str(body.get("sessionId", "n8n")),
                                                request.path_params["name"], args))


async def api_health(request):
    return JSONResponse({"gemini": bool(config.GEMINI_API_KEY), "groq": bool(config.GROQ_API_KEY),
                         "n8n": await run_in_threadpool(brain.n8n_is_up, 0)})


app = Starlette(routes=[
    Route("/", home),
    Route("/coulisses", behind_the_scenes),
    Route("/bubble", bubble_page),
    Route("/taches", tasks_page),
    Route("/telephone", phone_page),
    Route("/iphone", link_page),
    Route("/api/businesses", api_businesses),
    Route("/api/turn", api_turn, methods=["POST"]),
    Route("/api/speech/{turn}", api_speech),
    Route("/api/speech/{turn}/{n:int}", api_sentence),
    Route("/api/call", api_call, methods=["POST"]),
    Route("/api/access", api_access, methods=["POST"]),
    Route("/api/phone", api_phone, methods=["GET", "POST"]),
    Route("/api/restart", api_restart, methods=["POST"]),
    Route("/api/reset", api_reset, methods=["POST"]),
    Route("/api/requests", api_requests),
    Route("/api/last", api_last),
    Route("/api/health", api_health),
    Route("/api/evaluation", api_evaluation),
    Route("/api/tools/{name}", api_tool, methods=["POST"]),
    Mount("/web", StaticFiles(directory=WEB)),
    *[Route(f"/{b}", customer_page) for b in businesses.ORDER],
], middleware=[Middleware(access.Gate)])


def prepare():
    """Before the first customer speaks: index the documents, then test each online service."""
    for biz in businesses.all_businesses():
        kb = pipeline.knowledge(biz)
        print(f"  {biz.name} : {len(kb.chunks)} passages ({kb.backend})")
    if not config.PUBLIC_DEMO:                                   # the hosted demo restarts often: spare the free quotas
        diagnostic.run()


def already_running():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", config.SERVER_PORT)) == 0


def stop_previous():
    """Closes an older copy of this server: a new launch always shows the current version (Windows)."""
    def run(*command):
        return subprocess.run(command, capture_output=True, text=True, errors="replace").stdout
    for line in run("netstat", "-ano", "-p", "tcp").splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[1] == f"127.0.0.1:{config.SERVER_PORT}" and parts[2] == "0.0.0.0:0":     # it listens
            if "python" in run("tasklist", "/FI", f"PID eq {parts[4]}", "/FO", "CSV", "/NH").lower():
                run("taskkill", "/F", "/PID", parts[4])
                time.sleep(1)


if __name__ == "__main__":
    address = f"http://localhost:{config.SERVER_PORT}/garage"
    if already_running() and sys.platform == "win32":
        stop_previous()
    if already_running():
        sys.exit(f"Le port {config.SERVER_PORT} est déjà utilisé par un autre programme.")
    phone.recover()
    print("\nAssistant vocal : http://localhost:%d" % config.SERVER_PORT)
    print("Laissez cette fenêtre ouverte. Pour arrêter : fermez-la.\n")
    threading.Thread(target=brain.watch_n8n, args=(businesses.all_businesses()[0],), daemon=True).start()
    threading.Thread(target=prepare, daemon=True).start()
    if "--no-browser" not in sys.argv and not config.PUBLIC_DEMO:
        threading.Timer(1.5, webbrowser.open, [address]).start()
    uvicorn.run(app, host="0.0.0.0" if config.PUBLIC_DEMO else "127.0.0.1", port=config.SERVER_PORT, log_level="warning")
