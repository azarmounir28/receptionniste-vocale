"""Who may use the assistant when it is reached from outside this computer.

- From this computer: everything is open.
- From a phone, through the secure link: a code is asked once, then a cookie remembers it for 30 days.
- On the hosted demo (PUBLIC_DEMO=true): anyone may talk to it, with limits. The pages that show what other
  people said stay behind the code.
"""
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import defaultdict, deque
from http.cookies import SimpleCookie

from . import config

LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"                    # no O/0, I/1 or L: easy to read and to type
SHELL = ("/telephone", "/web/", "/api/access", "/favicon.ico")  # the empty page that asks for the code
VISITOR = ("/garage", "/avocats", "/conciergerie", "/api/businesses", "/api/turn", "/api/speech/", "/api/call",
           "/api/reset", "/api/health")                         # what the public demo needs, and nothing more
THIS_COMPUTER_ONLY = ("/iphone", "/api/phone", "/api/restart")   # opening or closing the link, starting again
MAX_FAILURES, LOCK = 10, 600                                    # ten wrong codes: ten minutes of waiting
TURNS_PER_HOUR = 40 if config.PUBLIC_DEMO else 120              # for one visitor
TURNS_PER_DAY = 400                                             # for everybody: protects the free AI quotas

_failures, _turns, _day = deque(), defaultdict(deque), {"date": "", "count": 0}


def code():
    """The access code: from the environment, or made once and kept in runtime/ (never sent to GitHub)."""
    if config.ACCESS_CODE:
        return config.ACCESS_CODE
    path = config.RUNTIME_DIR / "code_acces.txt"
    if not path.exists():
        text = "".join(secrets.choice(LETTERS) for _ in range(8))
        path.write_text(f"{text[:4]}-{text[4:]}", encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def _plain(text):
    return "".join(c for c in str(text).upper() if c.isalnum())


def _pass():
    return hmac.new(_plain(code()).encode(), b"accueil-vocal", hashlib.sha256).hexdigest()


def try_code(text):
    """The cookie value if the code is right, None if it is wrong. Raises TimeoutError after too many errors."""
    now = time.time()
    while _failures and now - _failures[0] > LOCK:
        _failures.popleft()
    if len(_failures) >= MAX_FAILURES:
        raise TimeoutError
    if hmac.compare_digest(_plain(text).encode(), _plain(code()).encode()):
        return _pass()
    _failures.append(now)
    return None


def is_local(headers):
    """The request was typed on this computer: right address, and it did not come through the link."""
    host = headers.get(b"host", b"").decode("latin-1").rsplit(":", 1)[0]
    return host in ("localhost", "127.0.0.1") and b"cf-connecting-ip" not in headers and b"x-forwarded-for" not in headers


def has_pass(headers):
    cookie = SimpleCookie(headers.get(b"cookie", b"").decode("latin-1"))
    return "acces" in cookie and hmac.compare_digest(cookie["acces"].value.encode(), _pass().encode())


def _too_many(visitor):
    now, today = time.time(), time.strftime("%Y-%m-%d")
    if _day["date"] != today:
        _day.update(date=today, count=0)
        _turns.clear()
    mine = _turns[visitor]
    while mine and now - mine[0] > 3600:
        mine.popleft()
    if len(mine) >= TURNS_PER_HOUR or _day["count"] >= TURNS_PER_DAY:
        return True
    mine.append(now)
    _day["count"] += 1
    return False


def decide(path, headers, client=""):
    """None if the request may go on, else the error status."""
    if is_local(headers):
        # Another web site open in the same browser must not be able to open the link
        origin = headers.get(b"origin", b"").decode("latin-1")
        foreign = origin and not re.match(r"https?://(localhost|127\.0\.0\.1)(:\d+)?$", origin)
        return 404 if foreign and path.startswith(THIS_COMPUTER_ONLY) else None
    if path.startswith(THIS_COMPUTER_ONLY):
        return 404
    if path == "/" or path.startswith(SHELL):
        return None
    if not has_pass(headers) and not (config.PUBLIC_DEMO and path.startswith(VISITOR)):
        return 401
    if path == "/api/turn":
        visitor = headers.get(b"cf-connecting-ip") or headers.get(b"x-forwarded-for", b"").split(b",")[0].strip()
        if _too_many(visitor or client):
            return 429
    return None


def fresh(path, send):
    """Pages and programs are asked again at each visit: a phone that keeps an old page would not match the server.
    Fonts, pictures and models may be kept."""
    if path.startswith("/api/") or path.endswith((".woff2", ".png", ".onnx", ".wasm")):
        return send

    async def send_fresh(message):
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message["headers"], (b"cache-control", b"no-cache")]}
        await send(message)
    return send_fresh


class Gate:
    """Checks every request before the rest of the server sees it."""
    MESSAGES = {401: "Le code d'accès est nécessaire.", 404: "Page introuvable.",
                429: "Vous avez beaucoup parlé ! Réessayez dans une heure."}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        status = decide(scope["path"], dict(scope["headers"]), (scope.get("client") or ("",))[0])
        if status is None:
            return await self.app(scope, receive, fresh(scope["path"], send))
        page = not scope["path"].startswith("/api/")
        body = json.dumps({"error": self.MESSAGES[status]}, ensure_ascii=False).encode()
        headers = [(b"content-type", b"application/json; charset=utf-8"), (b"content-length", str(len(body)).encode())]
        if status == 401 and page:                                    # a page: go and type the code
            status, headers = 303, headers + [(b"location", b"/telephone")]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
