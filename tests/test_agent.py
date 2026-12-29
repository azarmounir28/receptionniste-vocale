"""The agent loop, with Gemini and Groq replaced by scripted answers."""
import pytest

from concierge import brain, business, gemini

GARAGE = business.get("garage")
VALS = {"role": "test"}


@pytest.fixture(autouse=True)
def _clean():
    brain._memory.clear()


def test_tool_call_then_reply_and_memory(monkeypatch):
    call = {"role": "model", "parts": [{"functionCall": {"name": "repair_status", "args": {"plate": "GT-482-LM"}, "id": "1"},
                                        "thoughtSignature": "abc"}]}
    answers, sent = [call, {"role": "model", "parts": [{"text": "Votre Clio est prête."}]}], []

    def fake(contents, **kwargs):
        sent.append(list(contents))
        return answers[len(sent) - 1], "gemini-test"
    monkeypatch.setattr(gemini, "generate", fake)
    out = brain.think(GARAGE, "s", "Ma voiture est prête ?", VALS)
    assert out["reply"] == "Votre Clio est prête." and out["steps"][0]["output"]["status"] == "prete"
    assert sent[1][1] is call                                                    # signature sent back unchanged
    assert sent[1][2]["parts"][0]["functionResponse"]["id"] == "1"
    assert [who for who, _ in brain._memory["s"]] == ["user", "assistant"]


def test_groq_takes_over_when_gemini_is_busy(monkeypatch):
    def busy(*a, **k):
        raise gemini.GeminiError("429")
    monkeypatch.setattr(gemini, "generate", busy)
    monkeypatch.setattr(brain, "_groq_agent", lambda *a: ("Bonjour", "groq-test"))
    out = brain.think(GARAGE, "s", "Bonjour", VALS)
    assert out["engine"] == "groq-test" and out["notes"] == ["429"]


def test_n8n_tool_results_are_decoded():
    assert brain._decode('[{"response": "{\\"a\\": 1}"}]') == {"a": 1}
