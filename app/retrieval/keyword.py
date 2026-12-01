"""Keyword retrieval: tokenizer + BM25 (no external dependency).

Implements Okapi BM25 over a small in-memory corpus (the template chunks of one section).
Template corpora are small (hundreds to a few thousand chunks), so building the index on
demand and caching it until the store changes is simpler and more reliable than keeping a
second persistent index in sync with the vector store.

The tokenizer lowercases, drops stopwords and applies a deliberately light suffix stemmer so
"investing/invested/investments" match. The same tokenizer is used for documents and queries.
"""

import math
import re
from collections import Counter

STOPWORDS = frozenset("""
a an and are as at be been but by for from has have had he her his i if in into is it its of on
or our she so than that the their them then there these they this those to us was we were will
with you your yours would should could can may might also any all not no nor per via
""".split())

_TOKEN = re.compile(r"[a-z0-9]+")


def stem(token: str) -> str:
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    return [
        stem(t) for t in _TOKEN.findall(text.lower())
        if len(t) > 1 and t not in STOPWORDS
    ]


def top_terms(text: str, limit: int = 30) -> list[str]:
    """Most frequent distinct tokens (ties keep first-seen order): a compact BM25 query."""
    counts = Counter(tokenize(text))
    order = {tok: i for i, tok in enumerate(dict.fromkeys(tokenize(text)))}
    ranked = sorted(counts, key=lambda t: (-counts[t], order[t]))
    return ranked[:limit]


class BM25Index:
    def __init__(self, documents: list[str], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self._tfs = [Counter(tokenize(d)) for d in documents]
        self._lens = [sum(tf.values()) for tf in self._tfs]
        self._n = len(documents)
        self._avg = (sum(self._lens) / self._n) if self._n else 0.0
        df: Counter = Counter()
        for tf in self._tfs:
            df.update(tf.keys())
        self._idf = {
            term: math.log(1 + (self._n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()
        }

    def scores(self, query_tokens: list[str]) -> list[float]:
        out = [0.0] * self._n
        for term in set(query_tokens):
            idf = self._idf.get(term)
            if idf is None:
                continue
            for i, tf in enumerate(self._tfs):
                freq = tf.get(term, 0)
                if not freq:
                    continue
                norm = 1 - self.b + self.b * (self._lens[i] / self._avg if self._avg else 1)
                out[i] += idf * freq * (self.k1 + 1) / (freq + self.k1 * norm)
        return out

    def top(self, query_tokens: list[str], n: int) -> list[tuple[int, float]]:
        """(document index, score) for the best `n` documents with a positive score."""
        scored = [(i, s) for i, s in enumerate(self.scores(query_tokens)) if s > 0]
        scored.sort(key=lambda x: -x[1])
        return scored[:n]
