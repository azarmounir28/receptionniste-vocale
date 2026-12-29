"""From outside this computer: nothing without the code, and never the control of the link itself."""
import pytest

from concierge import access, config, speech

AWAY = {b"host": b"abc-def.trycloudflare.com", b"cf-connecting-ip": b"1.2.3.4"}
HERE = {b"host": b"localhost:8600"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_CODE", "ABCD-2345")
    monkeypatch.setattr(config, "PUBLIC_DEMO", False)
    access._failures.clear()
    access._turns.clear()


def with_code():
    return {**AWAY, b"cookie": b"acces=" + access.try_code("abcd2345").encode()}


def test_this_computer_needs_no_code():
    assert access.decide("/api/turn", HERE) is None and access.decide("/api/phone", HERE) is None


def test_a_phone_needs_the_code():
    assert access.decide("/telephone", AWAY) is None                       # the page that asks for it
    assert access.decide("/api/turn", AWAY) == 401 and access.decide("/coulisses", AWAY) == 401
    assert access.decide("/api/turn", {**AWAY, b"cookie": b"acces=wrong"}) == 401
    assert access.decide("/api/turn", with_code()) is None


def test_pretending_to_be_this_computer_is_not_enough():
    assert access.decide("/api/turn", {**AWAY, b"host": b"localhost:8600"}) == 401


def test_the_link_is_controlled_from_this_computer_only():
    assert access.decide("/api/phone", with_code()) == 404
    assert access.decide("/api/phone", {**HERE, b"origin": b"https://another-site.com"}) == 404
    assert access.decide("/api/phone", {**HERE, b"origin": b"http://localhost:8600"}) is None


def test_ten_wrong_codes_close_the_door():
    for _ in range(access.MAX_FAILURES):
        assert access.try_code("0000") is None
    with pytest.raises(TimeoutError):
        access.try_code("ABCD-2345")


def test_the_public_demo_hides_what_others_said(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_DEMO", True)
    assert access.decide("/api/turn", AWAY) is None
    assert access.decide("/api/requests", AWAY) == 401 and access.decide("/api/last", AWAY) == 401


def test_a_visitor_cannot_use_up_the_free_quota():
    phone = with_code()
    answers = [access.decide("/api/turn", phone) for _ in range(access.TURNS_PER_HOUR + 1)]
    assert answers[-2] is None and answers[-1] == 429


def test_reply_is_cut_into_sentences():
    assert speech.sentences("Bonjour ! La révision est à 199 euros et prend deux heures. Voulez-vous un rendez-vous ?") == [
        "Bonjour ! La révision est à 199 euros et prend deux heures.", "Voulez-vous un rendez-vous ?"]
    assert speech.sentences("D'accord.") == ["D'accord."]
