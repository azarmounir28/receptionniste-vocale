"""Private business knowledge: Retrieval-Augmented Generation (RAG).

Pipeline
1. Load the .md documents of the business (businesses/<name>/docs)
2. Chunk them along their Markdown sections (## headings); long sections are split
   into overlapping windows of CHUNK_SIZE characters with CHUNK_OVERLAP overlap.
3. Embed every chunk once (Gemini embeddings, or an offline TF-IDF written in NumPy)
   and cache the matrix on disk.
4. At question time, embed the question, rank chunks by cosine similarity, keep the
   TOP_K best ones above MIN_SCORE. If none is above MIN_SCORE, the question is
   treated as out of scope (the assistant must say it does not know).
"""
import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np

from . import config, web

@dataclass
class Chunk:
    chunk_id: str
    source: str        # file name
    doc_title: str     # H1 of the document
    section: str       # ## heading
    text: str          # text that is embedded and given to the LLM


# ------------------------------------------------------------------ chunking
def load_documents(data_dir=config.DATA_DIR):
    docs = []
    for path in sorted(Path(data_dir).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        h1 = re.search(r"^#\s+(.+)$", text, flags=re.M)
        docs.append({"source": path.name, "title": h1.group(1).strip() if h1 else path.stem, "text": text})
    return docs


def _split_long(text, size, overlap):
    """Split a long section into windows of about `size` characters, cut on line breaks."""
    lines = text.split("\n")
    windows, current = [], ""
    for line in lines:
        if current and len(current) + len(line) + 1 > size:
            windows.append(current.strip())
            current = current[-overlap:] if overlap else ""   # carry the end of the previous window
            # restart the overlap on a word boundary
            current = current[current.find(" ") + 1:] if " " in current else current
        current += line + "\n"
    if current.strip():
        windows.append(current.strip())
    return windows


def chunk_document(doc, size=config.CHUNK_SIZE, overlap=config.CHUNK_OVERLAP):
    """One chunk per ## section (intro included); long sections are windowed."""
    parts = re.split(r"^##\s+", doc["text"], flags=re.M)
    chunks = []
    for i, part in enumerate(parts):
        if i == 0:
            section = "Présentation"
            body = re.sub(r"^#\s+.+$", "", part, flags=re.M).strip()
        else:
            section, _, body = part.partition("\n")
            section, body = section.strip(), body.strip()
        if not body:
            continue
        for j, window in enumerate(_split_long(body, size, overlap)):
            text = f"{doc['title']} > {section}\n{window}"
            chunks.append(Chunk(chunk_id=f"{doc['source']}#{i}.{j}", source=doc["source"],
                                doc_title=doc["title"], section=section, text=text))
    return chunks


def build_chunks(data_dir=config.DATA_DIR):
    return [c for d in load_documents(data_dir) for c in chunk_document(d)]


# ------------------------------------------------------------------ embedders
def _normalize(m):
    m = np.asarray(m, dtype=np.float32)
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.where(norms == 0, 1, norms)


class GeminiEmbedder:
    """Gemini embeddings through the REST API (no SDK needed)."""
    name = "gemini"
    BASE = f"{config.GEMINI_BASE}/models"

    def __init__(self, api_key=config.GEMINI_API_KEY, model=config.GEMINI_EMBEDDING_MODEL, dim=config.EMBEDDING_DIM):
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is missing: set it in .env or use EMBEDDING_BACKEND=tfidf")
        self.api_key, self.model, self.dim = api_key, model, dim

    def _request(self, texts, task_type, timeout=60):
        url = f"{self.BASE}/{self.model}:batchEmbedContents"
        body = {"requests": [{"model": f"models/{self.model}", "content": {"parts": [{"text": t}]},
                              "taskType": task_type, "outputDimensionality": self.dim} for t in texts]}
        r = web.post(url, headers={"x-goog-api-key": self.api_key}, json=body, timeout=(4, timeout))
        if r.status_code != 200:
            raise RuntimeError(f"Gemini embeddings error {r.status_code}: {r.text[:200]}")
        return _normalize([e["values"] for e in r.json()["embeddings"]])

    def fit(self, texts):
        out = []
        for i in range(0, len(texts), 50):                  # small batches stay under free-tier limits
            out.append(self._request(texts[i:i + 50], "RETRIEVAL_DOCUMENT"))
        return np.vstack(out)

    def embed_query(self, text):
        return self._request([text], "RETRIEVAL_QUERY", timeout=5)[0]

    def state(self):
        return {}

    def load_state(self, state):
        pass


class TfidfEmbedder:
    """Offline fallback: TF-IDF vectors written from scratch in NumPy (no network, no model)."""
    name = "tfidf"
    STOP = set("le la les un une des de du d l et ou à a au aux en dans pour par sur avec est sont ce ces "
               "qui que quoi je tu il elle on nous vous ils mon ma mes votre vos notre nos se sa son "
               "the a an of to and or in on for is are it be do does can what how".split())

    def __init__(self):
        self.vocab, self.idf = {}, None

    @classmethod
    def tokenize(cls, text):
        text = unicodedata.normalize("NFKD", text.lower())
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        return [t for t in re.findall(r"[a-z0-9]+", text) if t not in cls.STOP and len(t) > 1]

    def _tf(self, tokens):
        v = np.zeros(len(self.vocab), dtype=np.float32)
        for t in tokens:
            if t in self.vocab:
                v[self.vocab[t]] += 1
        return v

    def fit(self, texts):
        docs = [self.tokenize(t) for t in texts]
        self.vocab = {t: i for i, t in enumerate(sorted({t for d in docs for t in d}))}
        tf = np.vstack([self._tf(d) for d in docs])
        df = (tf > 0).sum(axis=0)
        self.idf = np.log((1 + len(docs)) / (1 + df)) + 1.0
        return _normalize(tf * self.idf)

    def embed_query(self, text):
        return _normalize((self._tf(self.tokenize(text)) * self.idf)[None, :])[0]

    def state(self):
        return {"vocab": self.vocab, "idf": self.idf.tolist()}

    def load_state(self, state):
        self.vocab, self.idf = state["vocab"], np.array(state["idf"], dtype=np.float32)


def make_embedder(backend=config.EMBEDDING_BACKEND):
    return GeminiEmbedder() if backend == "gemini" else TfidfEmbedder()


# ------------------------------------------------------------------ index
class KnowledgeBase:
    def __init__(self, backend=config.EMBEDDING_BACKEND, data_dir=config.DATA_DIR,
                 top_k=config.TOP_K, min_score=config.MIN_SCORE, titles=None):
        self.titles = titles or {}            # file name -> how the assistant names the document aloud
        self.backend, self.data_dir, self.top_k, self.min_score = backend, data_dir, top_k, min_score
        self.chunks = build_chunks(data_dir)
        self.embedder = make_embedder(backend)
        self.matrix = self._load_or_build()

    def _fingerprint(self):
        h = hashlib.sha256()
        for c in self.chunks:
            h.update(c.text.encode())
        h.update(f"{self.backend}|{config.GEMINI_EMBEDDING_MODEL}|{config.EMBEDDING_DIM}".encode())
        return h.hexdigest()[:16]

    def _load_or_build(self):
        """Embeddings are computed once and cached: restarting the app costs no API call."""
        key = self._fingerprint()
        npz, meta = config.CACHE_DIR / f"index_{self.backend}_{key}.npz", config.CACHE_DIR / f"index_{self.backend}_{key}.json"
        if npz.exists() and meta.exists():
            self.embedder.load_state(json.loads(meta.read_text()))
            return np.load(npz)["matrix"]
        matrix = self.embedder.fit([c.text for c in self.chunks])
        np.savez_compressed(npz, matrix=matrix)
        meta.write_text(json.dumps(self.embedder.state()))
        return matrix

    def retrieve(self, question, top_k=None, min_score=None):
        """Return the best chunks with their cosine similarity, and an out-of-scope flag."""
        top_k = top_k or self.top_k
        min_score = self.min_score if min_score is None else min_score
        q = self.embedder.embed_query(question)
        scores = self.matrix @ q                       # cosine similarity (all vectors are unit length)
        order = np.argsort(-scores)[:top_k]
        hits = [{**asdict(self.chunks[i]), "score": float(scores[i]),
                 "spoken_title": self.titles.get(self.chunks[i].source, self.chunks[i].doc_title)}
                for i in order]
        relevant = [h for h in hits if h["score"] >= min_score]
        return {"hits": relevant, "best_score": float(scores[order[0]]) if len(order) else 0.0,
                "out_of_scope": len(relevant) == 0, "all_candidates": hits}

    def stats(self):
        sizes = [len(c.text) for c in self.chunks]
        return {"documents": len({c.source for c in self.chunks}), "chunks": len(self.chunks),
                "avg_chunk_chars": int(np.mean(sizes)), "max_chunk_chars": max(sizes),
                "backend": self.backend, "dim": int(self.matrix.shape[1])}


def format_context(hits):
    """Context block sent to the LLM: each chunk tagged with the source name to cite aloud."""
    if not hits:
        return "NO_RELEVANT_BUSINESS_DOCUMENT"
    blocks = []
    for k, h in enumerate(hits, 1):
        blocks.append(f"[Source {k} | {h['spoken_title']} | section: {h['section']}]\n{h['text']}")
    return "\n\n".join(blocks)
