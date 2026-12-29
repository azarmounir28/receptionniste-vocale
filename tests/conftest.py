"""The tests never use a key, the network, or the real list of requests."""
import os
import tempfile
from pathlib import Path

os.environ.update(EMBEDDING_BACKEND="tfidf", RAG_MIN_SCORE="0.12", BRAIN="python", GEMINI_API_KEY="test",
                  GROQ_API_KEY="test")

import pytest  # noqa: E402

from concierge import tickets  # noqa: E402


@pytest.fixture(autouse=True)
def _own_requests(monkeypatch):
    with tempfile.TemporaryDirectory() as folder:
        monkeypatch.setattr(tickets, "FILE", Path(folder) / "demandes.csv")
        yield
