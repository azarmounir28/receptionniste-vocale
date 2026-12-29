"""One business = one folder in businesses/ (business.json + docs/*.md).

Adding a client to the platform means adding a folder: no code to change.
"""
import json
from dataclasses import dataclass, field

from . import config

ROOT = config.ROOT / "businesses"
DEFAULT = "conciergerie"
ORDER = ["garage", "avocats", "conciergerie"]


@dataclass
class Business:
    id: str
    name: str
    short: str
    sector: str
    city: str
    country: str                 # "FR" or "MA": emergency numbers, time zone
    currency: str
    prefix: str                  # prefix of the request numbers (GT-1224-4821)
    headline: str
    invite: str
    role: str                    # who the assistant is, for the LLM prompt
    team: str
    manager: str
    rules: list
    tools: list                  # the only tools this business allows
    opening: dict                # weekday (0 = Monday) -> [opening hour, closing hour]
    doc_titles: dict             # file name -> how the assistant names it aloud
    vocabulary: str              # hint for the speech recogniser
    examples: list
    facts: list
    photo_hint: str
    photo_role: str
    places: list = field(default_factory=list)
    lead_days: int = 1           # earliest appointment: today + lead_days
    slot_minutes: int = 60
    skip_frustration: list = field(default_factory=list)
    confidential_patterns: list = field(default_factory=list)

    @property
    def docs_dir(self):
        return ROOT / self.id / "docs"

    @property
    def timezone(self):
        return "Africa/Casablanca" if self.country == "MA" else "Europe/Paris"

    @property
    def emergency(self):
        return "15" if self.country == "MA" else "112"

    def public(self):
        """What the client page may know (never the rules or the prompt)."""
        keys = ("id", "name", "short", "sector", "city", "headline", "invite", "examples", "facts", "places",
                "photo_hint")
        return {k: getattr(self, k) for k in keys}


_cache = {}


def get(business_id=DEFAULT):
    if business_id not in _cache:
        path = ROOT / business_id / "business.json"
        if business_id not in ORDER or not path.exists():
            raise KeyError(f"Unknown business: {business_id}")
        _cache[business_id] = Business(id=business_id, **json.loads(path.read_text(encoding="utf-8")))
    return _cache[business_id]


def all_businesses():
    return [get(b) for b in ORDER]
