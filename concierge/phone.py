"""A secure link from a phone to this computer.

A phone only lets a page use its microphone over HTTPS. Cloudflare's free program "cloudflared" gives this server
a temporary https address, without any account and without opening a port on the router. The address changes at
each start and dies with the assistant. The access code (access.py) is still asked.
"""
import atexit
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

from . import access, config

VERSION = "2026.12.2"
SHA256 = "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"      # of the official Windows file
URL = f"https://github.com/cloudflare/cloudflared/releases/download/{VERSION}/cloudflared-windows-amd64.exe"
PROGRAM = config.RUNTIME_DIR / "cloudflared.exe"
PID = config.RUNTIME_DIR / "cloudflared.pid"
LOG = config.RUNTIME_DIR / "cloudflared.log"

_state = {"step": "arrêté", "address": None, "error": None, "pid": None}
_lock = threading.Lock()
ADDRESS = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com")


def _alive(pid):
    """Is this process still our cloudflared?"""
    if not pid:
        return False
    if sys.platform != "win32":
        return Path(f"/proc/{pid}").exists()
    return "cloudflared" in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                                           text=True, errors="replace").stdout.lower()


def _kill(pid):
    if _alive(pid):
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
        else:
            os.kill(int(pid), 15)


def state():
    return {"step": _state["step"], "address": _state["address"], "error": _state["error"], "code": access.code()}


def start():
    with _lock:
        if _state["step"] in ("arrêté", "erreur"):
            _state.update(step="téléchargement", address=None, error=None)
            threading.Thread(target=_run, daemon=True).start()
    return state()


def stop():
    pid = _state["pid"]
    _state.update(step="arrêté", address=None, error=None, pid=None)
    if pid:
        _kill(pid)
        PID.unlink(missing_ok=True)
    return state()


def recover():
    """The assistant was just restarted: the phone keeps the same address. A link left open longer ago is closed."""
    if not PID.exists():
        return
    pid, age = PID.read_text().strip(), time.time() - PID.stat().st_mtime
    found = ADDRESS.search(LOG.read_text(encoding="utf-8", errors="replace")) if LOG.exists() else None
    if pid.isdigit() and age < 90 and found and _alive(pid):
        _state.update(step="ouvert", address=found.group(0), pid=int(pid))
        threading.Thread(target=_watch, args=(int(pid),), daemon=True).start()
    else:
        if pid.isdigit():
            _kill(pid)
        PID.unlink(missing_ok=True)


def _watch(pid):
    """While the link is open, says every few seconds that the assistant is there, and notices if the link dies."""
    while _state["pid"] == pid:
        if not _alive(pid):
            _state.update(step="arrêté", address=None, pid=None, error="Le lien s'est fermé. Relancez-le.")
            return
        PID.write_text(str(pid))
        time.sleep(20)


def _download():
    """The official file, checked: a file with another fingerprint is refused."""
    if PROGRAM.exists() and hashlib.sha256(PROGRAM.read_bytes()).hexdigest() == SHA256:
        return
    data = requests.get(URL, timeout=(10, 300)).content
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise RuntimeError("le fichier reçu n'est pas le fichier officiel")
    PROGRAM.write_bytes(data)


def _run():
    try:
        program = os.getenv("CLOUDFLARED") or PROGRAM
        if program == PROGRAM:
            _download()
        _state["step"] = "connexion"
        LOG.unlink(missing_ok=True)
        process = subprocess.Popen(
            [str(program), "tunnel", "--no-autoupdate", "--logfile", str(LOG), "--url", f"http://127.0.0.1:{config.SERVER_PORT}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _state["pid"] = process.pid
        PID.write_text(str(process.pid))
        for _ in range(60):
            time.sleep(1)
            log = LOG.read_text(encoding="utf-8", errors="replace") if LOG.exists() else ""
            found = ADDRESS.search(log)
            if found and "Registered tunnel connection" in log:
                time.sleep(3)                                      # the new name needs a moment to be known everywhere
                _state.update(step="ouvert", address=found.group(0))
                return _watch(process.pid)
            if process.poll() is not None:
                raise RuntimeError("le programme s'est arrêté")
        raise RuntimeError("pas de réponse de Cloudflare")
    except Exception as exc:
        stop()
        _state.update(step="erreur", error=f"Le lien ne s'ouvre pas : {exc}")


atexit.register(stop)
