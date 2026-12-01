"""Test doubles for retrieval tests (no Ollama needed).

`FakeEmbedder` is a deterministic hashed bag-of-words embedder: texts sharing words get similar
vectors, so dense retrieval behaves sensibly. `FakeChatClient` stands in for ollama.AsyncClient
for the reranker and records the arguments it was called with.
"""

import hashlib
import json
import math

from app.retrieval.keyword import tokenize

DIM = 128


def _vec(text: str) -> list[float]:
    v = [0.0] * DIM
    for tok in tokenize(text):
        v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % DIM] += 1.0
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


class FakeEmbedder:
    model = "fake-embed"

    def embed_documents(self, texts):
        return [_vec(t) for t in texts]

    def embed_queries(self, texts, task=None):
        return [_vec(t) for t in texts]

    async def aembed_queries(self, texts, task=None):
        return [_vec(t) for t in texts]


class FakeChatClient:
    def __init__(self, scores_by_keyword=None, raise_error=False, raw=None):
        self.scores_by_keyword = scores_by_keyword or {}
        self.raise_error = raise_error
        self.raw = raw
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.raise_error:
            raise RuntimeError("ollama down")
        if self.raw is not None:
            return {"message": {"content": self.raw}}
        user = kwargs["messages"][1]["content"]
        scores = []
        for part in user.split("EXAMPLE ")[1:]:
            idx = int(part.split(":", 1)[0])
            score = next((s for kw, s in self.scores_by_keyword.items() if kw in part), 1)
            scores.append({"id": idx, "score": score})
        return {"message": {"content": json.dumps({"scores": scores})}}
