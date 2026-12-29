"""Stage-by-stage latency measurement (STT, guardrails, RAG, n8n/LLM, TTS)."""
import time
from contextlib import contextmanager


class LatencyTracker:
    def __init__(self):
        self.stages = {}            # stage name -> seconds
        self._start = time.perf_counter()

    @contextmanager
    def stage(self, name):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.stages[name] = self.stages.get(name, 0.0) + (time.perf_counter() - t0)

    def total(self):
        return time.perf_counter() - self._start

    def as_rows(self):
        return [{"stage": k, "seconds": round(v, 3)} for k, v in self.stages.items()]
