"""First launch: creates .env. If an older version of the project is next to this one, its two keys are reused."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = ("GEMINI_API_KEY", "GROQ_API_KEY")


def read(path):
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    return {k: line.split("=", 1)[1].strip() for line in lines for k in NAMES if line.startswith(k + "=")}


if not (HERE / ".env").exists():
    old = read(HERE.parent / "mouja-voice-concierge" / ".env")
    text = (HERE / ".env.example").read_text(encoding="utf-8")
    for name in NAMES:
        text = text.replace(f"{name}=\n", f"{name}={old.get(name, '')}\n", 1)
    (HERE / ".env").write_text(text, encoding="utf-8")
missing = [n for n in NAMES if not read(HERE / ".env").get(n)]
if missing:
    print("Il manque dans le fichier .env : " + ", ".join(missing))
    raise SystemExit(1)
