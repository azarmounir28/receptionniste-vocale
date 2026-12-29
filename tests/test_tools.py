"""The actions: diary, repairs, requests, price model."""
from datetime import date

import pytest

from concierge import business, tickets, tools

GARAGE, LAW, STAYS = (business.get(b) for b in business.ORDER)


def test_each_business_uses_only_its_own_tools():
    assert "error" in tools.run(LAW, "s", "repair_status", {"plate": "GT-482-LM"})
    assert "error" in tools.run(GARAGE, "s", "surf_forecast", {})
    for biz in (GARAGE, LAW, STAYS):
        assert {d["name"] for d in tools.declarations(biz)} == set(biz.tools)


def test_repair_status_accepts_any_way_of_saying_the_plate():
    for plate in ("GT-482-LM", "gt 482 lm", "GT482LM"):
        assert tools.run(GARAGE, "s", "repair_status", {"plate": plate})["car"] == "Renault Clio"
    assert "error" in tools.run(GARAGE, "s", "repair_status", {"plate": "AA-000-AA"})


@pytest.mark.parametrize("biz", [GARAGE, LAW])
def test_slots_are_in_opening_hours(biz):
    for day in tools.run(biz, "s", "check_availability", {})["slots"]:
        d = date.fromisoformat(day["date"])
        first, last = biz.opening[str(d.weekday())]
        assert all(first <= int(t[:2]) < last for t in day["free"])


def test_closed_on_french_public_holidays():
    for day in (date(2026, 12, 25), date(2027, 1, 1), date(2027, 3, 29), date(2027, 5, 6)):   # Easter Monday, Ascension
        assert not tools._is_open(GARAGE, day)
    assert tools._is_open(GARAGE, date(2026, 12, 28)) and not tools._is_open(LAW, date(2026, 12, 26))


def test_booking_takes_the_slot_and_needs_a_name():
    slot = tools.run(GARAGE, "s", "check_availability", {})["slots"][0]
    args = {"date": slot["date"], "time": slot["free"][0], "reason": "Freins"}
    assert "error" in tools.run(GARAGE, "s", "book_appointment", args)
    booked = tools.run(GARAGE, "s", "book_appointment", {**args, "name": "Karim"})
    assert booked["status"] == "booked" and booked["id"].startswith("GT-")
    assert "error" in tools.run(GARAGE, "s", "book_appointment", {**args, "name": "Lina"})     # already taken
    assert [r["name"] for r in tickets.read_all("garage")] == ["Karim"] and not tickets.read_all("avocats")


def test_bad_inputs_are_explained_to_the_model_not_raised():
    assert "error" in tools.run(GARAGE, "s", "book_appointment", {"date": "lundi", "time": "10:00", "name": "K"})
    assert "error" in tools.run(STAYS, "s", "quote_stay_price", {"nights": 3})


def test_price_model_is_higher_in_august_than_in_february():
    def price(day):
        return tools.run(STAYS, "s", "quote_stay_price", {"arrival_date": day, "nights": 4, "adults": 2})["price_per_night_eur"]
    assert price("2027-08-14") > price("2027-02-10") + 50
