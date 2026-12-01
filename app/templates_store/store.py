"""Template chunk storage (ChromaDB, persistent) - data access only.

Stores section-level template chunks with metadata (doc id, filename, section, clientType,
mandateType, currency) and document embeddings. It exposes the two primitives hybrid retrieval
needs, and nothing about ranking:
  * `dense_search`  - vector similarity per query embedding (optionally filtered by section),
  * `get_chunks`    - the raw chunk texts (optionally by section) for the keyword (BM25) index.
A `version` counter increments on every add/delete so keyword indexes know when to rebuild.
The Chroma collection name includes the embedding model, so switching embedding models never
collides with vectors of a different dimension (re-ingest templates after switching).
"""

import re
import uuid
from functools import lru_cache
from typing import Optional

import chromadb

from app.config import get_settings
from app.templates_store.embeddings import OllamaEmbedder
from app.templates_store.ingest import Chunk


def _collection_name(model: str) -> str:
    return "proposal_templates__" + re.sub(r"[^a-zA-Z0-9]+", "_", model).strip("_")[:40]


class TemplateStore:
    def __init__(self, embedder=None, path: Optional[str] = None) -> None:
        settings = get_settings()
        self._embedder = embedder or OllamaEmbedder()
        self._client = chromadb.PersistentClient(path=path or settings.chroma_path)
        self._collection = self._client.get_or_create_collection(
            name=_collection_name(self._embedder.model), metadata={"hnsw:space": "cosine"}
        )
        self.version = 0

    @property
    def embedder(self):
        return self._embedder

    # ---- writes -------------------------------------------------------------------------
    def add_document(self, filename: str, chunks: list[Chunk], metadata: dict) -> str:
        doc_id = uuid.uuid4().hex
        if not chunks:
            return doc_id
        self._collection.add(
            ids=[f"{doc_id}:{i}" for i in range(len(chunks))],
            documents=[c.text for c in chunks],
            metadatas=[
                {"doc_id": doc_id, "filename": filename, "section": c.section,
                 **{k: str(v) for k, v in metadata.items() if v is not None}}
                for c in chunks
            ],
            embeddings=self._embedder.embed_documents([c.text for c in chunks]),
        )
        self.version += 1
        return doc_id

    def delete_document(self, doc_id: str) -> None:
        self._collection.delete(where={"doc_id": doc_id})
        self.version += 1

    # ---- reads --------------------------------------------------------------------------
    def count(self) -> int:
        return self._collection.count()

    def get_chunks(self, section: Optional[str] = None) -> list[dict]:
        """All chunks (optionally one section) as {id, text, metadata} dicts."""
        where = {"section": section} if section else None
        data = self._collection.get(where=where, include=["documents", "metadatas"])
        return [
            {"id": i, "text": d, "metadata": m}
            for i, d, m in zip(data["ids"], data["documents"], data["metadatas"])
        ]

    def dense_search(self, embedding: list[float], k: int,
                     section: Optional[str] = None) -> list[dict]:
        """Nearest chunks to one query embedding, best first."""
        total = self.count()
        if total == 0:
            return []
        result = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(k, total),
            where={"section": section} if section else None,
            include=["documents", "metadatas", "distances"],
        )
        return [
            {"id": i, "text": d, "metadata": m, "distance": dist}
            for i, d, m, dist in zip(result["ids"][0], result["documents"][0],
                                     result["metadatas"][0], result["distances"][0])
        ]

    def list_documents(self) -> list[dict]:
        data = self._collection.get(include=["metadatas"])
        docs: dict[str, dict] = {}
        for meta in data["metadatas"]:
            entry = docs.setdefault(meta["doc_id"], {
                "doc_id": meta["doc_id"], "filename": meta.get("filename"), "chunks": 0})
            entry["chunks"] += 1
        return list(docs.values())


@lru_cache
def get_template_store() -> TemplateStore:
    return TemplateStore()
