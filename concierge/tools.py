"""Business tools: the actions the assistant can really do.

Each business allows only some of them (business.json, "tools"). The check is done here, in code,
so neither the built-in agent nor the n8n workflow can use a tool that the business did not allow.
"""
import csv
import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta

import requests

from . import config, prompt, tickets

STR, INT = {"type": "string"}, {"type": "integer"}


def _p(kind, description, **more):
    return {**kind, "description": description, **more}


# What the model reads to decide when to call a tool, and with which inputs
DECLARATIONS = {
    "check_availability": {
        "description": "Free appointment slots. Always call it before offering or booking a time.",
        "parameters": {"type": "object", "properties": {
            "from_date": _p(STR, "First date the customer accepts, YYYY-MM-DD. Leave empty for the earliest."),
            "part_of_day": _p(STR, "Part of the day the customer prefers", enum=["any", "morning", "afternoon"])}}},
    "book_appointment": {
        "description": "Book a slot returned by check_availability. Needs the chosen slot and the customer's name.",
        "parameters": {"type": "object", "required": ["date", "time", "name", "reason"], "properties": {
            "date": _p(STR, "YYYY-MM-DD"), "time": _p(STR, "HH:MM, 24-hour clock"),
            "name": _p(STR, "Customer's name"), "reason": _p(STR, "Reason for the appointment, in French"),
            "phone": _p(STR, "Phone number, if given")}}},
    "repair_status": {
        "description": "Status of a car being repaired, from its number plate.",
        "parameters": {"type": "object", "required": ["plate"], "properties": {
            "plate": _p(STR, "Number plate, for example GT-482-LM")}}},
    "create_request": {
        "description": "Record a service order, a message for the team or a problem to fix.",
        "parameters": {"type": "object", "required": ["title", "details"], "properties": {
            "title": _p(STR, "Short title in French, for example 'Transfert aéroport'"),
            "details": _p(STR, "In French: what, when, how many people, any useful detail"),
            "name": _p(STR, "Customer's name, if given"),
            "priority": _p(STR, "high for an urgent problem", enum=["normal", "high"])}}},
    "escalate_to_human": {
        "description": "Hand over to a person: complaint, refund or discount, emergency, question without an answer.",
        "parameters": {"type": "object", "required": ["reason", "summary"], "properties": {
            "reason": _p(STR, "Reason", enum=["complaint", "money", "emergency", "unknown_answer", "customer_request"]),
            "summary": _p(STR, "One sentence in French that sums up the situation"),
            "urgency": _p(STR, "Urgency", enum=["normal", "high"])}}},
    "surf_forecast": {
        "description": "Wave forecast near Taghazout (Open-Meteo): height in metres and period in seconds, per day.",
        "parameters": {"type": "object", "properties": {"days": _p(INT, "Number of days from today, 1 to 7")}}},
    "weather_forecast": {
        "description": "Weather forecast in Taghazout (Open-Meteo): temperatures, rain, wind, UV, per day.",
        "parameters": {"type": "object", "properties": {"days": _p(INT, "Number of days from today, 1 to 7")}}},
    "quote_stay_price": {
        "description": "Indicative price per night in euros for a stay, from the regression model of project 1.",
        "parameters": {"type": "object", "required": ["arrival_date", "nights", "adults"], "properties": {
            "arrival_date": _p(STR, "YYYY-MM-DD"), "nights": _p(INT, "Number of nights"),
            "adults": _p(INT, "Number of adults"), "children": _p(INT, "Number of children, 0 if none")}}},
}


def declarations(business):
    return [{"name": name, **DECLARATIONS[name]} for name in business.tools]


def run(business, session_id, name, args):
    """Run one tool. Always returns a dictionary: errors are given to the model, never raised."""
    if name not in business.tools or name not in FUNCTIONS:
        return {"error": f"Tool {name} is not available at {business.name}"}
    try:
        return FUNCTIONS[name](business, session_id, args or {})
    except (ValueError, TypeError, KeyError) as exc:
        return {"error": f"Invalid input: {exc}"}
    except requests.RequestException:
        return {"error": "The forecast service does not answer right now. Offer to have the team check."}


# ------------------------------------------------------------------ diary
def _easter(year):
    """Date of Easter (Gauss / Meeus algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    j = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * j) // 451
    month, day = divmod(h + j - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _is_open(business, day):
    """Open weekday, and not a French public holiday for the businesses in France."""
    if str(day.weekday()) not in business.opening:
        return False
    if business.country != "FR":
        return True
    fixed = {(1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)}
    moving = {_easter(day.year) + timedelta(days=n) for n in (1, 39, 50)}
    return (day.month, day.day) not in fixed and day not in moving


def _busy(business, day, time):
    """Slots already taken: real bookings, plus a fixed third of the diary filled by other customers."""
    if any(r["date"] == day.isoformat() and r["time"] == time for r in tickets.read_all(business.id)):
        return True
    return hashlib.md5(f"{business.id}{day}{time}".encode()).digest()[0] % 3 == 0


def _slots(business, day):
    if not _is_open(business, day):
        return []
    hours = business.opening[str(day.weekday())]
    times = [f"{h:02d}:00" for h in range(hours[0], hours[1]) if h not in (12, 13)]
    return [t for t in times if not _busy(business, day, t)]


def _first_day(business):
    """Earliest bookable day: lead_days open days after today."""
    day, left = prompt.now_for(business).date(), business.lead_days
    while left > 0:
        day += timedelta(days=1)
        left -= _is_open(business, day)
    return day


def check_availability(business, session_id, args):
    day = first = _first_day(business)
    if args.get("from_date"):
        day = max(first, date.fromisoformat(args["from_date"]))
    if day > first + timedelta(days=90):
        return {"error": "Appointments can be booked up to 3 months ahead"}
    part, days = args.get("part_of_day", "any"), []
    for _ in range(14):
        free = _slots(business, day)
        if part == "morning":
            free = [t for t in free if t < "12:00"]
        elif part == "afternoon":
            free = [t for t in free if t >= "12:00"]
        if free:
            days.append({"date": day.isoformat(), "weekday": day.strftime("%A"), "free": free[:5]})
        if len(days) == 3:
            break
        day += timedelta(days=1)
    return {"earliest_possible": first.isoformat(), "slots": days}


def book_appointment(business, session_id, args):
    day, time = date.fromisoformat(args["date"]), str(args["time"])[:5].zfill(5)
    name = str(args.get("name", "")).strip()
    if not name:
        return {"error": "The customer's name is missing: ask for it"}
    if day < _first_day(business) or time not in _slots(business, day):
        return {"error": "This slot is not free", **check_availability(business, session_id, {"from_date": args["date"]})}
    row = tickets.add(business, session_id, "rendez-vous", str(args.get("reason", "Rendez-vous")), name=name,
                      phone=str(args.get("phone", "")), date=day.isoformat(), time=time)
    return {"status": "booked", "id": row["id"], "date": row["date"], "weekday": day.strftime("%A"), "time": time,
            "name": name}


# ------------------------------------------------------------------ look-up, requests, human
def repair_status(business, session_id, args):
    def key(plate):
        return re.sub(r"[^A-Z0-9]", "", str(plate).upper())
    with open(business.docs_dir.parent / "reparations.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if key(row["plaque"]) == key(args["plate"]):
                return {"plate": row["plaque"], "car": row["vehicule"], "status": row["etat"],
                        "detail": row["detail"], "amount_eur": int(row["montant"])}
    return {"error": f"No car with the plate {args['plate']} in the workshop. Ask the customer to repeat it."}


def create_request(business, session_id, args):
    row = tickets.add(business, session_id, "demande", str(args["title"]), str(args["details"]),
                      args.get("priority", "normal"), name=str(args.get("name", "")))
    return {"status": "recorded", "id": row["id"], "title": row["title"]}


REASONS = {"complaint": "Réclamation", "money": "Remboursement ou remise", "emergency": "Urgence",
           "unknown_answer": "Question sans réponse", "customer_request": "Demande à parler à quelqu'un"}


def escalate_to_human(business, session_id, args):
    row = tickets.add(business, session_id, "humain", REASONS.get(args.get("reason"), "À rappeler"),
                      str(args["summary"]), args.get("urgency", "normal"))
    return {"status": "sent to a person", "id": row["id"], "title": row["title"]}


# ------------------------------------------------------------------ forecasts (Open-Meteo, free, no key)
def _forecast(url, lat, lon, daily, days):
    r = requests.get(url, timeout=10, params={"latitude": lat, "longitude": lon, "daily": ",".join(daily),
                                              "timezone": "Africa/Casablanca",
                                              "forecast_days": min(7, max(1, int(days or 3)))})
    r.raise_for_status()
    d = r.json()["daily"]
    return {"days": [{"date": day, **{k: d[k][i] for k in daily}} for i, day in enumerate(d["time"])]}


def surf_forecast(business, session_id, args):
    return _forecast("https://marine-api.open-meteo.com/v1/marine", 30.55, -9.75,
                     ["wave_height_max", "swell_wave_height_max", "swell_wave_period_max"], args.get("days"))


def weather_forecast(business, session_id, args):
    return _forecast("https://api.open-meteo.com/v1/forecast", 30.545, -9.709,
                     ["temperature_2m_max", "temperature_2m_min", "precipitation_probability_max",
                      "wind_speed_10m_max", "uv_index_max"], args.get("days"))


# ------------------------------------------------------------------ price model of project 1
def quote_stay_price(business, session_id, args):
    """Same prediction as the notebook: price = w . (x - mean) / std + b."""
    model = json.loads((config.ROOT / "model" / "adr_model_core.json").read_text(encoding="utf-8"))
    arrival = date.fromisoformat(args["arrival_date"])
    nights, adults = max(1, int(args["nights"])), max(1, int(args["adults"]))
    children = max(0, int(args.get("children") or 0))
    season = math.cos(2 * math.pi * (arrival.isocalendar().week - 33) / 52)
    x = [adults, children, season, 0, 0, nights]
    price = model["bias"] + sum(w * (v - m) / s for w, v, m, s in
                                zip(model["weights"], x, model["train_mean"], model["train_std"]))
    price = max(30, price)
    return {"price_per_night_eur": round(price), "total_eur": round(price * nights), "nights": nights,
            "typical_error_eur": 40, "note": "Indicative estimate, the team confirms the final price"}


FUNCTIONS = {f.__name__: f for f in (check_availability, book_appointment, repair_status, create_request,
                                     escalate_to_human, surf_forecast, weather_forecast, quote_stay_price)}
