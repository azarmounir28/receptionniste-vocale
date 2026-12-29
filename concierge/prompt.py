"""The agent's instructions: one template (n8n/prompt.md), filled with the business and the turn.

The n8n workflow and the built-in agent use the same values, so both behave the same way.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import config

TEMPLATE = (config.ROOT / "n8n" / "prompt.md").read_text(encoding="utf-8")


def now_for(business):
    return datetime.now(ZoneInfo(business.timezone))


def values(business, language_instruction, context, flags, photo=None, place=""):
    now = now_for(business)
    return {
        "role": business.role, "name": business.name, "currency": business.currency,
        "team": business.team, "manager": business.manager,
        "now": now.strftime("%A %Y-%m-%d, %H:%M"),
        "days": ", ".join((now + timedelta(days=i)).strftime("%A %Y-%m-%d") for i in range(1, 8)),
        "place_line": f"The customer is staying at: {place}." if place else "",
        "language": language_instruction,
        "tools": ", ".join(business.tools),
        "rules": "\n".join(f"- {r}" for r in business.rules),
        "flags": json.dumps(flags), "photo": json.dumps(photo, ensure_ascii=False) if photo else "none",
        "context": context,
    }


def render(vals):
    text = TEMPLATE
    for key, value in vals.items():
        text = text.replace("{" + key + "}", str(value))
    return text
