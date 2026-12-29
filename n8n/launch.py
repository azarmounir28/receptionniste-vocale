"""Installs n8n once, imports the workflow, then starts it. Used by LANCER_N8N.bat.

The Gemini key is read from .env and only given to the n8n process as an environment variable.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from concierge import config  # noqa: E402

VERSION = "2.50.20"
APP, DATA = HERE.parent.parent / "n8n-app", HERE.parent.parent / "n8n-data"
N8N = APP / "node_modules" / ".bin" / ("n8n.cmd" if os.name == "nt" else "n8n")
DONE = APP / "installed.txt"


def stop(message):
    print("\n" + message)
    sys.exit(1)


def check_node():
    node, npm = shutil.which("node"), shutil.which("npm")
    version = subprocess.run([node, "-v"], capture_output=True, text=True).stdout.strip() if node else ""
    if not npm or int((re.findall(r"\d+", version) or ["0"])[0]) < 24:
        stop(f"n8n demande Node.js 24 ou plus (version trouvée : {version or 'aucune'}).\n"
             "Installe la version LTS depuis https://nodejs.org, puis relance ce fichier.")
    print(f"Node.js {version}")
    return npm


def clean_interrupted():
    """An installation stopped half way leaves incomplete files that npm takes for good ones: start clean."""
    if (APP / "node_modules").exists():
        old = APP.parent / f"n8n-app-old-{int(time.time())}"
        old.mkdir()
        (APP / "node_modules").rename(old / "node_modules")
        remove = ["cmd", "/c", "rmdir", "/s", "/q", str(old)] if os.name == "nt" else ["rm", "-rf", str(old)]
        subprocess.Popen(remove, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install(npm):
    if DONE.exists() and N8N.exists():
        return
    print(f"Installation de n8n {VERSION} (une seule fois, environ 420 Mo à télécharger, 2,6 Go sur le disque). Laisse cette fenêtre ouverte.")
    APP.mkdir(exist_ok=True)
    clean_interrupted()
    (APP / "package.json").write_text('{"name": "n8n-app", "private": true, "dependencies": {"n8n": "%s"}}' % VERSION)
    shutil.copy(HERE / "package-lock.json", APP)      # the exact list of files: npm downloads without searching
    command = [npm, "install", "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error", "--prefer-offline",
               "--fetch-retries=8", "--fetch-timeout=120000", "--maxsockets=12"]
    for attempt in range(1, 7):                       # what is already downloaded is kept between attempts
        if (subprocess.run(command, cwd=APP).returncode == 0 and N8N.exists()
                and subprocess.run([npm, "rebuild", "sqlite3"], cwd=APP).returncode == 0):   # its database engine
            DONE.write_text(VERSION)
            return
        print(f"Connexion coupée (essai {attempt} sur 6), je reprends dans 10 secondes...")
        time.sleep(10)
    stop("L'installation de n8n n'a pas abouti. Relance ce fichier : il reprendra où il s'est arrêté.")


def main():
    if not config.GEMINI_API_KEY:
        stop("La clé GEMINI_API_KEY est vide dans le fichier .env.")
    install(check_node())
    DATA.mkdir(exist_ok=True)
    env = {**os.environ, "N8N_USER_FOLDER": str(DATA), "GEMINI_API_KEY": config.GEMINI_API_KEY,
           "N8N_BLOCK_ENV_ACCESS_IN_NODE": "false",   # lets the credential read GEMINI_API_KEY
           "N8N_LISTEN_ADDRESS": "127.0.0.1", "N8N_DIAGNOSTICS_ENABLED": "false",
           "N8N_VERSION_NOTIFICATIONS_ENABLED": "false", "N8N_DEFAULT_LOCALE": "en",
           "GENERIC_TIMEZONE": "Africa/Casablanca", "NODE_OPTIONS": "--max-old-space-size=1536"}

    def n8n(*args):
        return subprocess.run([str(N8N), *args], env=env, cwd=HERE).returncode

    marker, stamp = DATA / "workflow.txt", hashlib.sha256((HERE / "workflow.json").read_bytes()).hexdigest()[:16]
    if not marker.exists() or marker.read_text() != stamp:
        print("Import du workflow...")
        if (n8n("import:credentials", "--input=credential.json") or n8n("import:workflow", "--input=workflow.json")
                or n8n("publish:workflow", "--id=awalReceptionist")):
            stop("L'import du workflow a échoué : envoie ce qui est affiché à Claude.")
        marker.write_text(stamp)
    print("\nn8n démarre. Pour voir le workflow : http://localhost:5678")
    print("La première fois, n8n te demande de créer un compte : il reste sur ton PC.\n")
    n8n("start")


if __name__ == "__main__":
    main()
