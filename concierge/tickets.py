"""Everything the assistant recorded: appointments, requests, messages for a human.

One CSV file (runtime/demandes.csv), written by the tools and by the code guardrails, so the
company always finds what was promised to a customer.
"""
import csv
import random
import threading
from datetime import datetime

from . import config

FILE = config.RUNTIME_DIR / "demandes.csv"
FIELDS = ["id", "created_at", "business", "session_id", "kind", "priority", "title", "details", "name", "phone",
          "date", "time"]
_lock = threading.Lock()


def add(business, session_id, kind, title, details="", priority="normal", name="", phone="", date="", time=""):
    """kind: "rendez-vous", "demande", "humain" (to call back) or "bloqué" (stopped by a guardrail)."""
    row = {"id": f"{business.prefix}-{datetime.now():%m%d}-{random.randint(1000, 9999)}",
           "created_at": datetime.now().isoformat(timespec="seconds"), "business": business.id,
           "session_id": session_id, "kind": kind, "priority": priority, "title": title[:120],
           "details": details[:500], "name": name[:80], "phone": phone[:30], "date": date, "time": time}
    with _lock:
        new = not FILE.exists()
        with FILE.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)
    return row


def read_all(business_id=None):
    if not FILE.exists():
        return []
    with FILE.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if not business_id or r["business"] == business_id]
    return rows[::-1]
